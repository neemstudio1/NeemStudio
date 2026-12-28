"""Routes des étapes Casting et Références : /api/projects/{id}/cast et …/refs."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.casting import service
from app.modules.casting.rules import PACKSHOT, SET_IMAGE, TALENT_PRODUCT, RefBlock
from app.modules.casting.schemas import CastIn, CastStepOut, RefsStepOut, VoicesIn
from app.modules.jobs import tasks
from app.modules.jobs.schemas import JobOut
from app.modules.media.storage import StorageBackend, get_storage

router = APIRouter(prefix="/projects/{project_id}", tags=["casting"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]


@router.get("/cast")
async def get_cast(
    project_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> CastStepOut:
    """Les rôles du Studio, avec le talent et la voix de chacun."""
    return await service.get_cast(db, ctx, storage, project_id)


@router.put("/cast")
async def set_cast(
    project_id: uuid.UUID, body: CastIn, ctx: Writer, db: DbSession, storage: Storage
) -> CastStepOut:
    """{ roles: { clé du rôle: id du talent } } ; null retire le talent du rôle."""
    return await service.set_cast(db, ctx, storage, project_id, body.roles)


@router.put("/cast/voices")
async def set_voices(
    project_id: uuid.UUID, body: VoicesIn, ctx: Writer, db: DbSession, storage: Storage
) -> CastStepOut:
    """{ roles: { clé du rôle: id de la voix } } ; null retire la voix. Possible dès la création
    du projet (depuis l'onglet Audio), tant que le Casting n'est pas validé."""
    return await service.set_voices(db, ctx, storage, project_id, body.roles)


@router.get("/refs")
async def get_refs(
    project_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> RefsStepOut:
    """Fiches des personnages, produit, décors, et l'état d'approbation de chaque bloc."""
    return await service.get_refs(db, ctx, storage, project_id)


@router.post("/refs/{block}/approve")
async def approve(
    project_id: uuid.UUID, block: RefBlock, ctx: Writer, db: DbSession, storage: Storage
) -> RefsStepOut:
    """Approuve un bloc (character, product ou set)."""
    return await service.approve(db, ctx, storage, project_id, block, approved=True)


@router.delete("/refs/{block}/approve")
async def unapprove(
    project_id: uuid.UUID, block: RefBlock, ctx: Writer, db: DbSession, storage: Storage
) -> RefsStepOut:
    """Retire l'approbation d'un bloc."""
    return await service.approve(db, ctx, storage, project_id, block, approved=False)


async def _launch(job: JobOut, background: BackgroundTasks) -> JobOut:
    background.add_task(tasks.launch, job)
    return job


@router.post("/refs/product/packshot", status_code=202)
async def packshot(
    project_id: uuid.UUID, ctx: Writer, db: DbSession, background: BackgroundTasks
) -> JobOut:
    """« Générer un packshot propre » (2 crédits)."""
    return await _launch(await service.start_image(db, ctx, project_id, PACKSHOT), background)


@router.post("/refs/character/talent-product", status_code=202)
async def talent_product(
    project_id: uuid.UUID, ctx: Writer, db: DbSession, background: BackgroundTasks
) -> JobOut:
    """Image du talent principal avec le produit en main (2 crédits)."""
    return await _launch(await service.start_image(db, ctx, project_id, TALENT_PRODUCT), background)


@router.post("/refs/sets/{position}/generate", status_code=202)
async def set_image(
    project_id: uuid.UUID,
    position: int,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """Image du décor, ou une variante (3 crédits)."""
    return await _launch(
        await service.start_image(db, ctx, project_id, SET_IMAGE, position=position), background
    )
