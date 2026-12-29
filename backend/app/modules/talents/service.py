"""Bibliothèque de talents : liste, fiche, modification (talents de l'espace).

Visibles par un espace : les talents publics NEEM (workspace_id NULL) et les siens. Les droits
viennent du rôle du membre dans l'espace ; un talent public n'est jamais modifiable.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.accounts.permissions import has_permission
from app.modules.casting.models import ProjectTalent
from app.modules.catalog import service as catalog
from app.modules.catalog.rules import ModelKind
from app.modules.credits import service as credits
from app.modules.jobs import service as jobs
from app.modules.jobs.models import Job
from app.modules.jobs.rules import ACTIVE
from app.modules.jobs.schemas import JobOut
from app.modules.media import service as media_service
from app.modules.media.models import Media
from app.modules.media.rules import MediaKind, MediaStatus
from app.modules.media.storage import StorageBackend
from app.modules.projects.models import Project
from app.modules.talents.models import Talent
from app.modules.talents.rules import (
    EXPRESSIONS,
    PHOTO_AGE_MIN,
    PORTRAIT_JOB,
    SHEET_JOB,
    SLOT_LABEL,
    VIEWS,
    Gender,
    TalentSlot,
    TalentTag,
)
from app.modules.talents.schemas import (
    PortraitApprove,
    PortraitRedraw,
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


def _has_sheet() -> ColumnElement[bool]:
    return exists().where(
        Media.talent_id == Talent.id,
        Media.talent_slot == TalentSlot.SHEET,
        Media.deleted_at.is_(None),
    )


async def get_draft(
    db: AsyncSession, workspace_id: uuid.UUID, talent_id: uuid.UUID, *, lock: bool = False
) -> Talent:
    """Personnage de l'espace en cours de création : un portrait, pas encore de fiche complète."""
    query = select(Talent, _has_sheet()).where(
        Talent.id == talent_id, Talent.workspace_id == workspace_id, Talent.deleted_at.is_(None)
    )
    row = (await db.execute(query.with_for_update(of=Talent) if lock else query)).first()
    if row is None:
        raise AppError("talent_not_found", "Personnage introuvable.", 404)
    talent, done = row
    if done:
        raise AppError("talent_ready", "La fiche de ce personnage est déjà faite.", 409)
    return talent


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


def _summary(talent: Talent, portrait: str | None, *, has_sheet: bool) -> TalentSummary:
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
        is_ready=has_sheet or talent.workspace_id is None,
    )


async def _cards(
    db: AsyncSession, storage: StorageBackend, talents: Sequence[Talent]
) -> list[TalentSummary]:
    medias = await _medias(db, [t.id for t in talents])
    portraits = [m for m in medias if m.talent_slot == TalentSlot.PORTRAIT]
    sheets = {m.talent_id for m in medias if m.talent_slot == TalentSlot.SHEET}
    urls = await _urls(storage, portraits)
    by_talent = {m.talent_id: urls.get(m.id) for m in portraits}
    return [_summary(t, by_talent.get(t.id), has_sheet=t.id in sheets) for t in talents]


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
    return await _cards(db, storage, talents)


async def summaries(
    db: AsyncSession, storage: StorageBackend, talent_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, TalentSummary]:
    """Cartes de ces talents (même supprimés : un casting ancien reste lisible), par id."""
    if not talent_ids:
        return {}
    talents = list(await db.scalars(select(Talent).where(Talent.id.in_(talent_ids))))
    return {card.id: card for card in await _cards(db, storage, talents)}


async def visible_ids(
    db: AsyncSession, ctx: WorkspaceContext, talent_ids: Sequence[uuid.UUID]
) -> set[uuid.UUID]:
    """Parmi ces talents, ceux que l'espace peut caster (publics ou à lui, non supprimés, fiche
    complète faite)."""
    if not talent_ids:
        return set()
    rows = await db.scalars(
        select(Talent.id).where(
            Talent.id.in_(talent_ids),
            _visible(ctx),
            or_(Talent.workspace_id.is_(None), _has_sheet()),
        )
    )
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

    summary = _summary(talent, full.get(TalentSlot.PORTRAIT), has_sheet=TalentSlot.SHEET in medias)
    return TalentOut(
        **dict(summary),
        style=talent.style,
        personality=talent.personality,
        sheet_url=full.get(TalentSlot.SHEET),
        from_photo=talent.consent_confirmed_at is not None,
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


# ── Création : portrait, puis fiche complète ────────────────────────────────


async def _check_project(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID | None
) -> None:
    if project_id is None:
        return
    query = select(Project.id).where(Project.id == project_id, Project.deleted_at.is_(None))
    if await db.scalar(scoped(query, ctx)) is None:
        raise AppError("project_not_found", "Projet introuvable.", 404)


async def _check_photo(db: AsyncSession, ctx: WorkspaceContext, request: TalentCreate) -> None:
    """Une vraie personne : son accord, son genre et son âge sont demandés, l'IA n'invente rien."""
    if not request.consent:
        raise AppError(
            "consent_required", "Confirmez que vous avez l’accord de cette personne.", 422
        )
    if request.gender is None or request.age is None:
        raise AppError("photo_identity", "Indiquez le genre et l’âge de la personne.", 422)
    if request.age < PHOTO_AGE_MIN:
        raise AppError("photo_minor", "La personne en photo doit être majeure.", 422)
    assert request.photo_id is not None
    photo = await media_service.get_media(db, ctx, request.photo_id)
    if photo.kind != MediaKind.IMAGE or photo.status != MediaStatus.READY:
        raise AppError("photo_not_ready", "Cette photo ne peut pas être utilisée.", 422)


async def _launch(
    db: AsyncSession,
    ctx: WorkspaceContext,
    kind: str,
    model_id: uuid.UUID | None,
    project_id: uuid.UUID | None = None,
    **input: Any,
) -> JobOut:
    """Crée le job avec le modèle choisi et réserve son prix (402 si le solde ne suffit pas)."""
    usage = ModelKind.IMAGE if kind == PORTRAIT_JOB else ModelKind.IMAGE_EDIT
    model = await catalog.pick_model(db, usage, model_id)
    return await jobs.create_job(
        db,
        kind=kind,
        input={**input, "user_id": str(ctx.user.id)},
        workspace_id=ctx.workspace.id,
        project_id=project_id,
        model_id=model.id,
        credits_estimated=credits.cost_of(model),
    )


async def _idle_draft(db: AsyncSession, ctx: WorkspaceContext, talent_id: uuid.UUID) -> Talent:
    """Personnage en cours de création, sans génération en route (409 sinon). Verrouillé : deux
    clics passent l'un après l'autre."""
    talent = await get_draft(db, ctx.workspace.id, talent_id, lock=True)
    running = await db.scalar(
        select(Job.id).where(
            Job.workspace_id == ctx.workspace.id,
            Job.kind.in_([PORTRAIT_JOB, SHEET_JOB]),
            Job.status.in_(list(ACTIVE)),
            Job.input["talent_id"].astext == str(talent_id),
        )
    )
    if running is not None:
        raise AppError(
            "generation_running", "Une génération est déjà en cours pour ce personnage.", 409
        )
    return talent


async def create_talent(db: AsyncSession, ctx: WorkspaceContext, request: TalentCreate) -> JobOut:
    """POST /api/talents. Sans photo : le portrait, à garder ou à régénérer. Avec une vraie photo :
    directement la fiche complète. Le personnage n'existe qu'à la fin du job."""
    await _check_project(db, ctx, request.project_id)
    values: dict[str, Any] = {"request": request.model_dump(mode="json")}
    kind = PORTRAIT_JOB
    if request.photo_id is not None:
        await _check_photo(db, ctx, request)
        kind = SHEET_JOB
        values["consent_at"] = datetime.now(UTC).isoformat()
    return await _launch(db, ctx, kind, request.model_id, request.project_id, **values)


async def redraw_portrait(
    db: AsyncSession, ctx: WorkspaceContext, talent_id: uuid.UUID, body: PortraitRedraw
) -> JobOut:
    """« Régénérer » : un autre portrait du même personnage. L'ancien reste si le job échoue."""
    await _idle_draft(db, ctx, talent_id)
    await _check_project(db, ctx, body.project_id)
    request = None
    if body.description:
        request = TalentCreate(description=body.description, project_id=body.project_id).model_dump(
            mode="json"
        )
    return await _launch(
        db,
        ctx,
        PORTRAIT_JOB,
        body.model_id,
        body.project_id,
        talent_id=str(talent_id),
        request=request,
    )


async def approve_portrait(
    db: AsyncSession, ctx: WorkspaceContext, talent_id: uuid.UUID, body: PortraitApprove
) -> JobOut:
    """« Garder » : lance la fiche complète à partir de ce portrait."""
    await _idle_draft(db, ctx, talent_id)
    return await _launch(db, ctx, SHEET_JOB, body.model_id, talent_id=str(talent_id))


async def delete_draft(db: AsyncSession, ctx: WorkspaceContext, talent_id: uuid.UUID) -> None:
    """Abandonne un personnage dont le portrait n'a pas été gardé."""
    talent = await _idle_draft(db, ctx, talent_id)
    talent.deleted_at = datetime.now(UTC)
    await db.flush()
