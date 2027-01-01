"""Projets : création, lecture, étapes, instantanés, duplication, suppression."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.accounts.models import Membership, User, Workspace
from app.modules.assembly import service as assembly
from app.modules.casting import references
from app.modules.casting import service as casting
from app.modules.catalog import service as catalog
from app.modules.catalog.models import Studio
from app.modules.catalog.rules import PROJECT_STEPS, ProjectStep, VideoQuality
from app.modules.creative import service as creative
from app.modules.credits import service as credits
from app.modules.generation import service as generation
from app.modules.jobs.schemas import JobOut
from app.modules.media import service as media_service
from app.modules.media.models import Media
from app.modules.media.storage import StorageBackend
from app.modules.products import service as products
from app.modules.projects import workflow
from app.modules.projects.models import Project, ProjectStepRow, ProjectVersion
from app.modules.projects.rules import (
    IN_PROGRESS,
    NAME_MAX,
    ProjectStatus,
    StepStatus,
    VersionReason,
    default_name,
)
from app.modules.projects.schemas import (
    SETTINGS,
    ProjectOut,
    ProjectPage,
    ProjectStepOut,
    ProjectSummary,
    ProjectUpdate,
    QualityPrice,
    RecentProject,
    StudioRef,
    VideoEstimateIn,
    VideoEstimateOut,
    WorkspaceRef,
)
from app.modules.storyboard import service as storyboard

COPY_SUFFIX = " (copie)"


# ── Chargement ──────────────────────────────────────────────────────────────


async def _get(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, *, lock: bool = False
) -> Project:
    """Projet de l'espace actif. lock : deux écritures simultanées passent l'une après l'autre."""
    query = scoped(
        select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)), ctx
    )
    project = await db.scalar(query.with_for_update() if lock else query)
    if project is None:
        raise AppError("project_not_found", "Projet introuvable.", 404)
    return project


async def _steps(db: AsyncSession, project: Project) -> list[ProjectStepRow]:
    rows = await db.scalars(
        select(ProjectStepRow)
        .where(ProjectStepRow.project_id == project.id)
        .order_by(ProjectStepRow.position)
    )
    return list(rows)


# ── Réponses ────────────────────────────────────────────────────────────────


async def _covers(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, projects: Sequence[Project]
) -> dict[uuid.UUID, str | None]:
    ids = [p.cover_media_id for p in projects if p.cover_media_id is not None]
    medias = await media_service.list_media(db, ctx, ids)
    signed = await media_service.sign(storage, medias)
    return {s.media.id: s.thumbnail_url or s.url for s in signed}


def _summary(
    project: Project,
    studio: Studio,
    storage: StorageBackend,
    covers: dict[uuid.UUID, str | None],
    *,
    done: int,
    total: int,
) -> ProjectSummary:
    return ProjectSummary(
        id=project.id,
        name=project.name,
        status=project.status,
        studio=StudioRef(
            id=studio.id,
            name=studio.name,
            image_url=storage.public_url(studio.image_key) if studio.image_key else None,
        ),
        current_step=project.current_step,
        current_step_label=PROJECT_STEPS[ProjectStep(project.current_step)].label,
        progress=workflow.progress(done, total),
        version=project.version,
        cover_url=covers.get(project.cover_media_id) if project.cover_media_id else None,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


async def _detail(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project: Project,
    steps: list[ProjectStepRow],
    notices: Sequence[str] = (),
) -> ProjectOut:
    studio = await db.get_one(Studio, project.studio_id)
    covers = await _covers(db, ctx, storage, [project])
    done = sum(step.status == StepStatus.DONE for step in steps)
    summary = _summary(project, studio, storage, covers, done=done, total=len(steps))
    return ProjectOut(
        **dict(summary),
        ratio=project.ratio,
        target_duration_s=project.target_duration_s,
        video_quality=project.video_quality,
        can_change_quality=workflow.can_change_quality(project, steps),
        product_id=project.product_id,
        settings=project.settings,
        steps=[
            ProjectStepOut(
                key=row.step,
                label=PROJECT_STEPS[ProjectStep(row.step)].label,
                description=PROJECT_STEPS[ProjectStep(row.step)].description,
                status=row.status,
                is_open=workflow.is_open(steps, row),
                data=row.data,
                validated_at=row.validated_at,
                updated_at=row.updated_at,
            )
            for row in steps
        ],
        notices=list(notices),
    )


# ── Projets ─────────────────────────────────────────────────────────────────


async def create_project(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    *,
    studio_id: uuid.UUID,
    name: str | None,
    voice_id: uuid.UUID | None = None,
) -> ProjectOut:
    """Crée le projet et fige ses étapes : celles du Studio aujourd'hui."""
    studio = await catalog.get_studio(db, storage, studio_id)
    project = Project(
        workspace_id=ctx.workspace.id,
        studio_id=studio.id,
        name=name or default_name(studio.name),
        current_step=studio.steps[0].key,
        # Hors production, la qualité la moins chère du catalogue est proposée d'office.
        video_quality=(VideoQuality.Q720 if get_settings().is_production else VideoQuality.Q480),
        created_by=ctx.user.id,
    )
    db.add(project)
    await db.flush()
    steps = [
        ProjectStepRow(project_id=project.id, step=step.key, position=position)
        for position, step in enumerate(studio.steps)
    ]
    db.add_all(steps)
    await db.flush()
    if voice_id is not None:
        await casting.start_with_voice(db, ctx, storage, project, voice_id)
    return await _detail(db, ctx, storage, project, steps)


async def list_projects(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    *,
    statuses: Sequence[ProjectStatus],
    q: str,
    limit: int,
    offset: int,
) -> ProjectPage:
    filters: list[ColumnElement[bool]] = [Project.deleted_at.is_(None)]
    if statuses:
        filters.append(Project.status.in_(statuses))
    if q.strip():
        filters.append(Project.name.icontains(q.strip(), autoescape=True))

    matching = scoped(select(Project.id).where(*filters), ctx).subquery()
    total = await db.scalar(select(func.count()).select_from(matching)) or 0

    counts = (
        select(
            func.count().label("total"),
            func.count().filter(ProjectStepRow.status == StepStatus.DONE.value).label("done"),
        )
        .where(ProjectStepRow.project_id == Project.id)
        .lateral()
    )
    rows = (
        await db.execute(
            scoped(
                select(Project, Studio, counts.c.done, counts.c.total)
                .join(Studio, Studio.id == Project.studio_id)
                .join(counts, counts.c.total > 0)
                .where(*filters)
                .order_by(Project.updated_at.desc(), Project.id)
                .limit(limit)
                .offset(offset),
                ctx,
            )
        )
    ).all()
    covers = await _covers(db, ctx, storage, [row[0] for row in rows])
    return ProjectPage(
        items=[
            _summary(project, studio, storage, covers, done=done, total=steps)
            for project, studio, done, steps in rows
        ],
        total=total,
    )


async def recent_projects(
    db: AsyncSession, user: User, storage: StorageBackend, *, limit: int
) -> list[RecentProject]:
    """Projets commencés et pas finis, dans tous les espaces de l'utilisateur, du plus
    récemment modifié au plus ancien. Sert à « Reprendre » : un projet ne se perd plus parce
    qu'il est dans un autre espace que l'espace actif."""
    counts = (
        select(
            func.count().label("total"),
            func.count().filter(ProjectStepRow.status == StepStatus.DONE.value).label("done"),
        )
        .where(ProjectStepRow.project_id == Project.id)
        .lateral()
    )
    rows = (
        await db.execute(
            select(Project, Studio, Workspace, counts.c.done, counts.c.total)
            # Seulement les espaces dont l'utilisateur est membre (tous les rôles lisent).
            .join(
                Membership,
                (Membership.workspace_id == Project.workspace_id) & (Membership.user_id == user.id),
            )
            .join(Workspace, Workspace.id == Project.workspace_id)
            .join(Studio, Studio.id == Project.studio_id)
            .join(counts, counts.c.total > 0)
            .where(Project.deleted_at.is_(None), Project.status.in_(IN_PROGRESS))
            .order_by(Project.updated_at.desc(), Project.id)
            .limit(limit)
        )
    ).all()
    # Couvertures : déjà filtrées par les projets ci-dessus, tous dans les espaces de l'utilisateur.
    ids = [row[0].cover_media_id for row in rows if row[0].cover_media_id]
    medias = list(
        await db.scalars(select(Media).where(Media.id.in_(ids), Media.deleted_at.is_(None)))
    )
    signed = await media_service.sign(storage, medias) if medias else []
    covers = {s.media.id: s.thumbnail_url or s.url for s in signed}
    return [
        RecentProject(
            **dict(_summary(project, studio, storage, covers, done=done, total=total)),
            workspace=WorkspaceRef(id=workspace.id, name=workspace.name, kind=workspace.kind),
        )
        for project, studio, workspace, done, total in rows
    ]


async def get_project(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, project_id: uuid.UUID
) -> ProjectOut:
    project = await _get(db, ctx, project_id)
    return await _detail(db, ctx, storage, project, await _steps(db, project))


async def update_project(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    changes: ProjectUpdate,
) -> ProjectOut:
    project = await _get(db, ctx, project_id, lock=True)
    previous_product, previous_quality = project.product_id, project.video_quality
    sent = changes.model_dump(exclude_unset=True, mode="json")
    if sent.get("product_id"):
        await products.ensure_in_workspace(db, ctx, uuid.UUID(sent["product_id"]))
    if changes.video_quality and changes.video_quality != project.video_quality:
        if not workflow.can_change_quality(project, await _steps(db, project)):
            raise AppError(
                "quality_locked",
                "La génération est lancée : la qualité de la vidéo ne peut plus changer.",
                409,
            )
        await estimate_video(db, VideoEstimateIn(duration_s=1, quality=changes.video_quality))
    settings = dict(project.settings)
    for field, value in sent.items():
        if field in SETTINGS:
            settings[field] = value
        # Nom et ratio sont obligatoires : null les laisse tels quels.
        elif value is not None or field in ("target_duration_s", "product_id"):
            setattr(project, field, getattr(changes, field))
    project.settings = {k: v for k, v in settings.items() if v not in (None, "")}
    if project.product_id != previous_product:
        await casting.product_changed(db, project.id)
    if project.product_id and project.product_id != previous_product and "name" not in sent:
        await products.name_project(db, project, previous_product)
    await db.flush()
    notices = []
    if project.video_quality != previous_quality:
        notices = await storyboard.quality_changed(db, project)
    return await _detail(db, ctx, storage, project, await _steps(db, project), notices)


async def estimate_video(db: AsyncSession, request: VideoEstimateIn) -> VideoEstimateOut:
    """Prix par qualité, pour les « Réglages du projet ». Fiches et voix en plus."""
    costs = await credits.video_costs(db, request.duration_s)
    if request.quality is not None:
        if request.quality not in costs:
            raise AppError("quality_unavailable", "Cette qualité n’est pas disponible.", 422)
        costs = {request.quality: costs[request.quality]}
    return VideoEstimateOut(
        duration_s=request.duration_s,
        qualities=[QualityPrice(quality=q, credits=cost) for q, cost in costs.items()],
    )


async def delete_project(db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID) -> None:
    project = await _get(db, ctx, project_id, lock=True)
    project.deleted_at = datetime.now(UTC)
    await db.flush()


async def duplicate_project(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, project_id: uuid.UUID
) -> ProjectOut:
    """Copie indépendante : réglages, saisies et validations ; pas l'historique des versions ni les
    vidéos générées : la copie repart de l'étape Génération."""
    source = await _get(db, ctx, project_id)
    source_steps = await _steps(db, source)
    videos = next((s.position for s in source_steps if s.step == ProjectStep.GEN), None)
    copy = Project(
        workspace_id=source.workspace_id,
        studio_id=source.studio_id,
        name=source.name[: NAME_MAX - len(COPY_SUFFIX)] + COPY_SUFFIX,
        status=ProjectStatus.DRAFT,
        current_step=source.current_step,
        ratio=source.ratio,
        target_duration_s=source.target_duration_s,
        video_quality=source.video_quality,
        settings=source.settings,
        product_id=source.product_id,
        cover_media_id=source.cover_media_id,
        created_by=ctx.user.id,
    )
    db.add(copy)
    await db.flush()
    steps = [
        ProjectStepRow(
            project_id=copy.id,
            step=row.step,
            position=row.position,
            status=row.status if kept else StepStatus.TODO,
            data=row.data,
            validated_at=row.validated_at if kept else None,
            validated_by=row.validated_by if kept else None,
        )
        for row in source_steps
        for kept in [videos is None or row.position < videos]
    ]
    if copy.current_step not in [s.step for s in steps if workflow.is_open(steps, s)]:
        copy.current_step = ProjectStep.GEN
    copy.status = workflow.status_of(steps)
    db.add_all(steps)
    await db.flush()
    beats = await creative.copy_scripts(db, source.id, copy)
    await storyboard.copy_shots(db, source.id, copy, beats)
    await casting.copy_cast(db, source.id, copy)
    return await _detail(db, ctx, storage, copy, steps)


# ── Étapes ──────────────────────────────────────────────────────────────────


async def save_step(
    db: AsyncSession,
    ctx: WorkspaceContext,
    project_id: uuid.UUID,
    step: ProjectStep,
    data: dict[str, Any],
) -> datetime:
    """Sauvegarde automatique de la saisie d'une étape."""
    project = await _get(db, ctx, project_id, lock=True)
    steps = await _steps(db, project)
    row = workflow.find(steps, step)
    workflow.ensure_open(steps, row)
    if row.status == StepStatus.DONE:
        raise AppError("step_done", "Cette étape est validée : rouvrez-la pour la modifier.", 409)
    if step == ProjectStep.PREVIEW:
        assembly.parse(data)
    now = datetime.now(UTC)
    # Ce que le serveur a écrit pendant la saisie (lieux proposés…) n'est jamais écrasé.
    ours = {key: row.data[key] for key in workflow.SERVER_DATA if key in row.data}
    typed = {key: value for key, value in data.items() if key not in workflow.SERVER_DATA}
    row.data, row.updated_at = {**typed, **ours}, now
    project.current_step, project.updated_at = step, now
    if project.status == ProjectStatus.DRAFT:
        project.status = workflow.status_of(steps)
    await db.flush()
    return now


async def validate_step(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    step: ProjectStep,
) -> tuple[ProjectOut, JobOut | None]:
    """Valide l'étape. Valider celle qui précède le storyboard lance aussi la préparation des
    plans : son job est renvoyé, à lancer après le commit."""
    project = await _get(db, ctx, project_id, lock=True)
    steps = await _steps(db, project)
    row = workflow.find(steps, step)
    job = None
    if row.status != StepStatus.DONE and workflow.is_open(steps, row):
        missing = await _missing(db, project, step)
        if missing:
            raise AppError(
                "step_incomplete",
                "Avant de valider : " + ", ".join(m.lower() for m in missing) + ".",
                422,
                details={"missing": missing},
            )
    if workflow.validate(project, steps, step, ctx.user.id, datetime.now(UTC)):
        project.version += 1
        db.add(
            ProjectVersion(
                project_id=project.id,
                version=project.version,
                reason=VersionReason.STEP_VALIDATED,
                step=step,
                snapshot=_snapshot(project, steps),
                created_by=ctx.user.id,
            )
        )
        await db.flush()
        job = await storyboard.step_validated(db, project, step)
        if step == ProjectStep.BOARD:
            # Storyboard rouvert puis revalidé sans rien changer : les vidéos sont toujours bonnes.
            await generation.settle(db, project)
    return await _detail(db, ctx, storage, project, steps), job


async def _missing(db: AsyncSession, project: Project, step: ProjectStep) -> list[str]:
    """Ce qui manque pour valider l'étape ; chaque étape a sa règle (J12+)."""
    if step == ProjectStep.PRODUCT:
        return await products.missing_for_step(db, project)
    if step == ProjectStep.SCRIPT:
        return await creative.missing_for_step(db, project)
    if step == ProjectStep.CAST:
        return await casting.missing_for_cast(db, project)
    if step == ProjectStep.REFS:
        return await references.missing_for_refs(db, project)
    if step == ProjectStep.BOARD:
        return await storyboard.missing_for_step(db, project)
    if step == ProjectStep.GEN:
        return await generation.missing_for_step(db, project)
    if step == ProjectStep.PREVIEW:
        return await assembly.missing_for_step(db, project)
    return []


async def reopen_step(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    step: ProjectStep,
) -> ProjectOut:
    project = await _get(db, ctx, project_id, lock=True)
    steps = await _steps(db, project)
    if workflow.reopen(project, steps, step):
        project.updated_at = datetime.now(UTC)
        await db.flush()
    return await _detail(db, ctx, storage, project, steps)


def _snapshot(project: Project, steps: list[ProjectStepRow]) -> dict[str, Any]:
    """Tout ce qu'il faut pour revenir à cet état du projet."""
    return {
        "name": project.name,
        "studio_id": str(project.studio_id),
        "status": project.status,
        "current_step": project.current_step,
        "ratio": project.ratio,
        "target_duration_s": project.target_duration_s,
        "video_quality": project.video_quality,
        "settings": project.settings,
        "cover_media_id": str(project.cover_media_id) if project.cover_media_id else None,
        "steps": [
            {
                "step": row.step,
                "position": row.position,
                "status": row.status,
                "data": row.data,
                "validated_at": row.validated_at.isoformat() if row.validated_at else None,
                "validated_by": str(row.validated_by) if row.validated_by else None,
            }
            for row in steps
        ],
    }
