"""Bibliothèque de talents : liste, fiche, modification (talents de l'espace).

Visibles par un espace : les talents publics NEEM (workspace_id NULL) et les siens. Les droits
viennent du rôle du membre dans l'espace ; un talent public n'est jamais modifiable.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.accounts.permissions import has_permission
from app.modules.casting.models import ProjectTalent
from app.modules.jobs import service as jobs
from app.modules.jobs.schemas import JobOut
from app.modules.media import service as media_service
from app.modules.media.models import Media
from app.modules.media.rules import MediaStatus
from app.modules.media.storage import StorageBackend
from app.modules.projects.models import Project
from app.modules.talents.models import Talent
from app.modules.talents.rules import (
    CREATE,
    CREATE_COST,
    EXPRESSIONS,
    SLOT_LABEL,
    VIEWS,
    Gender,
    TalentSlot,
    TalentTag,
)
from app.modules.talents.schemas import (
    SheetImage,
    TalentCreate,
    TalentOut,
    TalentSummary,
    TalentUpdate,
)

# ── Chargement ──────────────────────────────────────────────────────────────


def _visible(ctx: WorkspaceContext) -> ColumnElement[bool]:
    """Talents publics NEEM + talents de l'espace actif, non supprimés."""
    return or_(
        Talent.workspace_id.is_(None), Talent.workspace_id == ctx.workspace.id
    ) & Talent.deleted_at.is_(None)


async def _get(
    db: AsyncSession, ctx: WorkspaceContext, talent_id: uuid.UUID, *, include_deleted: bool = False
) -> Talent:
    """Talent visible par l'espace. include_deleted : aussi un talent supprimé depuis (il reste
    lisible dans le casting d'un ancien projet)."""
    owned = or_(Talent.workspace_id.is_(None), Talent.workspace_id == ctx.workspace.id)
    visible = owned if include_deleted else _visible(ctx)
    talent = await db.scalar(select(Talent).where(Talent.id == talent_id, visible))
    if talent is None:
        raise AppError("talent_not_found", "Talent introuvable.", 404)
    return talent


async def _medias(db: AsyncSession, talent_ids: Sequence[uuid.UUID]) -> list[Media]:
    if not talent_ids:
        return []
    rows = await db.scalars(
        select(Media).where(
            Media.talent_id.in_(talent_ids),
            Media.deleted_at.is_(None),
            Media.status == MediaStatus.READY,
        )
    )
    return list(rows)


async def _urls(storage: StorageBackend, medias: Sequence[Media]) -> dict[uuid.UUID, str | None]:
    """Adresses signées (1 h) des médias, miniature si elle existe."""
    signed = await media_service.sign(storage, medias)
    return {s.media.id: s.thumbnail_url or s.url for s in signed}


def _summary(talent: Talent, portrait: str | None) -> TalentSummary:
    return TalentSummary(
        id=talent.id,
        name=talent.name,
        gender=Gender(talent.gender),
        age=talent.age,
        city=talent.city,
        country=talent.country,
        role_label=talent.role_label,
        tags=[TalentTag(tag) for tag in talent.tags],
        portrait_url=portrait,
        is_public=talent.workspace_id is None,
    )


# ── Lecture ─────────────────────────────────────────────────────────────────


async def list_talents(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    *,
    tag: TalentTag | None,
    q: str,
) -> list[TalentSummary]:
    """GET /api/talents : publics + ceux de l'espace, filtrés par tag et par nom, rôle ou ville."""
    query = select(Talent).where(_visible(ctx))
    if tag is not None:
        query = query.where(Talent.tags.contains([tag.value]))
    if q.strip():
        term = q.strip()
        query = query.where(
            or_(
                Talent.name.icontains(term, autoescape=True),
                Talent.role_label.icontains(term, autoescape=True),
                Talent.city.icontains(term, autoescape=True),
            )
        )
    # Talents de l'espace d'abord, puis les publics, par nom.
    talents = list(await db.scalars(query.order_by(Talent.workspace_id.is_(None), Talent.name)))
    portraits = [
        m for m in await _medias(db, [t.id for t in talents]) if m.talent_slot == "portrait"
    ]
    urls = await _urls(storage, portraits)
    by_talent = {m.talent_id: urls.get(m.id) for m in portraits}
    return [_summary(t, by_talent.get(t.id)) for t in talents]


async def summaries(
    db: AsyncSession, storage: StorageBackend, talent_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, TalentSummary]:
    """Cartes de ces talents (même supprimés : un casting ancien reste lisible), par id."""
    if not talent_ids:
        return {}
    talents = list(await db.scalars(select(Talent).where(Talent.id.in_(talent_ids))))
    portraits = [
        m for m in await _medias(db, [t.id for t in talents]) if m.talent_slot == "portrait"
    ]
    urls = await _urls(storage, portraits)
    by_talent = {m.talent_id: urls.get(m.id) for m in portraits}
    return {t.id: _summary(t, by_talent.get(t.id)) for t in talents}


async def visible_ids(
    db: AsyncSession, ctx: WorkspaceContext, talent_ids: Sequence[uuid.UUID]
) -> set[uuid.UUID]:
    """Parmi ces talents, ceux que l'espace peut caster (publics ou à lui, non supprimés)."""
    if not talent_ids:
        return set()
    rows = await db.scalars(select(Talent.id).where(Talent.id.in_(talent_ids), _visible(ctx)))
    return set(rows)


async def get_talent(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    talent_id: uuid.UUID,
    *,
    include_deleted: bool = False,
) -> TalentOut:
    """GET /api/talents/{id} : la fiche, avec les adresses signées de ses images."""
    talent = await _get(db, ctx, talent_id, include_deleted=include_deleted)
    medias = {m.talent_slot: m for m in await _medias(db, [talent.id])}
    signed = await media_service.sign(storage, list(medias.values()))
    full = {s.media.talent_slot: s.url for s in signed}  # la fiche montre l'image entière

    def sheet(slots: Sequence[TalentSlot]) -> list[SheetImage]:
        return [
            SheetImage(slot=slot, label=SLOT_LABEL[slot], url=full.get(slot))
            for slot in slots
            if slot in medias
        ]

    summary = _summary(talent, full.get(TalentSlot.PORTRAIT))
    return TalentOut(
        **dict(summary),
        style=talent.style,
        personality=talent.personality,
        views=sheet(VIEWS),
        expressions=sheet(EXPRESSIONS),
        usage_count=await usage_count(db, talent.id),
        can_edit=not summary.is_public and has_permission(ctx.role, "projects:write"),
    )


async def usage_count(db: AsyncSession, talent_id: uuid.UUID) -> int:
    """Nombre de projets non supprimés où le talent joue un rôle."""
    count = await db.scalar(
        select(func.count(func.distinct(ProjectTalent.project_id)))
        .join(Project, Project.id == ProjectTalent.project_id)
        .where(ProjectTalent.talent_id == talent_id, Project.deleted_at.is_(None))
    )
    return int(count or 0)


# ── Modification ────────────────────────────────────────────────────────────


async def update_talent(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    talent_id: uuid.UUID,
    changes: TalentUpdate,
) -> TalentOut:
    """PATCH /api/talents/{id} : seulement un talent de l'espace ; un talent public → 403."""
    talent = await _get(db, ctx, talent_id)
    if talent.workspace_id is None:
        raise AppError("talent_public", "Un talent NEEM ne peut pas être modifié.", 403)
    values = changes.model_dump(exclude_unset=True, exclude_none=True)
    if "tags" in values:
        values["tags"] = [TalentTag(tag).value for tag in values["tags"]]
    for name, value in values.items():
        setattr(talent, name, value)
    await db.flush()
    return await get_talent(db, ctx, storage, talent.id)


# ── Création (étape Casting) ────────────────────────────────────────────────


async def create_talent(db: AsyncSession, ctx: WorkspaceContext, request: TalentCreate) -> JobOut:
    """POST /api/talents : lance le job talent.create (6 crédits réservés, 402 si le solde ne
    suffit pas). Le talent n'existe qu'à la fin du job ; en cas d'échec, rien n'est débité."""
    if request.project_id is not None:
        found = await db.scalar(
            scoped(
                select(Project.id).where(
                    Project.id == request.project_id, Project.deleted_at.is_(None)
                ),
                ctx,
            )
        )
        if found is None:
            raise AppError("project_not_found", "Projet introuvable.", 404)
    return await jobs.create_job(
        db,
        kind=CREATE,
        input={"request": request.model_dump(mode="json"), "user_id": str(ctx.user.id)},
        workspace_id=ctx.workspace.id,
        project_id=request.project_id,
        credits_estimated=CREATE_COST,
        reason="Création d’un talent",
    )
