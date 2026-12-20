"""Jobs : création, transitions d'état, lecture, relance et annulation."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.jobs.models import Job
from app.modules.jobs.registry import JOB_HANDLERS
from app.modules.jobs.rules import TRANSITIONS, JobStatus
from app.modules.jobs.schemas import JobOut
from app.modules.projects.models import Project

# Échec après une génération réussie (donc payée) : Relancer reprend le résultat sans repayer.
RESULT_NOT_SAVED = "result_not_saved"


def change_status(job: Job, to: JobStatus) -> None:
    """Seul endroit où l'état d'un job change (les crédits s'y accrocheront en J11)."""
    current = JobStatus(job.status)
    if to not in TRANSITIONS[current]:
        raise AppError("job_transition", "Cette action n’est plus possible pour cette tâche.", 409)
    job.status = to
    if to in (JobStatus.PENDING, JobStatus.RUNNING):
        job.finished_at = None
    else:
        job.finished_at = datetime.now(UTC)
        job.next_run_at = None
        job.progress_message = None
    if to is JobStatus.SUCCEEDED:
        job.progress = 100


def forget_provider(job: Job) -> None:
    """Le prochain essai déposera une nouvelle demande."""
    job.provider = job.provider_model = job.provider_job_id = None
    job.provider_planned_cost_usd = None


async def create_job(
    db: AsyncSession,
    *,
    kind: str,
    input: dict[str, Any],
    workspace_id: uuid.UUID,
    project_id: uuid.UUID | None = None,
    model_id: uuid.UUID | None = None,
    credits_estimated: Decimal = Decimal(0),
) -> JobOut:
    """Enregistre un job. À faire ensuite, après le commit : background.add_task(launch, job)."""
    if kind not in JOB_HANDLERS:
        raise ValueError(f"type de job inconnu : {kind}")
    if project_id is not None:
        found = await db.scalar(
            select(Project.id).where(
                Project.id == project_id,
                Project.workspace_id == workspace_id,
                Project.deleted_at.is_(None),
            )
        )
        if found is None:
            raise AppError("project_not_found", "Projet introuvable.", 404)
    job = Job(
        kind=kind,
        input=input,
        workspace_id=workspace_id,
        project_id=project_id,
        model_id=model_id,
        credits_estimated=credits_estimated,
    )
    db.add(job)
    await db.flush()
    return JobOut.of(job)


async def list_jobs(
    db: AsyncSession, ctx: WorkspaceContext, *, project_id: uuid.UUID | None, limit: int
) -> list[JobOut]:
    """Du plus récent au plus ancien."""
    query = scoped(select(Job), ctx).order_by(Job.created_at.desc(), Job.id).limit(limit)
    if project_id is not None:
        query = query.where(Job.project_id == project_id)
    return [JobOut.of(job) for job in await db.scalars(query)]


async def _get(
    db: AsyncSession, ctx: WorkspaceContext, job_id: uuid.UUID, *, lock: bool = False
) -> Job:
    query = scoped(select(Job).where(Job.id == job_id), ctx)
    job: Job | None = await db.scalar(query.with_for_update() if lock else query)
    if job is None:
        raise AppError("job_not_found", "Tâche introuvable.", 404)
    return job


async def get_job(db: AsyncSession, ctx: WorkspaceContext, job_id: uuid.UUID) -> JobOut:
    return JobOut.of(await _get(db, ctx, job_id))


async def retry_job(db: AsyncSession, ctx: WorkspaceContext, job_id: uuid.UUID) -> JobOut:
    job = await _get(db, ctx, job_id, lock=True)
    change_status(job, JobStatus.PENDING)
    if job.error_code != RESULT_NOT_SAVED:
        forget_provider(job)
    job.error_code = job.error_message = None
    job.attempts = job.progress = 0
    job.next_run_at = datetime.now(UTC)
    await db.flush()
    return JobOut.of(job)


async def cancel_job(db: AsyncSession, ctx: WorkspaceContext, job_id: uuid.UUID) -> JobOut:
    """Le worker s'en aperçoit en quelques secondes. Une génération déjà partie chez l'agrégateur
    s'y termine, et nous est facturée, mais son résultat est ignoré."""
    job = await _get(db, ctx, job_id, lock=True)
    change_status(job, JobStatus.CANCELLED)
    await db.flush()
    return JobOut.of(job)


def busy_key(job_id: uuid.UUID) -> str:
    """Clé Redis présente quand le job est déjà confié à un worker : « sent » ou « busy »."""
    return f"job:{job_id}"


async def wake_job(
    db: AsyncSession, redis: Redis, provider: str, provider_job_id: str
) -> uuid.UUID | None:
    """Un agrégateur annonce la fin d'une génération : le worker ira lire le résultat. Rien à
    faire si un worker s'en occupe déjà (webhook reçu deux fois)."""
    job_id = await db.scalar(
        select(Job.id).where(
            Job.provider == provider,
            Job.provider_job_id == provider_job_id,
            Job.status == JobStatus.RUNNING,
        )
    )
    if job_id is None or await redis.get(busy_key(job_id)) == "busy":
        return None
    await db.execute(
        update(Job)
        .where(Job.id == job_id, Job.status == JobStatus.RUNNING)
        .values(next_run_at=datetime.now(UTC))
    )
    return job_id
