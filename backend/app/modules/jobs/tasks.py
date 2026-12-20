"""Tâches Celery des jobs.

`run_job` fait avancer un job. Dans chaque worker, un fil d'exécution cherche en plus, chaque
seconde, les jobs dont l'heure est venue : vérification chez l'agrégateur, relance, reprise après
un redémarrage, message perdu par Redis.
"""

import asyncio
import threading
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import structlog
from celery.signals import worker_ready
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.redis import connect
from app.modules.jobs.events import publish
from app.modules.jobs.models import Job
from app.modules.jobs.registry import load_handlers
from app.modules.jobs.rules import ACTIVE, EventType
from app.modules.jobs.runner import Tools, execute
from app.modules.jobs.schemas import JobOut
from app.modules.jobs.service import busy_key
from app.modules.media.storage import get_storage
from app.modules.media.tasks import enqueue_thumbnail
from app.workers.celery_app import celery_app

logger = structlog.get_logger("app.jobs")

SWEEP_EVERY_S = 1.0
SWEEP_BATCH = 200
# Un job envoyé mais pas encore pris (file pleine) n'est renvoyé qu'après ce délai.
RESEND_AFTER_S = 30

Sessions = async_sessionmaker[AsyncSession]

load_handlers()


@asynccontextmanager
async def _database() -> AsyncIterator[Sessions]:
    """Moteur propre à la tâche : elle tourne dans sa propre boucle asyncio."""
    engine = create_async_engine(get_settings().DATABASE_URL, pool_pre_ping=True, pool_size=2)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def _run(job_id: uuid.UUID, *, until_done: bool) -> None:
    settings = get_settings()
    async with _database() as sessions, connect() as redis:
        tools = Tools(
            sessions=sessions,
            redis=None if until_done else redis,
            storage=get_storage(),
            settings=settings,
            thumbnails=enqueue_thumbnail,
        )
        await execute(job_id, tools)
        while until_done and (due := await _next_run(sessions, job_id)):
            await asyncio.sleep(max((due - datetime.now(UTC)).total_seconds(), 0))
            await execute(job_id, tools)


async def _next_run(sessions: Sessions, job_id: uuid.UUID) -> datetime | None:
    async with sessions() as db:
        due: datetime | None = await db.scalar(select(Job.next_run_at).where(Job.id == job_id))
        return due


@celery_app.task(name="jobs.run", ignore_result=True)  # type: ignore[untyped-decorator]
def run_job(job_id: str) -> None:
    # Sans Redis (développement), personne ne reprendra le job : on le mène jusqu'au bout.
    asyncio.run(_run(uuid.UUID(job_id), until_done=celery_app.conf.task_always_eager))


def send(job_id: uuid.UUID) -> None:
    run_job.apply_async((str(job_id),), retry=False)


async def launch(job: JobOut, event: EventType = EventType.CREATED) -> None:
    """Prévient les écrans et confie le job au worker, après le commit. Si l'envoi échoue, le
    worker trouvera le job en base."""
    await publish(event, job)
    await wake(job.id)


async def wake(job_id: uuid.UUID) -> None:
    try:
        await asyncio.to_thread(send, job_id)
    except Exception as exc:
        logger.warning("job_not_sent", job_id=str(job_id), error=type(exc).__name__)


# ── Jobs à reprendre ─────────────────────────────────────────────────────────


async def sweep(
    sessions: Sessions, redis: Redis, send: Callable[[uuid.UUID], None] = send
) -> list[uuid.UUID]:
    """Envoie au worker les jobs dont l'heure est venue."""
    async with sessions() as db:
        due = await db.scalars(
            select(Job.id)
            .where(Job.status.in_(ACTIVE), Job.next_run_at <= datetime.now(UTC))
            .order_by(Job.next_run_at)
            .limit(SWEEP_BATCH)
        )
        ids = list(due)
    sent = []
    for job_id in ids:
        if await redis.set(busy_key(job_id), "sent", nx=True, ex=RESEND_AFTER_S):
            await asyncio.to_thread(send, job_id)
            sent.append(job_id)
    return sent


async def _sweep_forever() -> None:
    async with _database() as sessions, connect() as redis:
        while True:
            try:
                await sweep(sessions, redis)
            except Exception as exc:  # base ou Redis injoignable : on réessaiera
                logger.warning("sweep_failed", error=type(exc).__name__)
                await asyncio.sleep(5)
            await asyncio.sleep(SWEEP_EVERY_S)


@worker_ready.connect  # type: ignore[untyped-decorator]
def _start_sweeper(**_: Any) -> None:
    threading.Thread(
        target=lambda: asyncio.run(_sweep_forever()), name="jobs-sweep", daemon=True
    ).start()
