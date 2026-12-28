"""Étapes Casting et Références d'un projet.

Casting : quel talent joue chaque rôle du Studio (table project_talents), et avec quelle voix
(table project_voices). Un rôle sans personnage (voix off) n'a qu'une voix.
Références : les images qui fixent l'apparence avant de générer les plans (media_references),
en trois blocs à approuver :

- Personnage : la fiche de chaque talent du casting (ses médias) et, si besoin, des images du
  talent avec le produit. Approbation notée dans les données de l'étape (refs.data) ;
- Produit : les photos de la fiche produit (reprises comme références à l'approbation) et les
  packshots générés ;
- Décors : une image générée pour chaque décor du Studio.

Approuvé = toutes les images du bloc ont approved_at. Une nouvelle image (packshot, variante de
décor) arrive sans approved_at : le bloc repasse « à approuver ».
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.casting.models import MediaReference, ProjectTalent, ProjectVoice
from app.modules.casting.rules import (
    BLOCK_KINDS,
    BLOCK_LABEL,
    COST,
    JOB_TITLE,
    PACKSHOT,
    PRODUCT_PHOTOS,
    SET_IMAGE,
    TALENT_PRODUCT,
    VOICEOVER,
    VOICEOVER_LABEL,
    RefBlock,
    RefKind,
)
from app.modules.casting.schemas import (
    CastRole,
    CastStepOut,
    CharacterRef,
    RefBlockOut,
    RefImage,
    RefJob,
    RefsStepOut,
    SetRef,
)
from app.modules.catalog import service as catalog
from app.modules.catalog.models import Studio
from app.modules.catalog.profile import Profile
from app.modules.catalog.rules import DEFAULT_PROFILE_STUDIO_ID, ModelKind, ProjectStep
from app.modules.catalog.seed import image_key
from app.modules.creative import service as creative
from app.modules.creative.rules import VOICE_PARTIES, allowed_roles
from app.modules.jobs import service as jobs
from app.modules.jobs.models import Job
from app.modules.jobs.rules import ACTIVE
from app.modules.jobs.schemas import JobOut
from app.modules.media import service as media_service
from app.modules.media.models import Media
from app.modules.media.storage import StorageBackend
from app.modules.products import service as products
from app.modules.projects import workflow
from app.modules.projects.models import Project, ProjectStepRow
from app.modules.projects.rules import StepStatus
from app.modules.talents import service as talents
from app.modules.talents.models import Talent
from app.modules.talents.rules import CREATE_COST
from app.modules.talents.schemas import TalentSummary
from app.modules.voices import service as voices

REF_JOBS = (PACKSHOT, TALENT_PRODUCT, SET_IMAGE)

# ── Chargement ──────────────────────────────────────────────────────────────


async def project_of(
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


async def profile_of(db: AsyncSession, project: Project) -> tuple[Studio, Profile]:
    """Le Studio du projet et son profil (rôles, décors), hérité du Studio UGC s'il n'en a pas."""
    studio = await db.get_one(Studio, project.studio_id)
    default = None
    if studio.profile is None:
        default = await db.scalar(
            select(Studio.profile).where(Studio.id == DEFAULT_PROFILE_STUDIO_ID)
        )
    profile, _ = catalog.studio_profile(studio, default)
    return studio, profile


async def _steps(db: AsyncSession, project: Project) -> list[ProjectStepRow]:
    return list(
        await db.scalars(
            select(ProjectStepRow)
            .where(ProjectStepRow.project_id == project.id)
            .order_by(ProjectStepRow.position)
        )
    )


def ensure_editable(steps: Sequence[ProjectStepRow], step: ProjectStep) -> ProjectStepRow:
    """L'étape doit être ouverte (les précédentes validées) et pas encore validée."""
    row = workflow.find(steps, step)
    workflow.ensure_open(steps, row)
    if row.status == StepStatus.DONE:
        raise AppError("step_done", "Cette étape est validée : rouvrez-la pour la modifier.", 409)
    return row


async def cast_rows(db: AsyncSession, project_id: uuid.UUID) -> list[ProjectTalent]:
    return list(
        await db.scalars(select(ProjectTalent).where(ProjectTalent.project_id == project_id))
    )


async def voice_rows(db: AsyncSession, project_id: uuid.UUID) -> list[ProjectVoice]:
    return list(await db.scalars(select(ProjectVoice).where(ProjectVoice.project_id == project_id)))


async def _refs(db: AsyncSession, project_id: uuid.UUID) -> list[MediaReference]:
    return list(
        await db.scalars(
            select(MediaReference)
            .where(MediaReference.project_id == project_id)
            .order_by(MediaReference.kind, MediaReference.position)
        )
    )


# ── Casting ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Part:
    """Une ligne du casting : un personnage et sa voix, ou une voix seule."""

    key: str
    label: str
    description: str
    has_character: bool
    default_talent: uuid.UUID | None = None


def _parts(profile: Profile) -> list[Part]:
    """Les rôles du Studio ; sans personnage : la voix off, ou les deux interlocuteurs."""
    if profile.roles:
        return [
            Part(role.key, role.label, role.description, True, role.default_talent)
            for role in profile.roles
        ]
    return [
        Part(key, VOICE_PARTIES[key], "Une des deux voix de la conversation", False)
        for key in allowed_roles(profile.script_kind, [])
    ] or [_NARRATOR]


_NARRATOR = Part(VOICEOVER, VOICEOVER_LABEL, "La voix qu’on entend sur les images", False)


async def _cast_parts(
    db: AsyncSession, project: Project, profile: Profile
) -> list[tuple[Part, bool]]:
    """Les lignes du casting, et si chacune parle dans le script choisi. Une réplique en voix off
    est dite par le personnage s'il est seul ; avec plusieurs personnages, on ne sait pas lequel :
    une ligne « Voix off » s'ajoute."""
    parts = _parts(profile)
    speakers = await creative.speakers(db, project.id)
    if speakers is None:  # pas encore de script : on ne sait pas, tout le monde parle
        return [(part, True) for part in parts]
    if len(parts) == 1:
        return [(parts[0], True)]
    if None in speakers:
        parts.append(_NARRATOR)
    return [(part, (None if part is _NARRATOR else part.key) in speakers) for part in parts]


async def _cast_view(
    db: AsyncSession, storage: StorageBackend, project: Project, profile: Profile
) -> CastStepOut:
    assigned = {row.role_key: row.talent_id for row in await cast_rows(db, project.id)}
    cards = await talents.summaries(db, storage, list(assigned.values()))
    chosen = {row.role_key: row.voice_id for row in await voice_rows(db, project.id)}
    heard = await voices.by_ids(db, list(chosen.values()))
    return CastStepOut(
        roles=[
            CastRole(
                key=part.key,
                label=part.label,
                description=part.description,
                has_character=part.has_character,
                talent=cards.get(assigned[part.key]) if part.key in assigned else None,
                speaks=speaks,
                voice=heard.get(chosen[part.key]) if part.key in chosen else None,
                suggested_talent_id=part.default_talent,
            )
            for part, speaks in await _cast_parts(db, project, profile)
        ],
        create_cost=CREATE_COST,
    )


async def get_cast(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, project_id: uuid.UUID
) -> CastStepOut:
    """GET /api/projects/{id}/cast : les rôles du Studio et leurs talents."""
    project = await project_of(db, ctx, project_id)
    _, profile = await profile_of(db, project)
    return await _cast_view(db, storage, project, profile)


async def set_cast(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    roles: dict[str, uuid.UUID | None],
) -> CastStepOut:
    """PUT /api/projects/{id}/cast : attribue (ou retire, avec null) le talent de ces rôles.

    Refusé si un rôle n'est pas celui du Studio, si un talent n'est pas visible par l'espace, ou
    si un talent joue déjà un autre rôle du projet. Changer le casting annule l'approbation du
    bloc Personnage de l'étape Références.
    """
    project = await project_of(db, ctx, project_id, lock=True)
    steps = await _steps(db, project)
    ensure_editable(steps, ProjectStep.CAST)
    _, profile = await profile_of(db, project)
    known = {role.key for role in profile.roles}
    unknown = sorted(set(roles) - known)
    if unknown:
        raise AppError("role_unknown", f"Rôle inconnu pour ce Studio : {unknown[0]}.", 422)
    wanted = {key: talent for key, talent in roles.items() if talent is not None}
    missing = set(wanted.values()) - await talents.visible_ids(db, ctx, list(wanted.values()))
    if missing:
        raise AppError("talent_not_found", "Talent introuvable.", 404)

    current = {row.role_key: row.talent_id for row in await cast_rows(db, project.id)}
    after = {key: talent for key, talent in current.items() if key not in roles} | wanted
    if len(set(after.values())) != len(after):
        raise AppError("talent_already_cast", "Ce talent joue déjà un autre rôle du projet.", 409)
    if after == current:
        return await _cast_view(db, storage, project, profile)

    await db.execute(
        delete(ProjectTalent).where(
            ProjectTalent.project_id == project.id, ProjectTalent.role_key.in_(list(roles))
        )
    )
    await db.flush()
    db.add_all(
        ProjectTalent(project_id=project.id, role_key=key, talent_id=talent)
        for key, talent in wanted.items()
    )
    await _unapprove(db, project, steps, RefBlock.CHARACTER)
    project.updated_at = datetime.now(UTC)
    await db.flush()
    return await _cast_view(db, storage, project, profile)


async def set_voices(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    roles: dict[str, uuid.UUID | None],
) -> CastStepOut:
    """PUT /api/projects/{id}/cast/voices : choisit (ou retire, avec null) la voix de ces rôles.

    Contrairement aux talents, permis avant l'ouverture de l'étape : un projet peut commencer par
    sa voix, depuis l'onglet Audio."""
    project = await project_of(db, ctx, project_id, lock=True)
    row = workflow.find(await _steps(db, project), ProjectStep.CAST)
    if row.status == StepStatus.DONE:
        raise AppError("step_done", "Cette étape est validée : rouvrez-la pour la modifier.", 409)
    _, profile = await profile_of(db, project)
    known = {part.key for part in _parts(profile)} | {VOICEOVER}
    unknown = sorted(set(roles) - known)
    if unknown:
        raise AppError("role_unknown", f"Rôle inconnu pour ce Studio : {unknown[0]}.", 422)
    wanted = {key: voice for key, voice in roles.items() if voice is not None}
    current = {row.role_key: row.voice_id for row in await voice_rows(db, project.id)}
    new = [voice for key, voice in wanted.items() if current.get(key) != voice]
    if new:
        await voices.ensure_available(db, new)
    if new or set(roles) - set(wanted) & set(current):
        await db.execute(
            delete(ProjectVoice).where(
                ProjectVoice.project_id == project.id, ProjectVoice.role_key.in_(list(roles))
            )
        )
        db.add_all(
            ProjectVoice(project_id=project.id, role_key=key, voice_id=voice)
            for key, voice in wanted.items()
        )
        project.updated_at = datetime.now(UTC)
        await db.flush()
        await voices.keep_samples(db, storage, list(dict.fromkeys(new)))
    return await _cast_view(db, storage, project, profile)


async def start_with_voice(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project: Project,
    voice_id: uuid.UUID,
) -> None:
    """Projet créé depuis l'onglet Audio : la voix va au premier rôle du Studio (ou à la voix
    off). Elle reste modifiable au Casting."""
    _, profile = await profile_of(db, project)
    await set_voices(db, ctx, storage, project.id, {_parts(profile)[0].key: voice_id})


async def missing_for_cast(db: AsyncSession, project: Project) -> list[str]:
    """Ce qui manque pour valider le Casting : un talent pour chaque personnage du Studio, et une
    voix pour chaque rôle qui parle dans le script."""
    _, profile = await profile_of(db, project)
    assigned = {row.role_key for row in await cast_rows(db, project.id)}
    voiced = {row.role_key for row in await voice_rows(db, project.id)}
    missing = []
    for part, speaks in await _cast_parts(db, project, profile):
        if part.has_character and part.key not in assigned:
            missing.append(f"Talent pour « {part.label} »")
        if speaks and part.key not in voiced:
            missing.append(f"Voix pour « {part.label} »")
    return missing


async def copy_cast(db: AsyncSession, source_id: uuid.UUID, copy: Project) -> None:
    """Duplication d'un projet : même casting, mêmes voix, mêmes références."""
    db.add_all(
        ProjectTalent(project_id=copy.id, role_key=row.role_key, talent_id=row.talent_id)
        for row in await cast_rows(db, source_id)
    )
    db.add_all(
        ProjectVoice(project_id=copy.id, role_key=row.role_key, voice_id=row.voice_id)
        for row in await voice_rows(db, source_id)
    )
    db.add_all(
        MediaReference(
            project_id=copy.id,
            media_id=ref.media_id,
            kind=ref.kind,
            label=ref.label,
            position=ref.position,
            approved_at=ref.approved_at,
            created_by=ref.created_by,
        )
        for ref in await _refs(db, source_id)
    )
    await db.flush()


# ── Références : lecture ────────────────────────────────────────────────────


def _approved_character(row: ProjectStepRow) -> bool:
    approved = row.data.get("approved")
    return isinstance(approved, dict) and bool(approved.get(RefBlock.CHARACTER.value))


def _all_approved(refs: Sequence[MediaReference]) -> bool:
    return bool(refs) and all(ref.approved_at is not None for ref in refs)


async def _photo_ids(db: AsyncSession, project: Project) -> list[uuid.UUID]:
    """Les premières photos de la fiche produit du projet."""
    if project.product_id is None:
        return []
    return (await products.photo_ids(db, project.product_id))[:PRODUCT_PHOTOS]


async def _blocks(
    db: AsyncSession,
    project: Project,
    profile: Profile,
    row: ProjectStepRow,
    refs: Sequence[MediaReference],
) -> list[RefBlockOut]:
    """État des trois blocs : concerné ou non, approuvé, approbation possible."""
    by_kind = {kind: [r for r in refs if r.kind == kind] for kind in RefKind}
    cast = await cast_rows(db, project.id)
    sets_done = {r.position for r in by_kind[RefKind.SET]} >= set(range(len(profile.settings)))
    product_ready = bool(by_kind[RefKind.PRODUCT]) or bool(await _photo_ids(db, project))
    character_ready = len(cast) == len(profile.roles)
    character_ok = _approved_character(row) and _all_approved_or_empty(
        by_kind[RefKind.TALENT_PRODUCT]
    )
    sets_ok = sets_done and _all_approved(by_kind[RefKind.SET])
    return [
        RefBlockOut(
            block=RefBlock.CHARACTER,
            label=BLOCK_LABEL[RefBlock.CHARACTER],
            required=bool(profile.roles),
            approved=character_ok,
            can_approve=character_ready,
        ),
        RefBlockOut(
            block=RefBlock.PRODUCT,
            label=BLOCK_LABEL[RefBlock.PRODUCT],
            required=project.product_id is not None,
            approved=_all_approved(by_kind[RefKind.PRODUCT]),
            can_approve=product_ready,
        ),
        RefBlockOut(
            block=RefBlock.SET,
            label=BLOCK_LABEL[RefBlock.SET],
            required=bool(profile.settings),
            approved=sets_ok,
            can_approve=sets_done,
        ),
    ]


def _all_approved_or_empty(refs: Sequence[MediaReference]) -> bool:
    return all(ref.approved_at is not None for ref in refs)


async def _signed(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, str | None]:
    """Adresses signées des médias de l'espace (image entière : ce sont des références)."""
    medias = await media_service.list_media(db, ctx, list(ids))
    return {s.media.id: s.url for s in await media_service.sign(storage, medias)}


def _image(ref: MediaReference, urls: dict[uuid.UUID, str | None]) -> RefImage:
    return RefImage(
        id=ref.id,
        kind=RefKind(ref.kind),
        label=ref.label,
        position=ref.position,
        media_id=ref.media_id,
        url=urls.get(ref.media_id),
    )


async def _last_jobs(db: AsyncSession, project_id: uuid.UUID) -> list[Job]:
    """Générations d'images de l'étape : celles en cours, et la dernière de chaque cible."""
    rows = list(
        await db.scalars(
            select(Job)
            .where(Job.project_id == project_id, Job.kind.in_(REF_JOBS))
            .order_by(Job.created_at.desc())
            .limit(30)
        )
    )
    seen: set[tuple[str, Any]] = set()
    found = []
    for job in rows:
        target = (job.kind, job.input.get("position"))
        if target not in seen:
            seen.add(target)
            found.append(job)
    return found


async def get_refs(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, project_id: uuid.UUID
) -> RefsStepOut:
    """GET /api/projects/{id}/refs : tout l'écran de l'étape Références."""
    project = await project_of(db, ctx, project_id)
    _, profile = await profile_of(db, project)
    row = workflow.find(await _steps(db, project), ProjectStep.REFS)
    refs = await _refs(db, project.id)
    photo_ids = await _photo_ids(db, project)
    urls = await _signed(db, ctx, storage, [r.media_id for r in refs] + photo_ids)

    labels = {role.key: role.label for role in profile.roles}
    order = list(labels)
    cast_list = await cast_rows(db, project.id)
    # La graine des images du talent : affichée « Seed verrouillée », jamais dans la fiche.
    rows = await db.execute(
        select(Talent.id, Talent.seed).where(Talent.id.in_([c.talent_id for c in cast_list]))
    )
    seeds = {talent_id: seed for talent_id, seed in rows.tuples()}
    characters = []
    for cast in sorted(
        cast_list,
        key=lambda c: order.index(c.role_key) if c.role_key in order else len(order),
    ):
        sheet = await talents.get_talent(db, ctx, storage, cast.talent_id, include_deleted=True)
        characters.append(
            CharacterRef(
                role_key=cast.role_key,
                role_label=labels.get(cast.role_key, cast.role_key),
                talent=TalentSummary.model_validate(
                    sheet.model_dump(include=set(TalentSummary.model_fields))
                ),
                seed=seeds.get(cast.talent_id, 0),
                views=sheet.views,
                expressions=sheet.expressions,
            )
        )

    product = [_image(r, urls) for r in refs if r.kind == RefKind.PRODUCT]
    if not product:  # pas encore approuvé : les photos de la fiche, telles quelles
        product = [
            RefImage(
                id=None,
                kind=RefKind.PRODUCT,
                label=f"Photo {number + 1}",
                position=number,
                media_id=media_id,
                url=urls.get(media_id),
            )
            for number, media_id in enumerate(photo_ids)
        ]
    by_position = {r.position: r for r in refs if r.kind == RefKind.SET}
    sets = [
        SetRef(
            position=number,
            label=setting.label,
            image=_image(by_position[number], urls) if number in by_position else None,
            placeholder_url=storage.public_url(image_key(setting.image)),
        )
        for number, setting in enumerate(profile.settings)
    ]
    return RefsStepOut(
        blocks=await _blocks(db, project, profile, row, refs),
        characters=characters,
        talent_product=[_image(r, urls) for r in refs if r.kind == RefKind.TALENT_PRODUCT],
        product=product,
        sets=sets,
        jobs=[
            RefJob(kind=job.kind, position=job.input.get("position"), job=JobOut.of(job))
            for job in await _last_jobs(db, project.id)
        ],
        costs={kind: COST[kind] for kind in REF_JOBS},
    )


async def missing_for_refs(db: AsyncSession, project: Project) -> list[str]:
    """Ce qui manque pour valider les Références : chaque bloc concerné, approuvé."""
    _, profile = await profile_of(db, project)
    row = workflow.find(await _steps(db, project), ProjectStep.REFS)
    blocks = await _blocks(db, project, profile, row, await _refs(db, project.id))
    return [f"{b.label} approuvé" for b in blocks if b.required and not b.approved]


# ── Références : approbation ────────────────────────────────────────────────


async def _unapprove(
    db: AsyncSession, project: Project, steps: Sequence[ProjectStepRow], block: RefBlock
) -> None:
    """Le bloc repasse « à approuver »."""
    if block is RefBlock.CHARACTER:
        row = next((s for s in steps if s.step == ProjectStep.REFS), None)
        if row is not None and _approved_character(row):
            approved = dict(row.data.get("approved") or {})
            approved.pop(RefBlock.CHARACTER.value, None)
            row.data = {**row.data, "approved": approved}
    await db.execute(
        update(MediaReference)
        .where(
            MediaReference.project_id == project.id,
            MediaReference.kind.in_(list(BLOCK_KINDS[block])),
        )
        .values(approved_at=None)
    )


async def approve(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    block: RefBlock,
    *,
    approved: bool,
) -> RefsStepOut:
    """POST (approuver) ou DELETE (retirer l'approbation) …/refs/{block}/approve.

    Produit : les photos de la fiche deviennent des références (lignes media_references) au
    moment de l'approbation ; J18 les joindra à chaque plan.
    """
    project = await project_of(db, ctx, project_id, lock=True)
    steps = await _steps(db, project)
    row = ensure_editable(steps, ProjectStep.REFS)
    if not approved:
        await _unapprove(db, project, steps, block)
        await db.flush()
        return await get_refs(db, ctx, storage, project.id)

    _, profile = await profile_of(db, project)
    state = {
        b.block: b for b in await _blocks(db, project, profile, row, await _refs(db, project.id))
    }[block]
    if not state.can_approve:
        raise AppError("refs_incomplete", _NOT_READY[block], 422)
    now = datetime.now(UTC)
    if block is RefBlock.PRODUCT:
        await _keep_product_photos(db, ctx, project)
    if block is RefBlock.CHARACTER:
        approved_map = dict(row.data.get("approved") or {})
        approved_map[RefBlock.CHARACTER.value] = now.isoformat()
        row.data = {**row.data, "approved": approved_map}
        row.updated_at = now
    await db.execute(
        update(MediaReference)
        .where(
            MediaReference.project_id == project.id,
            MediaReference.kind.in_(list(BLOCK_KINDS[block])),
        )
        .values(approved_at=now)
    )
    project.updated_at = now
    await db.flush()
    return await get_refs(db, ctx, storage, project.id)


_NOT_READY = {
    RefBlock.CHARACTER: "Attribuez d’abord un talent à chaque rôle (étape Casting).",
    RefBlock.PRODUCT: "Ajoutez d’abord une photo du produit.",
    RefBlock.SET: "Générez d’abord une image pour chaque décor.",
}


async def _keep_product_photos(db: AsyncSession, ctx: WorkspaceContext, project: Project) -> None:
    """Reprend les photos de la fiche produit comme références, si ce n'est pas déjà fait."""
    existing = {r.media_id for r in await _refs(db, project.id) if r.kind == RefKind.PRODUCT}
    used = {r.position for r in await _refs(db, project.id) if r.kind == RefKind.PRODUCT}
    position = 0
    for number, media_id in enumerate(await _photo_ids(db, project)):
        if media_id in existing:
            continue
        while position in used:
            position += 1
        db.add(
            MediaReference(
                project_id=project.id,
                media_id=media_id,
                kind=RefKind.PRODUCT,
                label=f"Photo {number + 1}",
                position=position,
                created_by=ctx.user.id,
            )
        )
        used.add(position)
    await db.flush()


# ── Références : générations ────────────────────────────────────────────────


async def start_image(
    db: AsyncSession,
    ctx: WorkspaceContext,
    project_id: uuid.UUID,
    kind: str,
    *,
    position: int | None = None,
) -> JobOut:
    """Lance une génération d'image de l'étape (packshot, talent avec le produit, décor).

    Le prix (COST) est réservé tout de suite (402 si le solde ne suffit pas) et débité seulement
    si l'image est produite. Refusé si la même génération tourne déjà.
    """
    project = await project_of(db, ctx, project_id, lock=True)
    steps = await _steps(db, project)
    ensure_editable(steps, ProjectStep.REFS)
    _, profile = await profile_of(db, project)
    title, label = JOB_TITLE[kind], "Packshot"
    if kind == SET_IMAGE:
        if position is None or not 0 <= position < len(profile.settings):
            raise AppError("set_not_found", "Ce décor n’existe pas dans ce Studio.", 404)
        label = profile.settings[position].label
        title = f"Décor « {label} »"
    elif not await _photo_ids(db, project):
        raise AppError("product_missing", "Ajoutez d’abord une photo du produit.", 422)
    if kind == TALENT_PRODUCT:
        cast = sorted(await cast_rows(db, project.id), key=lambda c: c.created_at)
        if not cast:
            raise AppError("cast_missing", "Attribuez d’abord un talent (étape Casting).", 422)
        name = await db.scalar(select(Talent.name).where(Talent.id == cast[0].talent_id))
        label = f"{(name or 'Talent').split()[0]} avec le produit"

    running = await db.scalar(
        select(func.count())
        .select_from(Job)
        .where(
            Job.project_id == project.id,
            Job.kind == kind,
            Job.status.in_(list(ACTIVE)),
            Job.input["position"].astext == str(position),
        )
    )
    if running:
        raise AppError("generation_running", "Cette image est déjà en cours de génération.", 409)
    # Le décor part d'un texte ; les autres images, de photos.
    usage = ModelKind.IMAGE if kind == SET_IMAGE else ModelKind.IMAGE_EDIT
    model = (await catalog.pick_model(db, usage)).id
    return await jobs.create_job(
        db,
        kind=kind,
        input={
            "project_id": str(project.id),
            "position": position,
            "user_id": str(ctx.user.id),
            "title": title,
            "label": label,
        },
        workspace_id=project.workspace_id,
        project_id=project.id,
        model_id=model,
        credits_estimated=COST[kind],
    )


async def save_generated(
    db: AsyncSession,
    *,
    project_id: uuid.UUID,
    kind: str,
    position: int | None,
    media: Media,
    label: str,
    created_by: uuid.UUID | None,
) -> MediaReference:
    """Range l'image produite par un job (appelé par le job, pas par l'API).

    Décor : remplace l'image de ce décor (l'ancienne reste dans les médias). Packshot et talent
    avec le produit : ajoutés à la suite. La nouvelle image n'est pas approuvée.
    """
    ref_kind = {
        PACKSHOT: RefKind.PRODUCT,
        TALENT_PRODUCT: RefKind.TALENT_PRODUCT,
        SET_IMAGE: RefKind.SET,
    }[kind]
    if ref_kind is RefKind.SET and position is not None:
        existing = await db.scalar(
            select(MediaReference).where(
                MediaReference.project_id == project_id,
                MediaReference.kind == RefKind.SET,
                MediaReference.position == position,
            )
        )
        if existing is not None:
            existing.media_id, existing.approved_at = media.id, None
            existing.created_by, existing.label = created_by, label
            await db.execute(
                update(MediaReference)
                .where(
                    MediaReference.project_id == project_id,
                    MediaReference.kind == RefKind.SET,
                )
                .values(approved_at=None)
            )
            await db.flush()
            return existing
    else:
        last = await db.scalar(
            select(func.max(MediaReference.position)).where(
                MediaReference.project_id == project_id, MediaReference.kind == ref_kind
            )
        )
        # Les premières places du produit restent aux photos de la fiche.
        floor = PRODUCT_PHOTOS if ref_kind is RefKind.PRODUCT else 0
        position = max(floor, (last + 1) if last is not None else 0)
    ref = MediaReference(
        project_id=project_id,
        media_id=media.id,
        kind=ref_kind,
        label=label,
        position=position,
        created_by=created_by,
    )
    db.add(ref)
    await db.execute(
        update(MediaReference)
        .where(MediaReference.project_id == project_id, MediaReference.kind == ref_kind)
        .values(approved_at=None)
    )
    await db.flush()
    return ref
