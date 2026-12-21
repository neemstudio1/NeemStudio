"""Routes /api/jobs, /api/events (direct) et /api/webhooks (agrégateurs)."""

import uuid
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.db import DbSession
from app.core.errors import AppError
from app.core.redis import connect
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.ai_gateway.webhooks import read_webhook
from app.modules.jobs import events, service, tasks
from app.modules.jobs.handlers import DEMO, DEMO_FFMPEG
from app.modules.jobs.rules import EventType
from app.modules.jobs.schemas import JobOut

router = APIRouter(tags=["jobs"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Creator = Annotated[WorkspaceContext, Depends(require_permission("generations:create"))]

MAX_WEBHOOK_BYTES = 1_000_000


@router.get("/jobs")
async def list_jobs(
    ctx: Reader,
    db: DbSession,
    project_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[JobOut]:
    """Jobs de l'espace, ou d'un de ses projets, du plus récent au plus ancien."""
    return await service.list_jobs(db, ctx, project_id=project_id, limit=limit)


@router.get("/jobs/{job_id}")
async def get_job(job_id: uuid.UUID, ctx: Reader, db: DbSession) -> JobOut:
    return await service.get_job(db, ctx, job_id)


@router.post("/jobs/{job_id}/retry")
async def retry_job(
    job_id: uuid.UUID, ctx: Creator, db: DbSession, background: BackgroundTasks
) -> JobOut:
    """Relance un job échoué."""
    job = await service.retry_job(db, ctx, job_id)
    background.add_task(tasks.launch, job, EventType.RETRIED)
    return job


@router.post("/jobs/{job_id}/cancel")
async def cancel_job(
    job_id: uuid.UUID, ctx: Creator, db: DbSession, background: BackgroundTasks
) -> JobOut:
    job = await service.cancel_job(db, ctx, job_id)
    background.add_task(events.publish, EventType.CANCELLED, job)
    return job


@router.get("/events", response_class=StreamingResponse)
async def stream_events(ctx: Reader) -> StreamingResponse:
    """Événements de l'espace actif (Server-Sent Events) : job.created, job.progress,
    job.succeeded, job.failed, job.cancelled, job.retried."""
    stream = await events.subscribe(ctx.workspace.id)
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.post("/webhooks/providers/{provider}", status_code=204)
async def provider_webhook(
    provider: str, request: Request, db: DbSession, background: BackgroundTasks
) -> Response:
    """Un agrégateur annonce la fin d'une génération. Authentifié par sa signature."""
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_WEBHOOK_BYTES:
            raise AppError("too_large", "Corps trop volumineux.", 413)
    provider_job_id = await read_webhook(provider, request.headers, body, get_settings())
    async with connect() as redis:
        job_id = await service.wake_job(db, redis, provider, provider_job_id)
    if job_id:
        background.add_task(tasks.wake, job_id)
    # Même réponse si la demande est inconnue ou déjà traitée : l'agrégateur n'a pas à insister.
    return Response(status_code=204, background=background)


# ── Démonstration (absente en production) ────────────────────────────────────

demo_router = APIRouter(tags=["jobs"])


class DemoIn(BaseModel):
    seconds: float = Field(default=5, ge=0, le=60)
    fail: Literal["rate_limited", "invalid_input"] | None = None
    ffmpeg: bool = False
    project_id: uuid.UUID | None = None
    # Crédits réservés par tâche : de vrais crédits de l'espace, rendus si la tâche échoue.
    credits: Decimal = Field(default=Decimal(0), ge=0, le=1000, decimal_places=2)
    # Plusieurs tâches lancées ensemble : toutes réservées, ou aucune.
    count: int = Field(default=1, ge=1, le=10)


@demo_router.post("/jobs/demo", status_code=201)
async def create_demo_job(
    body: DemoIn, ctx: Creator, db: DbSession, background: BackgroundTasks
) -> list[JobOut]:
    """Tâches d'essai, sans IA."""
    spec = service.JobSpec(
        kind=DEMO_FFMPEG if body.ffmpeg else DEMO,
        input={"seconds": body.seconds, "fail": body.fail},
        credits_estimated=body.credits,
    )
    jobs = await service.create_jobs(
        db, [spec] * body.count, workspace_id=ctx.workspace.id, project_id=body.project_id
    )
    for job in jobs:
        background.add_task(tasks.launch, job)
    return jobs
