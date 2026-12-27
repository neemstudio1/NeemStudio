"""Routes de l'étape Script : /api/projects/{id}/script…, dans l'espace actif."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.creative import service
from app.modules.creative.schemas import GenerateIn, ScriptOut, ScriptStepOut, ScriptUpdate
from app.modules.jobs import tasks
from app.modules.jobs.schemas import JobOut

router = APIRouter(prefix="/projects/{project_id}/script", tags=["creative"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]


@router.get("")
async def get_script(project_id: uuid.UUID, ctx: Reader, db: DbSession) -> ScriptStepOut:
    """Versions, hooks et encadré « À savoir » de l'étape Script."""
    return await service.get_step(db, ctx, project_id)


@router.post("/generate", status_code=202)
async def generate(
    project_id: uuid.UUID,
    body: GenerateIn,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """Lance l'écriture des versions (job script.generate). Suivi en direct par job.*."""
    job = await service.start_generation(
        db, ctx, project_id, replace=body.replace, model_id=body.model_id
    )
    background.add_task(tasks.launch, job)
    return job


@router.put("/{script_id}")
async def update_script(
    project_id: uuid.UUID, script_id: uuid.UUID, body: ScriptUpdate, ctx: Writer, db: DbSession
) -> ScriptOut:
    """Remplace les répliques de la version (texte, rôle, direction, ordre)."""
    return await service.update_script(db, ctx, project_id, script_id, body)


@router.post("/{script_id}/select")
async def select_script(
    project_id: uuid.UUID, script_id: uuid.UUID, ctx: Writer, db: DbSession
) -> ScriptStepOut:
    """Choisit cette version : une seule par projet."""
    return await service.select_script(db, ctx, project_id, script_id)
