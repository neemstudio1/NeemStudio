"""Routes de l'étape Aperçu & Export. Les réglages s'enregistrent comme toute saisie d'étape
(PUT /api/projects/{id}/steps/preview)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Response

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.assembly import service
from app.modules.assembly.schemas import MontageOut, QuickRender
from app.modules.jobs import events, tasks
from app.modules.jobs.rules import EventType

router = APIRouter(prefix="/projects/{project_id}", tags=["assembly"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]


@router.get("/montage")
async def get_montage(project_id: uuid.UUID, ctx: Reader, db: DbSession) -> MontageOut:
    """Vidéos retenues, sous-titres calés sur la voix, réglages et rendus."""
    return await service.get_montage(db, ctx, project_id)


@router.post("/render", status_code=202)
async def render(
    project_id: uuid.UUID, ctx: Writer, db: DbSession, background: BackgroundTasks
) -> MontageOut:
    """Assemble le MP4 (job render.assemble), gratuitement. Suivi par job.*. Déjà fait à
    l'identique : rien n'est relancé."""
    step, job = await service.render(db, ctx, project_id)
    if job:
        background.add_task(tasks.launch, job)
    return step


@router.post("/quick-render", status_code=202)
async def quick_render(
    project_id: uuid.UUID,
    body: QuickRender,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> MontageOut:
    """Chemin rapide : choisit la musique et assemble aussitôt. Un assemblage en cours est
    remplacé."""
    step, job, replaced = await service.quick_render(db, ctx, project_id, body.music_id)
    for old in replaced:
        background.add_task(events.publish, EventType.CANCELLED, old)
    if job:
        background.add_task(tasks.launch, job)
    return step


@router.get("/renders/{render_id}/subtitles")
async def subtitles(
    project_id: uuid.UUID, render_id: uuid.UUID, ctx: Reader, db: DbSession
) -> Response:
    """Sous-titres de cet export, au format .srt."""
    content = await service.subtitles(db, ctx, project_id, render_id)
    return Response(content, media_type="application/x-subrip")
