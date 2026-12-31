"""Étape Script : versions d'un projet, leurs répliques, la génération et le choix."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.catalog import service as catalog
from app.modules.catalog.models import Studio
from app.modules.catalog.rules import (
    DEFAULT_PROFILE_STUDIO_ID,
    SCRIPT_KIND_LABEL,
    ModelKind,
    ProjectStep,
    ScriptKind,
)
from app.modules.creative import context, rules
from app.modules.creative.context import Brief
from app.modules.creative.generation import Draft
from app.modules.creative.models import Script, ScriptBeat
from app.modules.creative.rules import GENERATE, ScriptSource
from app.modules.creative.schemas import (
    BeatIn,
    BeatOut,
    RoleOut,
    ScriptOut,
    ScriptStepOut,
    ScriptUpdate,
)
from app.modules.credits import service as credits
from app.modules.jobs import service as jobs
from app.modules.jobs.models import Job
from app.modules.jobs.rules import ACTIVE
from app.modules.jobs.schemas import JobOut
from app.modules.products.models import Product
from app.modules.projects import workflow
from app.modules.projects.models import Project, ProjectStepRow
from app.modules.projects.rules import StepStatus

# ── Chargement ──────────────────────────────────────────────────────────────


async def _project(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, *, lock: bool = False
) -> Project:
    """Projet de l'espace actif (404 sinon). lock : deux écritures passent l'une après l'autre."""
    query = scoped(
        select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)), ctx
    )
    project = await db.scalar(query.with_for_update() if lock else query)
    if project is None:
        raise AppError("project_not_found", "Projet introuvable.", 404)
    return project


async def _step(db: AsyncSession, project: Project) -> tuple[list[ProjectStepRow], ProjectStepRow]:
    """Les étapes du projet, dans l'ordre, et celle du Script."""
    steps = list(
        await db.scalars(
            select(ProjectStepRow)
            .where(ProjectStepRow.project_id == project.id)
            .order_by(ProjectStepRow.position)
        )
    )
    return steps, workflow.find(steps, ProjectStep.SCRIPT)


def _ensure_editable(steps: list[ProjectStepRow], row: ProjectStepRow) -> None:
    """Refuse si l'étape Script est encore fermée (Produit pas validé) ou déjà validée."""
    workflow.ensure_open(steps, row)
    if row.status == StepStatus.DONE:
        raise AppError("step_done", "Cette étape est validée : rouvrez-la pour la modifier.", 409)


async def brief_of(db: AsyncSession, project: Project) -> Brief:
    """Ce que reçoit l'IA : la fiche validée, la cible, le casting et les consignes du Studio."""
    studio = await db.get_one(Studio, project.studio_id)
    default = None
    if studio.profile is None:
        default = await db.scalar(
            select(Studio.profile).where(Studio.id == DEFAULT_PROFILE_STUDIO_ID)
        )
    profile, _ = catalog.studio_profile(studio, default)
    product = None
    if project.product_id:
        product = await db.scalar(
            select(Product).where(
                Product.id == project.product_id,
                Product.workspace_id == project.workspace_id,
                Product.deleted_at.is_(None),
            )
        )
    return context.build(project, product, profile, studio.name, studio.script_prompt)


async def _scripts(db: AsyncSession, project_id: uuid.UUID) -> list[Script]:
    """Versions du projet : V1, V2…"""
    return list(
        await db.scalars(
            select(Script).where(Script.project_id == project_id).order_by(Script.version_no)
        )
    )


async def _beats(db: AsyncSession, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[ScriptBeat]]:
    """Répliques de ces versions, dans l'ordre, en une seule requête : {version: [répliques]}."""
    found: dict[uuid.UUID, list[ScriptBeat]] = {i: [] for i in ids}
    if ids:
        rows = await db.scalars(
            select(ScriptBeat)
            .where(ScriptBeat.script_id.in_(ids))
            .order_by(ScriptBeat.script_id, ScriptBeat.position)
        )
        for beat in rows:
            found[beat.script_id].append(beat)
    return found


async def _last_job(db: AsyncSession, project_id: uuid.UUID) -> Job | None:
    """Génération en cours ou dernière génération du projet (barre de progression, échec)."""
    found: Job | None = await db.scalar(
        select(Job)
        .where(Job.project_id == project_id, Job.kind == GENERATE)
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    return found


# ── Réponses ────────────────────────────────────────────────────────────────


def _blocks(kind: ScriptKind, beats: list[ScriptBeat]) -> list[BeatIn]:
    """Répliques à montrer. Quand une seule voix parle, le Body est un seul paragraphe : celui des
    scripts d'avant (Problème, Solution, Preuve…) est réuni, sous l'identifiant de sa première
    réplique. À la prochaine modification, la version est enregistrée ainsi."""
    blocks: list[BeatIn] = []
    for index, beat in enumerate(beats):
        part = rules.part_of(beat.beat_key, index, len(beats))
        last = blocks[-1] if blocks else None
        if (
            kind in rules.SOLO
            and last is not None
            and part == last.key == rules.ScriptPart.BODY
            and beat.speaker_role == last.speaker_role
            and len(last.text) + len(beat.text) < rules.TEXT_MAX
        ):
            last.text = f"{last.text} {beat.text}".strip()
            seen = [d.rstrip(".") for d in (last.direction, beat.direction) if d]
            last.direction = ". ".join(seen)[: rules.DIRECTION_MAX] or None
            continue
        blocks.append(
            BeatIn(
                id=beat.id,
                key=part,
                speaker_role=beat.speaker_role,
                text=beat.text,
                direction=beat.direction,
            )
        )
    return blocks


def script_out(script: Script, rows: list[ScriptBeat], target_s: int) -> ScriptOut:
    """Une version pour l'écran, avec ce qui se calcule : début de chaque réplique, durée
    estimée (mots / 2,6) et alertes « trop long »."""
    beats = _blocks(script.kind, rows)
    texts = [b.text for b in beats]
    starts = rules.starts(texts)
    return ScriptOut(
        id=script.id,
        version_no=script.version_no,
        name=script.name,
        summary=script.summary,
        kind=script.kind,
        source=script.source,
        is_selected=script.is_selected,
        prompt_version=script.prompt_version,
        beats=[
            BeatOut(
                id=b.id,
                position=index,
                key=b.key,
                speaker_role=b.speaker_role,
                text=b.text,
                direction=b.direction,
                start_s=start,
                words=rules.words(b.text),
            )
            for index, (b, start) in enumerate(zip(beats, starts, strict=True))
        ],
        duration_s=round(rules.duration_s(texts), 1),
        too_long=rules.is_too_long(texts, target_s),
        hook_too_long=bool(beats) and rules.hook_too_long(beats[0].text),
        updated_at=script.updated_at,
    )


async def _view(db: AsyncSession, project: Project, row: ProjectStepRow) -> ScriptStepOut:
    """Tout l'écran de l'étape : versions, hooks, rôles, notes « À savoir », génération."""
    brief = await brief_of(db, project)
    scripts = await _scripts(db, project.id)
    beats = await _beats(db, [s.id for s in scripts])
    job = await _last_job(db, project.id)
    return ScriptStepOut(
        kind=brief.kind,
        kind_label=SCRIPT_KIND_LABEL[brief.kind],
        target_duration_s=brief.target_s,
        roles=[RoleOut(key=r["key"], label=r["label"]) for r in brief.roles],
        versions=[script_out(s, beats[s.id], brief.target_s) for s in scripts],
        hooks=[str(h) for h in row.data.get("hooks") or []],
        notes=brief.notes,
        job=JobOut.of(job) if job else None,
    )


async def get_step(db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID) -> ScriptStepOut:
    """GET /api/projects/{id}/script."""
    project = await _project(db, ctx, project_id)
    _, row = await _step(db, project)
    return await _view(db, project, row)


# ── Génération ──────────────────────────────────────────────────────────────


async def start_generation(
    db: AsyncSession,
    ctx: WorkspaceContext,
    project_id: uuid.UUID,
    *,
    replace: bool,
    model_id: uuid.UUID | None = None,
) -> JobOut:
    """POST …/script/generate : crée le job script.generate, que le worker exécute.

    Le prix du modèle choisi est réservé. Refusé si une génération tourne déjà, ou si des versions
    existent et que replace n'est pas demandé (l'écran demande confirmation avant).
    """
    project = await _project(db, ctx, project_id, lock=True)
    steps, row = await _step(db, project)
    _ensure_editable(steps, row)
    last = await _last_job(db, project.id)
    if last is not None and last.status in ACTIVE:
        raise AppError("generation_running", "Une génération du script est déjà en cours.", 409)
    has_versions = await db.scalar(
        select(func.count()).select_from(Script).where(Script.project_id == project.id)
    )
    if has_versions and not replace:
        raise AppError(
            "scripts_exist",
            "Ce projet a déjà des versions : une nouvelle génération les remplacera.",
            409,
        )
    model = await catalog.pick_model(db, ModelKind.LLM, model_id)
    workflow.remember_model(row, model)
    return await jobs.create_job(
        db,
        kind=GENERATE,
        input={"project_id": str(project.id)},
        workspace_id=project.workspace_id,
        project_id=project.id,
        model_id=model.id,
        credits_estimated=credits.cost_of(model),
    )


async def save_draft(
    db: AsyncSession,
    project_id: uuid.UUID,
    workspace_id: uuid.UUID,
    draft: Draft,
    *,
    kind: ScriptKind,
    job_id: uuid.UUID,
    prompt_version: str,
) -> list[Script]:
    """Enregistre ce que l'IA a écrit (appelé par le job, pas par l'API).

    Les anciennes versions sont remplacées, la V1 est choisie d'office, et les 4 hooks sont
    rangés dans les données de l'étape Script (project_steps.data["hooks"]).
    """
    project = await db.scalar(
        select(Project)
        .where(
            Project.id == project_id,
            Project.workspace_id == workspace_id,
            Project.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if project is None:
        raise AppError("project_not_found", "Ce projet a été supprimé.", 404)
    steps, row = await _step(db, project)
    _ensure_editable(steps, row)
    await db.execute(delete(Script).where(Script.project_id == project.id))
    scripts = []
    for number, version in enumerate(draft.versions, start=1):
        script = Script(
            workspace_id=project.workspace_id,
            project_id=project.id,
            version_no=number,
            name=version.name.strip()[: rules.NAME_MAX],
            summary=version.summary.strip()[: rules.SUMMARY_MAX] or None,
            kind=kind,
            source=ScriptSource.GENERATED,
            is_selected=number == 1,
            prompt_version=prompt_version,
            job_id=job_id,
        )
        db.add(script)
        await db.flush()
        db.add_all(
            ScriptBeat(
                script_id=script.id,
                position=position,
                beat_key=beat.key,
                speaker_role=beat.speaker_role,
                text=beat.text.strip(),
                direction=(beat.direction or "").strip()[: rules.DIRECTION_MAX] or None,
            )
            for position, beat in enumerate(version.beats)
        )
        scripts.append(script)
    now = datetime.now(UTC)
    row.data = {**row.data, "hooks": [h.strip() for h in draft.hooks]}
    row.updated_at = now
    project.updated_at = now
    await db.flush()
    return scripts


# ── Modification et choix ───────────────────────────────────────────────────


async def _editable_script(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, script_id: uuid.UUID
) -> tuple[Project, ProjectStepRow, Script]:
    """Une version de ce projet, modifiable (étape ouverte et pas validée)."""
    project = await _project(db, ctx, project_id, lock=True)
    steps, row = await _step(db, project)
    _ensure_editable(steps, row)
    script = await db.scalar(
        select(Script).where(Script.id == script_id, Script.project_id == project.id)
    )
    if script is None:
        raise AppError("script_not_found", "Cette version du script n’existe plus.", 404)
    return project, row, script


async def update_script(
    db: AsyncSession,
    ctx: WorkspaceContext,
    project_id: uuid.UUID,
    script_id: uuid.UUID,
    changes: ScriptUpdate,
) -> ScriptOut:
    """Répliques de la version, dans l'ordre. Une réplique gardée garde son identifiant (le plan
    et la voix qui en viendront pointeront vers elle)."""
    project, _, script = await _editable_script(db, ctx, project_id, script_id)
    brief = await brief_of(db, project)
    if not rules.in_order([b.key for b in changes.beats]):
        raise AppError("parts_order", "Un script suit l’ordre Hook, Body, CTA.", 422)
    for sent_beat in changes.beats:
        role = sent_beat.speaker_role
        if role is not None and role not in brief.allowed:
            raise AppError("unknown_role", f"« {role} » n’est pas un rôle de ce Studio.", 422)
    current = {b.id: b for b in (await _beats(db, [script.id]))[script.id]}
    sent = [b.id for b in changes.beats if b.id is not None]
    if len(set(sent)) != len(sent) or not set(sent) <= set(current):
        raise AppError(
            "unknown_beat", "Une réplique envoyée n’appartient pas à cette version.", 422
        )
    for beat_id, kept in current.items():
        if beat_id in sent:
            kept.position += rules.MAX_BEATS  # libère les positions avant de réordonner
        else:
            await db.delete(kept)
    await db.flush()
    for position, data in enumerate(changes.beats):
        row = current[data.id] if data.id is not None else ScriptBeat(script_id=script.id)
        row.position = position
        row.beat_key = data.key
        row.speaker_role = data.speaker_role
        row.text = data.text
        row.direction = data.direction or None
        db.add(row)
    if changes.name is not None:
        script.name = changes.name
    now = datetime.now(UTC)
    script.updated_at = now
    project.updated_at = now
    await db.flush()
    beats = (await _beats(db, [script.id]))[script.id]
    return script_out(script, beats, brief.target_s)


async def select_script(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, script_id: uuid.UUID
) -> ScriptStepOut:
    """POST …/script/{id}/select : cette version devient la seule choisie du projet."""
    project, row, script = await _editable_script(db, ctx, project_id, script_id)
    if not script.is_selected:
        for other in await _scripts(db, project.id):
            other.is_selected = False
        await db.flush()  # l'index « une seule choisie » est vérifié à chaque écriture
        script.is_selected = True
        project.updated_at = datetime.now(UTC)
        await db.flush()
    return await _view(db, project, row)


# ── Validation et copie ─────────────────────────────────────────────────────


async def missing_for_step(db: AsyncSession, project: Project) -> list[str]:
    """Ce qui manque pour valider l'étape : une version choisie, sans réplique vide."""
    chosen = await db.scalar(
        select(Script).where(Script.project_id == project.id, Script.is_selected)
    )
    if chosen is None:
        return ["Une version choisie"]
    beats = (await _beats(db, [chosen.id]))[chosen.id]
    if not beats or any(not b.text.strip() for b in beats):
        return ["Aucune réplique vide"]
    return []


async def copy_scripts(
    db: AsyncSession, source_id: uuid.UUID, copy: Project
) -> dict[uuid.UUID, uuid.UUID]:
    """Duplication d'un projet : ses versions et leurs répliques, indépendantes. Renvoie la copie
    de chaque réplique, pour y rattacher les plans."""
    copied: list[tuple[ScriptBeat, ScriptBeat]] = []
    scripts = await _scripts(db, source_id)
    beats = await _beats(db, [s.id for s in scripts])
    for script in scripts:
        twin = Script(
            workspace_id=copy.workspace_id,
            project_id=copy.id,
            version_no=script.version_no,
            name=script.name,
            summary=script.summary,
            kind=script.kind,
            source=script.source,
            is_selected=script.is_selected,
            prompt_version=script.prompt_version,
            job_id=script.job_id,
            created_by=script.created_by,
        )
        db.add(twin)
        await db.flush()
        for b in beats[script.id]:
            line = ScriptBeat(
                script_id=twin.id,
                position=b.position,
                beat_key=b.beat_key,
                speaker_role=b.speaker_role,
                text=b.text,
                direction=b.direction,
            )
            db.add(line)
            copied.append((b, line))
    await db.flush()
    return {source.id: line.id for source, line in copied}


async def speakers(db: AsyncSession, project_id: uuid.UUID) -> set[str | None] | None:
    """Qui parle dans la version choisie du script : clés de rôles, et None pour la voix off.
    None (tout court) si le projet n'a pas encore de script."""
    roles = await db.scalars(
        select(ScriptBeat.speaker_role)
        .join(Script, Script.id == ScriptBeat.script_id)
        .where(Script.project_id == project_id, Script.is_selected)
        .distinct()
    )
    return set(roles) or None


async def script_text(db: AsyncSession, project_id: uuid.UUID) -> str:
    """Le texte de la version choisie, une réplique par ligne (vide sans script)."""
    texts = await db.scalars(
        select(ScriptBeat.text)
        .join(Script, Script.id == ScriptBeat.script_id)
        .where(Script.project_id == project_id, Script.is_selected)
        .order_by(ScriptBeat.position)
    )
    return "\n".join(texts)
