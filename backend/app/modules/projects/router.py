"""Routes /api/projects : toutes passent par l'espace actif (en-tête X-Workspace-Id)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.accounts.dependencies import Account
from app.modules.catalog.rules import ProjectStep
from app.modules.jobs import tasks
from app.modules.media.storage import StorageBackend, get_storage
from app.modules.projects import service
from app.modules.projects.rules import ProjectStatus
from app.modules.projects.schemas import (
    ProjectCreate,
    ProjectOut,
    ProjectPage,
    ProjectUpdate,
    RecentProject,
    StepDataIn,
    StepSaved,
    VideoEstimateIn,
    VideoEstimateOut,
)

router = APIRouter(prefix="/projects", tags=["projects"])
# Hors de l'espace actif : ce qui concerne l'utilisateur dans tous ses espaces.
me_router = APIRouter(prefix="/me", tags=["projects"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]


@router.post("", response_model=ProjectOut, status_code=201)
async def create_project(
    body: ProjectCreate, ctx: Writer, db: DbSession, storage: Storage
) -> ProjectOut:
    return await service.create_project(
        db, ctx, storage, studio_id=body.studio_id, name=body.name, voice_id=body.voice_id
    )


@router.get("", response_model=ProjectPage)
async def list_projects(
    ctx: Reader,
    db: DbSession,
    storage: Storage,
    status: Annotated[list[ProjectStatus] | None, Query(description="Répétable")] = None,
    q: Annotated[str, Query(max_length=120)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 24,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> ProjectPage:
    """Projets de l'espace, du plus récemment modifié au plus ancien."""
    return await service.list_projects(
        db, ctx, storage, statuses=status or [], q=q, limit=limit, offset=offset
    )


@router.post("/estimate-video")
async def estimate_video(body: VideoEstimateIn, _: Reader, db: DbSession) -> VideoEstimateOut:
    """Prix d'une vidéo dans chaque qualité proposée ; ne réserve rien."""
    return await service.estimate_video(db, body)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> ProjectOut:
    return await service.get_project(db, ctx, storage, project_id)


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: uuid.UUID, body: ProjectUpdate, ctx: Writer, db: DbSession, storage: Storage
) -> ProjectOut:
    return await service.update_project(db, ctx, storage, project_id, body)


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: uuid.UUID, ctx: Writer, db: DbSession) -> Response:
    await service.delete_project(db, ctx, project_id)
    return Response(status_code=204)


@router.post("/{project_id}/duplicate", response_model=ProjectOut, status_code=201)
async def duplicate_project(
    project_id: uuid.UUID, ctx: Writer, db: DbSession, storage: Storage
) -> ProjectOut:
    return await service.duplicate_project(db, ctx, storage, project_id)


@router.put("/{project_id}/steps/{step}", response_model=StepSaved)
async def save_step(
    project_id: uuid.UUID, step: ProjectStep, body: StepDataIn, ctx: Writer, db: DbSession
) -> StepSaved:
    """Sauvegarde automatique ; refusée si l'étape est verrouillée ou déjà validée."""
    return StepSaved(updated_at=await service.save_step(db, ctx, project_id, step, body.data))


@router.post("/{project_id}/steps/{step}/validate", response_model=ProjectOut)
async def validate_step(
    project_id: uuid.UUID,
    step: ProjectStep,
    ctx: Writer,
    db: DbSession,
    storage: Storage,
    background: BackgroundTasks,
) -> ProjectOut:
    """Valide l'étape, crée un instantané et passe à la suivante. Valider celle
    qui précède le storyboard lance la préparation des plans (job storyboard.breakdown)."""
    project, job = await service.validate_step(db, ctx, storage, project_id, step)
    if job is not None:
        background.add_task(tasks.launch, job)
    return project


@router.post("/{project_id}/steps/{step}/reopen", response_model=ProjectOut)
async def reopen_step(
    project_id: uuid.UUID, step: ProjectStep, ctx: Writer, db: DbSession, storage: Storage
) -> ProjectOut:
    """Rouvre une étape validée : toutes les suivantes repassent à faire."""
    return await service.reopen_step(db, ctx, storage, project_id, step)


@me_router.get("/projects/recent")
async def recent_projects(
    user: Account,
    db: DbSession,
    storage: Storage,
    limit: Annotated[int, Query(ge=1, le=24)] = 8,
) -> list[RecentProject]:
    """Mes projets en cours dans tous mes espaces (« Reprendre »), avec leur espace."""
    return await service.recent_projects(db, user, storage, limit=limit)
