"""Routes de l'étape Storyboard : /api/projects/{id}/shots… et /api/shots/{id}, dans l'espace actif.

Chaque écriture renvoie tout le storyboard : prix, durée et approbations changent ensemble.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.jobs import tasks
from app.modules.jobs.schemas import JobOut
from app.modules.media.storage import StorageBackend, get_storage
from app.modules.storyboard import service
from app.modules.storyboard.schemas import (
    BreakdownIn,
    EstimateOut,
    ModelIn,
    ReorderIn,
    ShotInsert,
    ShotUpdate,
    StoryboardOut,
)

router = APIRouter(prefix="/projects/{project_id}", tags=["storyboard"])
shots_router = APIRouter(prefix="/shots/{shot_id}", tags=["storyboard"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]


@router.get("/shots")
async def get_shots(
    project_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> StoryboardOut:
    """Plans, fiches approuvées, prix et état de leur préparation."""
    return await service.get_board(db, ctx, storage, project_id)


@router.get("/estimate")
async def get_estimate(project_id: uuid.UUID, ctx: Reader, db: DbSession) -> EstimateOut:
    """Prix de la vidéo entière : plans, voix, lèvres et montage."""
    return await service.estimate(db, ctx, project_id)


@router.post("/shots/breakdown", status_code=202)
async def start_breakdown(
    project_id: uuid.UUID,
    body: BreakdownIn,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """Prépare une vidéo par partie du script (job storyboard.breakdown). Suivi par job.*."""
    job = await service.start_breakdown(db, ctx, project_id, replace=body.replace)
    background.add_task(tasks.launch, job)
    return job


@router.post("/shots", status_code=201)
async def insert_shot(
    project_id: uuid.UUID, body: ShotInsert, ctx: Writer, db: DbSession, storage: Storage
) -> StoryboardOut:
    """Ajoute un plan vide après une position."""
    return await service.insert_shot(db, ctx, storage, project_id, body.after_position)


@router.post("/shots/reorder")
async def reorder_shots(
    project_id: uuid.UUID, body: ReorderIn, ctx: Writer, db: DbSession, storage: Storage
) -> StoryboardOut:
    """Nouvel ordre : tous les plans, une fois chacun."""
    return await service.reorder(db, ctx, storage, project_id, body.ids)


@router.post("/shots/model")
async def set_model(
    project_id: uuid.UUID, body: ModelIn, ctx: Writer, db: DbSession, storage: Storage
) -> StoryboardOut:
    """Le même modèle vidéo pour tous les plans."""
    return await service.set_model(db, ctx, storage, project_id, body.model_id)


@router.post("/shots/approve-all")
async def approve_all(
    project_id: uuid.UUID, ctx: Writer, db: DbSession, storage: Storage
) -> StoryboardOut:
    return await service.approve_all(db, ctx, storage, project_id)


@shots_router.patch("")
async def update_shot(
    shot_id: uuid.UUID, body: ShotUpdate, ctx: Writer, db: DbSession, storage: Storage
) -> StoryboardOut:
    """Modifie un plan ; son texte change aussi la réplique du script."""
    return await service.update_shot(db, ctx, storage, shot_id, body)


@shots_router.delete("")
async def delete_shot(
    shot_id: uuid.UUID, ctx: Writer, db: DbSession, storage: Storage
) -> StoryboardOut:
    """Supprime un plan et retire son texte du script."""
    return await service.delete_shot(db, ctx, storage, shot_id)


@shots_router.post("/approve")
async def approve_shot(
    shot_id: uuid.UUID, ctx: Writer, db: DbSession, storage: Storage
) -> StoryboardOut:
    return await service.approve(db, ctx, storage, shot_id)
