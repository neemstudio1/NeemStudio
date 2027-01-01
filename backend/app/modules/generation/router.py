"""Routes de l'étape Génération, dans l'espace actif. Chaque écriture renvoie toute l'étape."""

import uuid
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.generation import service
from app.modules.generation.schemas import GenerationOut, RegenerateIn
from app.modules.jobs import tasks
from app.modules.jobs.schemas import JobOut
from app.modules.media.storage import StorageBackend, get_storage

router = APIRouter(tags=["generation"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]


def _launch(background: BackgroundTasks, jobs: Sequence[JobOut]) -> None:
    for job in jobs:
        background.add_task(tasks.launch, job)


@router.get("/projects/{project_id}/generation")
async def get_generation(
    project_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> GenerationOut:
    """Vidéo de chaque plan : état, prix, essais et budget à prévoir."""
    return await service.get_generation(db, ctx, storage, project_id)


@router.post("/projects/{project_id}/generate", status_code=202)
async def launch(
    project_id: uuid.UUID,
    ctx: Writer,
    db: DbSession,
    storage: Storage,
    background: BackgroundTasks,
) -> GenerationOut:
    """Lance tous les plans sans vidéo à jour (jobs shot.video). Tout le budget est réservé, ou
    rien ne part (402). Suivi par job.*."""
    step, jobs = await service.launch(db, ctx, storage, project_id)
    _launch(background, jobs)
    return step


@router.post("/shots/{shot_id}/regenerate", status_code=202)
async def regenerate(
    shot_id: uuid.UUID,
    body: RegenerateIn,
    ctx: Writer,
    db: DbSession,
    storage: Storage,
    background: BackgroundTasks,
) -> GenerationOut:
    """Relance un seul plan, avec un autre modèle de la même qualité si on veut."""
    step, jobs = await service.regenerate(db, ctx, storage, shot_id, body.model_id, body.duration_s)
    _launch(background, jobs)
    return step


@router.post("/shots/{shot_id}/generations/{attempt_id}/select")
async def select_attempt(
    shot_id: uuid.UUID, attempt_id: uuid.UUID, ctx: Writer, db: DbSession, storage: Storage
) -> GenerationOut:
    """Retient une autre vidéo déjà faite pour ce plan."""
    return await service.select_attempt(db, ctx, storage, shot_id, attempt_id)
