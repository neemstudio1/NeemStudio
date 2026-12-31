"""Étape Casting d'un projet : quel talent joue chaque rôle du Studio (table project_talents), et
avec quelle voix (table project_voices). Un rôle sans personnage (voix off) n'a qu'une voix.

Les fiches de référence de l'étape suivante sont dans references.py, qui se sert du chargement
commun (projet, profil, étapes) écrit ici.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.casting.models import MediaReference, ProjectTalent, ProjectVoice
from app.modules.casting.rules import (
    VOICEOVER,
    VOICEOVER_LABEL,
    RefKind,
)
from app.modules.casting.schemas import CastRole, CastStepOut
from app.modules.catalog import service as catalog
from app.modules.catalog.models import Studio
from app.modules.catalog.profile import Profile
from app.modules.catalog.rules import DEFAULT_PROFILE_STUDIO_ID, ProjectStep
from app.modules.creative import service as creative
from app.modules.creative.rules import VOICE_PARTIES, allowed_roles
from app.modules.media.storage import StorageBackend
from app.modules.projects import workflow
from app.modules.projects.models import Project, ProjectStepRow
from app.modules.projects.rules import StepStatus
from app.modules.talents import service as talents
from app.modules.voices import service as voices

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


async def steps_of(db: AsyncSession, project: Project) -> list[ProjectStepRow]:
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


async def ref_rows(db: AsyncSession, project_id: uuid.UUID) -> list[MediaReference]:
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
    si un talent joue déjà un autre rôle du projet. Un rôle qui change perd sa fiche de l'étape
    Références, et la fiche de taille est à approuver de nouveau.
    """
    project = await project_of(db, ctx, project_id, lock=True)
    steps = await steps_of(db, project)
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
    changed = [
        number
        for number, role in enumerate(profile.roles)
        if current.get(role.key) != after.get(role.key)
    ]
    await db.execute(
        delete(MediaReference).where(
            MediaReference.project_id == project.id,
            MediaReference.kind == RefKind.CHARACTER,
            MediaReference.position.in_(changed),
        )
    )
    await unapprove(db, project.id, RefKind.SCALE)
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
    row = workflow.find(await steps_of(db, project), ProjectStep.CAST)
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
        for ref in await ref_rows(db, source_id)
    )
    await db.flush()


# ── Fiches de référence touchées par un changement ──────────────────────────


async def unapprove(db: AsyncSession, project_id: uuid.UUID, kind: RefKind) -> None:
    """Les fiches de ce type repassent « à approuver »."""
    await db.execute(
        update(MediaReference)
        .where(MediaReference.project_id == project_id, MediaReference.kind == kind)
        .values(approved_at=None)
    )


async def product_changed(db: AsyncSession, project_id: uuid.UUID) -> None:
    """Le projet présente un autre produit : les fiches du produit, de taille et du décor ne
    valent plus. Les images restent dans la médiathèque."""
    await db.execute(
        delete(MediaReference).where(
            MediaReference.project_id == project_id,
            MediaReference.kind.in_([RefKind.PRODUCT, RefKind.SCALE, RefKind.SET]),
        )
    )
