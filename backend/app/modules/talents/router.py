"""Routes /api/talents : bibliothèque de talents de l'espace actif (+ talents publics NEEM)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.jobs import tasks
from app.modules.jobs.schemas import JobOut
from app.modules.media.storage import StorageBackend, get_storage
from app.modules.talents import service
from app.modules.talents.rules import TalentTag
from app.modules.talents.schemas import (
    PortraitApprove,
    PortraitRedraw,
    TalentCreate,
    TalentOut,
    TalentSummary,
    TalentUpdate,
)

router = APIRouter(prefix="/talents", tags=["talents"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]


@router.get("")
async def list_talents(
    ctx: Reader,
    db: DbSession,
    storage: Storage,
    tag: TalentTag | None = None,
    q: Annotated[str, Query(max_length=80)] = "",
) -> list[TalentSummary]:
    """Talents publics NEEM et talents de l'espace, filtrés par tag et par recherche."""
    return await service.list_talents(db, ctx, storage, tag=tag, q=q)


@router.post("", status_code=202)
async def create_talent(
    body: TalentCreate, ctx: Writer, db: DbSession, background: BackgroundTasks
) -> JobOut:
    """Crée un personnage privé à l'espace : son portrait (job talent.portrait) ou, avec une vraie
    photo, sa fiche complète (talent.sheet). À la fin, result_id du job est l'id du personnage."""
    job = await service.create_talent(db, ctx, body)
    background.add_task(tasks.launch, job)
    return job


@router.post("/{talent_id}/portrait", status_code=202)
async def redraw_portrait(
    talent_id: uuid.UUID,
    body: PortraitRedraw,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """« Régénérer » : un autre portrait, tant que la fiche complète n'est pas faite."""
    job = await service.redraw_portrait(db, ctx, talent_id, body)
    background.add_task(tasks.launch, job)
    return job


@router.post("/{talent_id}/portrait/approve", status_code=202)
async def approve_portrait(
    talent_id: uuid.UUID,
    body: PortraitApprove,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """« Garder » : la fiche complète, à partir du portrait (job talent.sheet)."""
    job = await service.approve_portrait(db, ctx, talent_id, body)
    background.add_task(tasks.launch, job)
    return job


@router.delete("/{talent_id}", status_code=204)
async def delete_draft(talent_id: uuid.UUID, ctx: Writer, db: DbSession) -> Response:
    """Abandonne un personnage dont le portrait n'a pas été gardé."""
    await service.delete_draft(db, ctx, talent_id)
    return Response(status_code=204)


@router.get("/{talent_id}")
async def get_talent(
    talent_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> TalentOut:
    """Fiche complète, avec les adresses signées des images (portrait, vues, expressions)."""
    return await service.get_talent(db, ctx, storage, talent_id)


@router.patch("/{talent_id}")
async def update_talent(
    talent_id: uuid.UUID, body: TalentUpdate, ctx: Writer, db: DbSession, storage: Storage
) -> TalentOut:
    """Modifie un talent de l'espace ; un talent public NEEM → 403."""
    return await service.update_talent(db, ctx, storage, talent_id, body)
