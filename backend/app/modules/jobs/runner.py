"""Exécution d'un job par le worker.

Tout l'état est en base. Un worker réserve un job en repoussant `next_run_at`, et prolonge cette
réservation tant qu'il travaille ; s'il meurt, elle expire et le job est repris. Chaque écriture
vérifie que la réservation tient toujours : un job annulé ou repris ailleurs n'est plus touché.
"""

import asyncio
import math
import time
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.modules.ai_gateway.errors import ProviderError, ProviderFailed, ProviderTimeout
from app.modules.ai_gateway.interfaces import JobProvider, ProviderJob
from app.modules.ai_gateway.interfaces import JobStatus as ProviderStatus
from app.modules.ai_gateway.service import build_provider, save_outputs
from app.modules.catalog.models import AiModel
from app.modules.catalog.rules import ModelKind
from app.modules.jobs import slots
from app.modules.jobs.events import publish
from app.modules.jobs.models import Job
from app.modules.jobs.registry import JOB_HANDLERS, Finish, JobHandler, Output, Submission
from app.modules.jobs.rules import (
    ACTIVE,
    MAX_ATTEMPTS,
    READY_PROGRESS,
    RETRY_DELAYS,
    SAVE_DELAYS,
    SAVE_MAX,
    EventType,
    JobStatus,
)
from app.modules.jobs.schemas import JobOut
from app.modules.jobs.service import RESULT_NOT_SAVED, busy_key, change_status
from app.modules.media.rules import MediaKind
from app.modules.media.storage import StorageBackend

logger = structlog.get_logger("app.jobs")

LEASE = timedelta(seconds=60)
HEARTBEAT_S = 5.0  # aussi le délai pour s'apercevoir d'une annulation
SLOT_WAIT = timedelta(seconds=3)
PROJECT_WAIT = timedelta(seconds=10)
PROGRESS_EVERY_S = 0.5

_INTERNAL = "Une erreur interne est survenue. Réessayez."


class LeaseLostError(Exception):
    """Le job a été annulé, supprimé ou repris par un autre worker : arrêter sans rien écrire."""


@dataclass(frozen=True, slots=True)
class Tools:
    """Ce dont le worker a besoin. `redis` absent : développement sans Redis."""

    sessions: async_sessionmaker[AsyncSession]
    redis: Redis | None
    storage: StorageBackend
    settings: Settings
    thumbnails: Callable[[uuid.UUID], None]


async def execute(job_id: uuid.UUID, tools: Tools) -> None:
    """Fait avancer un job : un essai, ou une vérification chez l'agrégateur. Sans effet s'il n'est
    pas à traiter maintenant ; recevoir deux fois la même tâche est donc sans danger."""
    run = await _claim(job_id, tools)
    if run is None:
        return
    work = asyncio.create_task(run.work())
    beat = asyncio.create_task(run.keep_alive())
    try:
        await asyncio.wait({work, beat}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        beat.cancel()
        work.cancel()  # sans effet si le travail est fini
        results = await asyncio.gather(work, beat, return_exceptions=True)
        await run.release()
    if isinstance(results[0], Exception) and not isinstance(results[0], LeaseLostError):
        raise results[0]


async def _claim(job_id: uuid.UUID, tools: Tools) -> "JobRun | None":
    now = datetime.now(UTC)
    slot = None
    async with tools.sessions() as db, db.begin():
        job = await db.scalar(
            select(Job)
            .where(Job.id == job_id, Job.status.in_(ACTIVE), Job.next_run_at <= now)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return None
        handler = JOB_HANDLERS.get(job.kind)
        if job.status == JobStatus.PENDING and await _project_busy(db, job, handler):
            job.next_run_at = now + PROJECT_WAIT
            return None
        if handler and handler.ffmpeg and tools.redis:
            slot = await slots.acquire(tools.redis, "ffmpeg", tools.settings.FFMPEG_CONCURRENCY)
            if slot is None:
                job.next_run_at = now + SLOT_WAIT
                return None
        if job.status == JobStatus.PENDING:
            await change_status(db, job, JobStatus.RUNNING)
        if job.provider is None:  # nouvel essai, et non la suite d'une génération en cours
            job.attempts += 1
            job.started_at = now
        job.next_run_at = now + LEASE
        await db.flush()
    run = JobRun(job, handler, tools, slot)
    await run.mark_busy()
    await publish(EventType.PROGRESS, JobOut.of(job), tools.redis)
    return run


async def _project_busy(db: AsyncSession, job: Job, handler: JobHandler | None) -> bool:
    """Le projet a déjà autant de jobs de ce type en cours que permis (JobHandler.per_project)."""
    if handler is None or handler.per_project is None or job.project_id is None:
        return False
    # Un seul job du projet passe ici à la fois : deux départs ensemble se compteraient mal.
    key = func.hashtextextended(f"{job.kind}:{job.project_id}", 0)
    await db.execute(select(func.pg_advisory_xact_lock(key)))
    running = await db.scalar(
        select(func.count()).where(
            Job.project_id == job.project_id,
            Job.kind == job.kind,
            Job.status == JobStatus.RUNNING,
        )
    )
    return (running or 0) >= handler.per_project


class JobRun:
    """Un job en cours d'exécution, tel que le reçoit un handler."""

    def __init__(
        self, job: Job, handler: JobHandler | None, tools: Tools, slot: slots.Slot | None
    ) -> None:
        self.job = job
        self.handler = handler
        self.tools = tools
        self._slot = slot
        self._lease: datetime | None = job.next_run_at
        self._lock = asyncio.Lock()
        self._last_progress = 0.0

    @property
    def input(self) -> dict[str, Any]:
        return self.job.input

    async def report_progress(self, percent: int, message: str | None = None) -> None:
        """À appeler aussi souvent que voulu : deux envois par seconde au plus."""
        if time.monotonic() - self._last_progress < PROGRESS_EVERY_S:
            return
        self._last_progress = time.monotonic()
        # 100 % est réservé au job terminé.
        await self._save(
            EventType.PROGRESS, progress=min(max(percent, 0), 99), progress_message=message
        )

    async def add_cost(self, amount: Decimal | None) -> None:
        """Note ce que ce travail nous a coûté (lecture d'une page, appel à l'IA…), en dollars."""
        if amount:
            await self._save(None, provider_cost_usd=self._cost(amount))

    async def note(self, **output: Any) -> None:
        """Garde un résultat intermédiaire dans `output`, à reprendre dans celui de la fin."""
        await self._save(None, output=(self.job.output or {}) | output)

    # ── Réservation ──

    async def keep_alive(self) -> None:
        while True:
            await asyncio.sleep(HEARTBEAT_S)
            try:
                await self._save(None, next_run_at=datetime.now(UTC) + LEASE)
                await self.mark_busy()
                if self._slot and self.tools.redis:
                    await self._slot.renew(self.tools.redis)
            except LeaseLostError:
                return
            except Exception as exc:  # coupure passagère : la réservation laisse plusieurs essais
                logger.warning("job_heartbeat_failed", error=type(exc).__name__)

    async def mark_busy(self) -> None:
        if self.tools.redis:
            with suppress(RedisError):
                await self.tools.redis.set(
                    busy_key(self.job.id), "busy", ex=int(LEASE.total_seconds())
                )

    async def release(self) -> None:
        if self.tools.redis:
            with suppress(RedisError):
                await self.tools.redis.delete(busy_key(self.job.id))
                if self._slot:
                    await self._slot.release(self.tools.redis)

    async def _apply(
        self, db: AsyncSession, status: JobStatus | None, values: dict[str, Any]
    ) -> Job:
        job = await db.scalar(
            select(Job)
            .where(Job.id == self.job.id, Job.next_run_at == self._lease)
            # Verrou compatible avec les lignes qui citent ce job (clé étrangère) : sinon le
            # battement attendrait la transaction de `finish`, qui attendrait le battement.
            .with_for_update(key_share=True)
        )
        if job is None:
            raise LeaseLostError
        if status:
            await change_status(db, job, status)
        for name, value in values.items():
            setattr(job, name, value)
        await db.flush()
        return job

    async def _save(
        self,
        event: EventType | None,
        status: JobStatus | None = None,
        *,
        db: AsyncSession | None = None,
        release: bool = False,
        **values: Any,
    ) -> None:
        """Écrit l'état du job, puis prévient les écrans. `db` : termine cette transaction."""
        async with self._lock:
            if db is not None:
                job = await self._apply(db, status, values)
                await db.commit()
            else:
                async with self.tools.sessions() as own, own.begin():
                    job = await self._apply(own, status, values)
            self.job = job
            self._lease = None if release else job.next_run_at
        if event:
            await publish(event, JobOut.of(job), self.tools.redis)

    async def _postpone(self, delay: timedelta, message: str | None, **values: Any) -> None:
        """Rend le worker disponible ; le job reste « en cours » et sera repris plus tard."""
        await self._save(
            EventType.PROGRESS,
            release=True,
            next_run_at=datetime.now(UTC) + delay,
            progress_message=message,
            **values,
        )

    # ── Déroulement ──

    async def work(self) -> None:
        try:
            if self.handler is None:
                raise AppError("job_kind_unknown", _INTERNAL, 500)
            if self.job.provider_job_id:
                await self._follow(self.handler)
            elif self.job.provider:
                # Arrêt du worker pendant l'envoi : refaire la demande pourrait payer deux fois.
                raise ProviderFailed(
                    "La génération a été interrompue. Relancez-la.",
                    code="submission_lost",
                    retryable=False,
                )
            elif self.job.attempts > MAX_ATTEMPTS:
                raise AppError("worker_lost", _INTERNAL, 500)
            else:
                await self._start(self.handler)
        except LeaseLostError:
            raise
        except ProviderError as exc:
            if exc.retryable and self.job.attempts < MAX_ATTEMPTS:
                await self._try_again(exc)
            else:
                await self._fail(exc.code, exc.message, exc.detail)
        except AppError as exc:
            await self._fail(exc.code, exc.message)
        except Exception as exc:
            logger.exception("job_crashed", job_id=str(self.job.id), kind=self.job.kind)
            await self._fail("internal_error", _INTERNAL, type(exc).__name__)

    async def _start(self, handler: JobHandler) -> None:
        async with _limit(handler.timeout_s):
            result = await handler.run(self)
        if not isinstance(result, Submission):
            await self._succeed(output=result)
            return

        # Écrit avant l'envoi : voir Job.provider.
        await self._save(None, provider=result.provider.name)
        try:
            submitted = await result.generate()
        except ProviderError:
            await self._save(None, provider=None)
            raise
        await self._save(
            None,
            provider_model=submitted.endpoint,
            provider_job_id=submitted.provider_job_id or None,
            provider_planned_cost_usd=submitted.planned_cost,
        )
        if submitted.is_done:
            await self._collect(handler, result.provider, submitted)
        else:
            await self._postpone(timedelta(seconds=result.provider.poll_s), "En file d’attente")

    async def _follow(self, handler: JobHandler) -> None:
        job = self.job
        started_at = job.started_at or job.created_at
        provider = await self._provider()
        current = ProviderJob(
            provider=provider.name,
            endpoint=job.provider_model or "",
            provider_job_id=job.provider_job_id or "",
            status=ProviderStatus.RUNNING,
            created_at=started_at,
            planned_cost=job.provider_planned_cost_usd,
        )
        try:
            current = await provider.refresh(current)
        except ProviderError as exc:
            if not exc.retryable:  # clé refusée… : la génération existe, Relancer la reprendra
                await self._fail(RESULT_NOT_SAVED, exc.message, exc.detail)
                return
            logger.warning("job_poll_failed", job_id=str(job.id), error=exc.code, detail=exc.detail)
        if current.is_done:
            await self._collect(handler, provider, current)
            return
        elapsed = (datetime.now(UTC) - started_at).total_seconds()
        if elapsed > handler.timeout_s:
            raise ProviderTimeout(retryable=False, detail=f"sans résultat après {elapsed:.0f} s")
        queued = current.status is ProviderStatus.QUEUED
        await self._postpone(
            timedelta(seconds=provider.poll_s),
            "En file d’attente" if queued else "Génération en cours",
            progress=max(job.progress, estimate(elapsed, handler.timeout_s)),
        )

    async def _provider(self) -> JobProvider:
        """L'agrégateur d'origine, même si le catalogue a changé depuis."""
        async with self.tools.sessions() as db:
            kind = await db.scalar(select(AiModel.kind).where(AiModel.id == self.job.model_id))
        if kind is None:
            raise AppError("model_not_found", _INTERNAL, 500)
        ref = f"{self.job.provider}:{self.job.provider_model}"
        return build_provider(ModelKind(kind), ref, self.tools.settings)

    async def _collect(
        self, handler: JobHandler, provider: JobProvider, result: ProviderJob
    ) -> None:
        """La génération est finie : l'enregistrer, ou traiter son échec."""
        if result.error:
            await self._save(
                None,
                provider=None,
                provider_model=None,
                provider_job_id=None,
                provider_planned_cost_usd=None,
                provider_cost_usd=self._cost(result.real_cost),
            )
            raise result.error
        try:
            async with _limit(handler.timeout_s), self.tools.sessions() as db:
                output: Output = {}
                if handler.finish:
                    output = await handler.finish(self, db, provider, result)
                await self._succeed(
                    db=db, output=output, provider_cost_usd=self._cost(result.real_cost)
                )
        except LeaseLostError:
            raise
        except Exception as exc:
            # Déjà payé : on ne refait jamais la demande, seulement son enregistrement.
            detail = getattr(exc, "detail", None) or type(exc).__name__
            logger.warning("job_result_not_saved", job_id=str(self.job.id), detail=detail)
            followable = self.job.provider_job_id is not None
            if followable and self._worth_waiting(exc):
                step = min(max(self.job.attempts, 1), len(SAVE_DELAYS))
                await self._postpone(
                    SAVE_DELAYS[step - 1],
                    "C’est prêt, le fichier arrive. Vous pouvez quitter cette page.",
                    attempts=self.job.attempts + 1,
                    progress=max(self.job.progress, READY_PROGRESS),
                )
                return
            await self._fail(
                "result_lost",  # Relancer fera une nouvelle génération
                "Le service d’IA n’a pas livré le résultat. Relancez la tâche.",
                detail,
                provider_cost_usd=self._cost(result.real_cost),
            )

    def _worth_waiting(self, error: Exception) -> bool:
        """Un fichier illisible ou trop lourd le restera : 4 essais. Une panne (agrégateur, notre
        stockage, réseau) finit par passer : on attend jusqu'à SAVE_MAX."""
        if isinstance(error, AppError) and not getattr(error, "retryable", False):
            return self.job.attempts < MAX_ATTEMPTS
        return datetime.now(UTC) - (self.job.started_at or self.job.created_at) < SAVE_MAX

    def _cost(self, amount: Decimal | None) -> Decimal | None:
        """Cumul des essais."""
        if amount is None:
            return self.job.provider_cost_usd
        return (self.job.provider_cost_usd or Decimal(0)) + amount

    # ── Fins ──

    async def _succeed(
        self, *, output: Output, db: AsyncSession | None = None, **values: Any
    ) -> None:
        await self._save(
            EventType.SUCCEEDED, JobStatus.SUCCEEDED, db=db, release=True, output=output, **values
        )
        self._log("succeeded")
        for media_id in output.get("media_ids", []):
            try:
                await asyncio.to_thread(self.tools.thumbnails, uuid.UUID(media_id))
            except Exception as exc:
                logger.warning("thumbnail_not_queued", error=type(exc).__name__)

    async def _try_again(self, error: ProviderError) -> None:
        delay = RETRY_DELAYS[self.job.attempts - 1]
        self._log("retrying", error.code, error.detail)
        await self._postpone(delay, "Service très sollicité, nouvel essai bientôt")

    async def _fail(
        self, code: str, message: str, detail: str | None = None, **values: Any
    ) -> None:
        kept = {name: value for name, value in values.items() if value is not None}
        await self._save(
            EventType.FAILED,
            JobStatus.FAILED,
            release=True,
            error_code=code,
            error_message=message,
            **kept,
        )
        self._log("failed", code, detail)

    def _log(self, status: str, code: str | None = None, detail: str | None = None) -> None:
        started = self.job.started_at
        logger.info(
            "job",
            job_id=str(self.job.id),
            kind=self.job.kind,
            status=status,
            attempts=self.job.attempts,
            duration_s=round((datetime.now(UTC) - started).total_seconds(), 1) if started else None,
            error=code,
            detail=detail,
        )


@asynccontextmanager
async def _limit(seconds: float) -> AsyncIterator[None]:
    """Délai maximal d'un essai, distinct des délais propres au handler."""
    try:
        async with asyncio.timeout(seconds) as scope:
            yield
    except TimeoutError as exc:
        if not scope.expired():
            raise
        raise ProviderTimeout(retryable=False, detail="délai maximal dépassé") from exc


def estimate(elapsed_s: float, timeout_s: float) -> int:
    """Progression estimée : un agrégateur dit « en cours », pas où il en est. Avance vite puis de
    plus en plus lentement, sans jamais atteindre 95 %."""
    return int(95 * (1 - math.exp(-5 * elapsed_s / timeout_s)))


def save_as(kind: MediaKind) -> Finish:
    """`finish` courant : les fichiers produits deviennent des médias de l'espace."""

    async def finish(
        run: JobRun, db: AsyncSession, provider: JobProvider, result: ProviderJob
    ) -> Output:
        medias = await save_outputs(
            db,
            run.tools.storage,
            provider,
            result,
            workspace_id=run.job.workspace_id,
            kind=kind,
        )
        return {"media_ids": [str(media.id) for media in medias]}

    return finish
