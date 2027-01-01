"""Jobs : exécution, relances, reprise, montages limités, direct, webhooks, droits."""

import asyncio
import base64
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import fakeredis
import httpx
import pytest
import structlog
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.main import create_app
from app.modules.accounts.models import Workspace, WorkspaceKind
from app.modules.ai_gateway import webhooks
from app.modules.ai_gateway.aggregators import Aggregator, Webhook
from app.modules.ai_gateway.errors import (
    ProviderFailed,
    ProviderInvalidInput,
    ProviderRateLimited,
    ProviderTimeout,
)
from app.modules.ai_gateway.fake import FakeVideoProvider
from app.modules.ai_gateway.interfaces import MediaRef, ProviderJob
from app.modules.ai_gateway.service import webhook_url
from app.modules.catalog.seed import load_catalog, seed_catalog
from app.modules.jobs import events, router, runner, slots, tasks
from app.modules.jobs.handlers import DEMO, DEMO_FFMPEG
from app.modules.jobs.models import Job
from app.modules.jobs.registry import JOB_HANDLERS, JobHandler, Output, Submission
from app.modules.jobs.rules import TRANSITIONS, EventType, JobStatus
from app.modules.jobs.runner import JobRun, Tools, execute, save_as
from app.modules.jobs.schemas import JobOut
from app.modules.jobs.service import busy_key, change_status, create_job
from app.modules.media.models import Media
from app.modules.media.rules import MediaKind
from tests.conftest import TokenFactory
from tests.test_media import FakeStorage

Sessions = async_sessionmaker[AsyncSession]
Json = dict[str, Any]
CATALOG = load_catalog()
VIDEO = next(model.id for model in CATALOG.models if model.name == "MiniMax H3 Max")
IMAGE = MediaRef("https://stockage.test/a.png")
KIND = "test.job"


class Bench:
    """Un worker à la main : chaque `step` traite un job comme le ferait Celery."""

    def __init__(self, sessions: Sessions, redis: Any, storage: FakeStorage) -> None:
        self.sessions, self.redis = sessions, redis
        self.thumbnails: list[uuid.UUID] = []
        self.tools = Tools(
            sessions=sessions,
            redis=redis,
            storage=storage,
            settings=get_settings(),
            thumbnails=self.thumbnails.append,
        )

    async def create(self, kind: str = DEMO, workspace: str | None = None, **values: Any) -> Job:
        async with self.sessions() as db, db.begin():
            if workspace:
                workspace_id = uuid.UUID(workspace)
            else:
                space = Workspace(name="Atelier", kind=WorkspaceKind.BRAND)
                db.add(space)
                await db.flush()
                workspace_id = space.id
            values.setdefault("input", {"seconds": 0})
            job = await create_job(db, kind=kind, workspace_id=workspace_id, **values)
        return await self.get(job.id)

    async def get(self, job_id: uuid.UUID) -> Job:
        async with self.sessions() as db:
            return await db.get_one(Job, job_id)

    async def step(self, job: Job) -> Job:
        await execute(job.id, self.tools)
        return await self.get(job.id)

    async def change(self, job: Job, **values: Any) -> None:
        """Place le job dans un état ; par défaut, comme si son attente était passée."""
        values = {"next_run_at": datetime.now(UTC), **values}
        async with self.sessions() as db, db.begin():
            await db.execute(update(Job).where(Job.id == job.id).values(**values))

    async def finish(self, job: Job) -> Job:
        for _ in range(20):
            job = await self.step(job)
            if job.next_run_at is None:
                return job
            await self.change(job)
        raise AssertionError("job jamais fini")


@pytest.fixture
async def redis(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Any]:
    server = fakeredis.FakeServer()

    def connect() -> Any:
        return fakeredis.FakeAsyncRedis(server=server, decode_responses=True)

    monkeypatch.setattr(events, "connect", connect)
    monkeypatch.setattr(router, "connect", connect)
    async with connect() as client:
        yield client


@pytest.fixture
async def bench(sessions: Sessions, redis: Any, tmp_path: Any) -> Bench:
    return Bench(sessions, redis, FakeStorage(tmp_path))


def declare(monkeypatch: pytest.MonkeyPatch, run: Any, **options: Any) -> None:
    monkeypatch.setitem(JOB_HANDLERS, KIND, JobHandler("Essai", run, **options))


def delay(job: Job) -> float:
    assert job.next_run_at
    return (job.next_run_at - datetime.now(UTC)).total_seconds()


# ── Déroulement ──────────────────────────────────────────────────────────────


async def test_demo_avance_puis_reussit(
    bench: Bench, redis: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "PROGRESS_EVERY_S", 0)
    job = await bench.create(input={"seconds": 1, "title": "Plan 1"})
    assert (job.status, job.attempts) == (JobStatus.PENDING, 0)
    seen = []
    async with redis.pubsub(ignore_subscribe_messages=True) as listener:
        await listener.subscribe(events.channel(job.workspace_id))
        await listener.get_message(timeout=1)  # confirmation d'abonnement, ignorée
        done = await bench.step(job)
        while message := await listener.get_message(timeout=0.2):
            seen.append(json.loads(message["data"]))
    assert (done.status, done.progress, done.attempts) == (JobStatus.SUCCEEDED, 100, 1)
    assert done.started_at
    assert done.finished_at
    assert [event["type"] for event in seen] == ["job.progress"] * 3 + ["job.succeeded"]
    assert [event["data"]["progress"] for event in seen] == [0, 0, 50, 100]
    assert seen[0]["data"]["title"] == "Plan 1"
    # Un message reçu deux fois ne refait rien.
    assert (await bench.step(job)).attempts == 1


async def test_service_sature_relance_3_fois_puis_echoue(bench: Bench) -> None:
    job = await bench.create(input={"seconds": 0, "fail": "rate_limited"})
    for attempt, wait in ((1, 30), (2, 120), (3, 300)):
        job = await bench.step(job)
        assert (job.status, job.attempts) == (JobStatus.RUNNING, attempt)
        assert delay(job) == pytest.approx(wait, abs=5)
        assert (await bench.step(job)).attempts == attempt  # pas avant l'heure
        await bench.change(job)
    job = await bench.step(job)
    assert (job.status, job.attempts) == (JobStatus.FAILED, 4)
    assert job.error_code == "provider_rate_limited"
    assert job.error_message == ProviderRateLimited.default_message


async def test_demande_invalide_jamais_relancee(bench: Bench) -> None:
    job = await bench.step(await bench.create(input={"seconds": 0, "fail": "invalid_input"}))
    assert (job.status, job.attempts) == (JobStatus.FAILED, 1)
    assert job.error_message == ProviderInvalidInput.default_message


async def test_erreur_de_programmation_sans_detail_pour_le_client(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def crash(run: JobRun) -> Output:
        raise KeyError("secret interne")

    declare(monkeypatch, crash)
    job = await bench.step(await bench.create(KIND))
    assert (job.status, job.error_code) == (JobStatus.FAILED, "internal_error")
    assert "secret" not in (job.error_message or "")


async def test_delai_maximal(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow(run: JobRun) -> Output:
        await asyncio.sleep(10)
        return {}

    declare(monkeypatch, slow, timeout_s=0.05)
    job = await bench.step(await bench.create(KIND))
    assert (job.status, job.error_code) == (JobStatus.FAILED, ProviderTimeout.default_code)


# ── Arrêts du worker et annulation ───────────────────────────────────────────


async def test_worker_mort_le_job_est_repris(
    bench: Bench, redis: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, calls = asyncio.Event(), 0

    async def once_dead(run: JobRun) -> Output:
        nonlocal calls
        calls += 1
        started.set()
        if calls == 1:
            await asyncio.sleep(60)
        return {}

    declare(monkeypatch, once_dead)
    job = await bench.create(KIND)
    worker = asyncio.create_task(execute(job.id, bench.tools))
    await started.wait()
    worker.cancel()  # coupure nette : rien n'est écrit en base
    await asyncio.gather(worker, return_exceptions=True)

    job = await bench.get(job.id)
    assert job.status == JobStatus.RUNNING
    assert 50 < delay(job) <= 60  # réservation du worker mort
    sent: list[uuid.UUID] = []
    assert await tasks.sweep(bench.sessions, redis, sent.append) == []
    await bench.change(job)
    assert await tasks.sweep(bench.sessions, redis, sent.append) == [job.id]
    assert await tasks.sweep(bench.sessions, redis, sent.append) == []  # déjà envoyé
    job = await bench.step(job)
    assert (job.status, job.attempts, calls) == (JobStatus.SUCCEEDED, 2, 2)


async def test_un_job_qui_tue_le_worker_finit_par_echouer(bench: Bench) -> None:
    job = await bench.create()
    await bench.change(job, status=JobStatus.RUNNING, attempts=4)
    job = await bench.step(job)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "worker_lost")


async def test_reservation_prolongee_et_exclusive(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "HEARTBEAT_S", 0.1)
    monkeypatch.setattr(runner, "LEASE", timedelta(seconds=1))
    calls = 0

    async def long(run: JobRun) -> Output:
        nonlocal calls
        calls += 1
        await asyncio.sleep(2)
        return {}

    declare(monkeypatch, long)
    job = await bench.create(KIND)
    first = asyncio.create_task(execute(job.id, bench.tools))
    await asyncio.sleep(1.5)
    await execute(job.id, bench.tools)  # second worker, pendant que le premier travaille
    await first
    assert calls == 1
    assert (await bench.get(job.id)).status == JobStatus.SUCCEEDED


async def test_annuler_arrete_le_travail(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "HEARTBEAT_S", 0.05)
    started, stopped = asyncio.Event(), asyncio.Event()

    async def long(run: JobRun) -> Output:
        started.set()
        try:
            await asyncio.sleep(60)
        finally:
            stopped.set()
        return {}

    declare(monkeypatch, long)
    job = await bench.create(KIND)
    work = asyncio.create_task(execute(job.id, bench.tools))
    await started.wait()
    await bench.change(
        job, status=JobStatus.CANCELLED, next_run_at=None, finished_at=datetime.now(UTC)
    )
    await asyncio.wait_for(work, 5)
    assert stopped.is_set()
    assert (await bench.get(job.id)).status == JobStatus.CANCELLED


async def test_transitions(db_session: AsyncSession) -> None:
    allowed = {
        ("pending", "running"),
        ("pending", "cancelled"),
        ("running", "succeeded"),
        ("running", "failed"),
        ("running", "cancelled"),
        ("failed", "pending"),
    }
    assert {(a.value, b.value) for a, targets in TRANSITIONS.items() for b in targets} == allowed
    for current in JobStatus:
        for to in JobStatus:
            job = Job(id=uuid.uuid4(), status=current, input={}, credits_estimated=0)
            if (current.value, to.value) in allowed:
                await change_status(db_session, job, to)
                assert job.status is to
            else:
                with pytest.raises(AppError):
                    await change_status(db_session, job, to)


# ── Montages FFmpeg ──────────────────────────────────────────────────────────


async def test_troisieme_montage_attend(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    running, both, gate = 0, asyncio.Event(), asyncio.Event()

    async def edit(run: JobRun) -> Output:
        nonlocal running
        running += 1
        if running == 2:
            both.set()
        await gate.wait()
        return {}

    declare(monkeypatch, edit, ffmpeg=True)
    jobs = [await bench.create(KIND) for _ in range(3)]
    first = [asyncio.create_task(execute(job.id, bench.tools)) for job in jobs[:2]]
    await both.wait()
    third = await bench.step(jobs[2])
    assert (third.status, third.attempts) == (JobStatus.PENDING, 0)  # attend, sans bloquer
    assert running == 2
    gate.set()
    await asyncio.gather(*first)
    await bench.change(third)
    assert (await bench.step(third)).status == JobStatus.SUCCEEDED


async def test_place_rendue_seulement_par_son_proprietaire(redis: Any) -> None:
    slot = await slots.acquire(redis, "x", 1)
    assert slot
    assert await slots.acquire(redis, "x", 1) is None
    await slots.Slot(slot.key, "autre").release(redis)
    assert await slots.acquire(redis, "x", 1) is None
    await slot.renew(redis)
    await slot.release(redis)
    assert await slots.acquire(redis, "x", 1)


# ── Générations chez un agrégateur ───────────────────────────────────────────


class Studio(FakeVideoProvider):
    """Agrégateur factice qui compte les demandes (chacune serait payée)."""

    def __init__(self) -> None:
        super().__init__("video", delay_s=0)
        self.paid = 0
        self.error: Exception | None = None
        self.poll_errors: list[Exception] = []

    async def submit(self) -> ProviderJob:
        self.paid += 1
        if self.error:
            raise self.error
        return await self.generate("x", [IMAGE], duration_s=1, ratio="9:16")

    async def _refresh(self, job: ProviderJob) -> ProviderJob:
        if self.poll_errors:
            raise self.poll_errors.pop(0)
        return await super()._refresh(job)


@pytest.fixture
async def studio(sessions: Sessions, monkeypatch: pytest.MonkeyPatch) -> Studio:
    async with sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
    provider = Studio()
    monkeypatch.setattr(runner, "build_provider", lambda *_: provider)

    async def shoot(run: JobRun) -> Submission:
        return Submission(provider, provider.submit)

    declare(monkeypatch, shoot, finish=save_as(MediaKind.VIDEO), timeout_s=60)
    return provider


async def test_generation_suivie_puis_enregistree(bench: Bench, studio: Studio) -> None:
    job = await bench.step(await bench.create(KIND, model_id=VIDEO))
    assert (job.status, job.provider, job.provider_model) == (JobStatus.RUNNING, "fake", "video")
    assert job.provider_job_id
    assert delay(job) == pytest.approx(10, abs=3)  # prochaine vérification
    await bench.change(job)
    job = await bench.step(job)
    assert (job.status, job.attempts) == (JobStatus.SUCCEEDED, 1)
    assert job.provider_cost_usd == 0
    [media_id] = JobOut.of(job).media_ids
    async with bench.sessions() as db:
        media = await db.get_one(Media, media_id)
    assert media.workspace_id == job.workspace_id
    assert bench.thumbnails == [media_id]
    assert studio.paid == 1


async def test_battement_pendant_l_enregistrement_du_resultat(
    bench: Bench, studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`finish` écrit une ligne qui cite le job : le battement ne doit pas le bloquer."""
    monkeypatch.setattr(runner, "HEARTBEAT_S", 0.05)

    async def shoot(run: JobRun) -> Submission:
        return Submission(studio, studio.submit)

    async def finish(run: JobRun, db: AsyncSession, *_: Any) -> Output:
        cited = select(Job.id).where(Job.id == run.job.id)
        await db.execute(cited.with_for_update(read=True, key_share=True))
        await asyncio.sleep(0.5)
        return {}

    declare(monkeypatch, shoot, finish=finish, timeout_s=60)
    job = await bench.create(KIND, model_id=VIDEO)
    job = await asyncio.wait_for(bench.finish(job), 20)
    assert job.status == JobStatus.SUCCEEDED


async def test_panne_du_suivi_ne_repaie_pas(bench: Bench, studio: Studio) -> None:
    studio.poll_errors = [ProviderFailed(), ProviderRateLimited()]
    job = await bench.finish(await bench.create(KIND, model_id=VIDEO))
    assert (job.status, job.attempts, studio.paid) == (JobStatus.SUCCEEDED, 1, 1)


async def test_generation_echouee_est_redemandee(bench: Bench, studio: Studio) -> None:
    studio.fail_rate = 1
    job = await bench.step(await bench.create(KIND, model_id=VIDEO))
    await bench.change(job)
    job = await bench.step(job)
    assert (job.status, job.provider, job.attempts) == (JobStatus.RUNNING, None, 1)
    assert delay(job) == pytest.approx(30, abs=5)
    studio.fail_rate = 0
    await bench.change(job)
    job = await bench.finish(job)
    assert (job.status, job.attempts, studio.paid) == (JobStatus.SUCCEEDED, 2, 2)


async def test_generation_trop_longue(bench: Bench, studio: Studio) -> None:
    studio.delay_s = 600
    job = await bench.step(await bench.create(KIND, model_id=VIDEO))
    await bench.change(job, started_at=datetime.now(UTC) - timedelta(seconds=30))
    job = await bench.step(job)
    assert (job.status, job.progress_message) == (JobStatus.RUNNING, "Génération en cours")
    assert 50 < job.progress < 95
    await bench.change(job, started_at=datetime.now(UTC) - timedelta(seconds=61))
    job = await bench.step(job)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "provider_timeout")


async def test_arret_pendant_l_envoi_ne_paie_pas_deux_fois(bench: Bench, studio: Studio) -> None:
    job = await bench.create(KIND, model_id=VIDEO)
    await bench.change(job, status=JobStatus.RUNNING, attempts=1, provider="fake")
    job = await bench.step(job)
    assert (job.status, job.error_code, studio.paid) == (JobStatus.FAILED, "submission_lost", 0)


async def test_envoi_sans_reponse_n_est_pas_relance(bench: Bench, studio: Studio) -> None:
    studio.error = ProviderTimeout(retryable=False)
    job = await bench.finish(await bench.create(KIND, model_id=VIDEO))
    assert (job.status, studio.paid) == (JobStatus.FAILED, 1)


# ── API ──────────────────────────────────────────────────────────────────────


class User:
    def __init__(self, client: AsyncClient, tokens: TokenFactory, email: str) -> None:
        self.client, self.headers = client, tokens.headers(email)
        self.workspace = ""

    async def login(self) -> "User":
        me = (await self.client.get("/api/me", headers=self.headers)).json()
        self.workspace = me["workspaces"][0]["id"]
        self.headers["X-Workspace-Id"] = self.workspace
        return self

    async def call(self, method: str, path: str, json: Any = None) -> httpx.Response:
        return await self.client.request(method, f"/api{path}", json=json, headers=self.headers)


@pytest.fixture
def queue(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    sent: list[uuid.UUID] = []
    monkeypatch.setattr(tasks, "send", sent.append)
    return sent


@pytest.fixture
async def aicha(api: AsyncClient, tokens: TokenFactory, queue: Any) -> User:
    return await User(api, tokens, "aicha@neem.studio").login()


@pytest.fixture
async def kofi(api: AsyncClient, tokens: TokenFactory, queue: Any) -> User:
    return await User(api, tokens, "kofi@neem.studio").login()


async def test_creer_lire_relancer_annuler(
    aicha: User, bench: Bench, queue: list[uuid.UUID]
) -> None:
    body = {"seconds": 0, "fail": "invalid_input"}
    [created] = (await aicha.call("POST", "/jobs/demo", body)).json()
    job_id = uuid.UUID(created["id"])
    assert (created["status"], created["title"]) == ("pending", "Démonstration")
    assert queue == [job_id]
    assert not {"input", "output", "provider", "provider_cost_usd"} & set(created)

    await execute(job_id, bench.tools)
    failed: Json = (await aicha.call("GET", f"/jobs/{job_id}")).json()
    assert (failed["status"], failed["error_code"]) == ("failed", "provider_invalid_input")
    retried: Json = (await aicha.call("POST", f"/jobs/{job_id}/retry")).json()
    assert (retried["status"], retried["attempts"]) == ("pending", 0)
    assert retried["error_message"] is None
    assert queue == [job_id, job_id]
    assert (await aicha.call("POST", f"/jobs/{job_id}/retry")).status_code == 409
    assert (await aicha.call("POST", f"/jobs/{job_id}/cancel")).json()["status"] == "cancelled"
    assert (await aicha.call("POST", f"/jobs/{job_id}/cancel")).status_code == 409
    await execute(job_id, bench.tools)
    [listed] = (await aicha.call("GET", "/jobs")).json()
    assert listed["status"] == "cancelled"


async def test_resultat_en_retard_arrive_tout_seul(
    aicha: User, bench: Bench, studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fichier payé mais pas livré : le worker y retourne seul, sans clic ni second paiement."""

    async def broken(*_: Any, **__: Any) -> None:
        raise httpx.ReadTimeout("fichier muet")

    job = await bench.create(KIND, aicha.workspace, model_id=VIDEO)
    with monkeypatch.context() as outage:
        outage.setattr(FakeStorage, "write", broken)
        while not (job := await bench.step(job)).progress_message or job.progress < 90:
            await bench.change(job)
        # Bien plus d'essais que pour une génération ratée, de plus en plus espacés.
        for wait in (30, 60, 120, 300, 600, 600, 600):
            await bench.change(job)
            job = await bench.step(job)
            assert job.status == JobStatus.RUNNING and "arrive" in (job.progress_message or "")
            assert delay(job) == pytest.approx(wait, abs=5)
    await bench.change(job)
    job = await bench.step(job)
    assert (job.status, studio.paid) == (JobStatus.SUCCEEDED, 1)


async def test_resultat_jamais_livre(
    aicha: User, bench: Bench, studio: Studio, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Au bout d'un jour, on abandonne sans rien débiter ; Relancer refait une génération."""

    async def broken(*_: Any, **__: Any) -> None:
        raise httpx.ReadTimeout("fichier muet")

    job = await bench.create(KIND, aicha.workspace, model_id=VIDEO)
    with monkeypatch.context() as outage:
        outage.setattr(FakeStorage, "write", broken)
        while (job := await bench.step(job)).progress < 90:
            await bench.change(job)
        await bench.change(job, started_at=datetime.now(UTC) - timedelta(hours=25))
        job = await bench.step(job)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "result_lost")
    assert (await aicha.call("POST", f"/jobs/{job.id}/retry")).status_code == 200
    job = await bench.finish(job)
    assert (job.status, studio.paid) == (JobStatus.SUCCEEDED, 2)


async def test_isolation_entre_espaces(aicha: User, kofi: User, bench: Bench) -> None:
    job = await bench.create(workspace=aicha.workspace)
    assert (await kofi.call("GET", "/jobs")).json() == []
    for method, path in (("GET", ""), ("POST", "/retry"), ("POST", "/cancel")):
        assert (await kofi.call(method, f"/jobs/{job.id}{path}")).status_code == 404
    foreign = {"seconds": 0, "project_id": str(uuid.uuid4())}
    assert (await kofi.call("POST", "/jobs/demo", foreign)).status_code == 404


def test_demonstration_absente_en_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.main.get_settings", lambda: Settings(ENV="production"))
    paths = create_app().openapi()["paths"]
    assert "/api/jobs" in paths
    assert "/api/jobs/demo" not in paths


# ── Direct (SSE) ─────────────────────────────────────────────────────────────


async def test_flux_limite_a_son_espace(
    aicha: User, kofi: User, bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events, "MAX_STREAM_S", 1)
    monkeypatch.setattr(events, "PING_S", 0.2)
    mine = JobOut.of(await bench.create(workspace=aicha.workspace))
    other = JobOut.of(await bench.create(workspace=kofi.workspace))
    reading = asyncio.create_task(aicha.call("GET", "/events"))
    name = events.channel(mine.workspace_id)
    async with asyncio.timeout(10):
        while not dict(await bench.redis.pubsub_numsub(name)).get(name):  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    await events.publish(EventType.CREATED, other, bench.redis)
    await events.publish(EventType.CREATED, mine, bench.redis)
    response = await reading
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text.startswith("event: ready\n")
    assert "event: job.created\ndata: {" in response.text
    assert str(mine.id) in response.text
    assert str(other.id) not in response.text
    assert kofi.workspace not in response.text


async def test_flux_exige_un_jeton_et_l_acces(aicha: User, kofi: User) -> None:
    anonymous = {"X-Workspace-Id": aicha.workspace}
    assert (await aicha.client.get("/api/events", headers=anonymous)).status_code == 401
    intruder = {**kofi.headers, "X-Workspace-Id": aicha.workspace}
    assert (await aicha.client.get("/api/events", headers=intruder)).status_code == 403


async def test_sans_redis_l_api_repond(
    api: AsyncClient, tokens: TokenFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Redis en panne : le job est créé (le worker le trouvera), seul le direct manque."""

    def refuse(_: uuid.UUID) -> None:
        raise ConnectionError("redis")

    monkeypatch.setattr(tasks, "send", refuse)
    # Journal neuf : celui du module a pu être mis en cache par un test précédent
    # (cache_logger_on_first_use), et capture_logs ne verrait plus ses messages.
    monkeypatch.setattr(events, "logger", structlog.get_logger("app.jobs"))
    user = await User(api, tokens, "aicha@neem.studio").login()
    with structlog.testing.capture_logs() as logs:
        assert (await user.call("POST", "/jobs/demo", {"seconds": 0})).status_code == 201
    assert {log["event"] for log in logs} >= {"event_not_published", "job_not_sent"}
    assert (await user.call("GET", "/events")).status_code == 503


# ── Webhooks ─────────────────────────────────────────────────────────────────

NERE = Aggregator(
    name="nere",
    webhook=Webhook(
        id="data.id",
        signature="X-Signature",
        prefix="v1,",
        encoding="base64",
        headers={"timestamp": "X-Timestamp"},
        message="{timestamp}.{body}",
    ),
)


@pytest.fixture
def nere(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(webhooks, "load_aggregators", lambda: {"nere": NERE})
    settings = get_settings().model_copy(
        update={"AI_WEBHOOK_SECRETS": {"nere": SecretStr("secret")}}
    )
    monkeypatch.setattr(router, "get_settings", lambda: settings)


def signed(body: bytes, secret: str = "secret", age_s: int = 0) -> dict[str, str]:
    stamp = str(int(time.time()) - age_s)
    digest = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).digest()
    signature = base64.b64encode(digest).decode()
    return {"X-Timestamp": stamp, "X-Signature": f"v1,AAAA v1,{signature}"}


async def hook(api: AsyncClient, body: bytes, headers: dict[str, str], name: str = "nere") -> int:
    response = await api.post(f"/api/webhooks/providers/{name}", content=body, headers=headers)
    return response.status_code


@pytest.mark.usefixtures("nere")
async def test_webhook_reveille_le_job_une_seule_fois(
    api: AsyncClient, bench: Bench, queue: list[uuid.UUID]
) -> None:
    job = await bench.create()
    await bench.change(
        job,
        status=JobStatus.RUNNING,
        provider="nere",
        provider_job_id="r-é1",
        next_run_at=datetime.now(UTC) + timedelta(seconds=60),
    )
    body = json.dumps({"data": {"id": "r-é1"}}, ensure_ascii=False).encode()
    assert await hook(api, body, signed(body)) == 204
    assert queue == [job.id]
    assert delay(await bench.get(job.id)) < 5
    await bench.redis.set(busy_key(job.id), "busy")  # un worker s'en occupe
    assert await hook(api, body, signed(body)) == 204
    unknown = b'{"data": {"id": "autre"}}'
    assert await hook(api, unknown, signed(unknown)) == 204
    assert queue == [job.id]


@pytest.mark.usefixtures("nere")
async def test_webhook_non_signe_refuse(api: AsyncClient, redis: Any) -> None:
    body = b'{"data": {"id": "r1"}}'
    assert await hook(api, body, {}) == 401
    assert await hook(api, body, signed(body, secret="faux")) == 401
    assert await hook(api, body, signed(body, age_s=3600)) == 401
    assert await hook(api, body + b" ", signed(body)) == 401
    assert await hook(api, body, signed(body), name="inconnu") == 404
    assert await hook(api, b"[]", signed(b"[]")) == 400
    huge = b"x" * 1_000_001
    assert await hook(api, huge, signed(huge)) == 413


def test_adresse_du_webhook_seulement_si_tout_est_pret() -> None:
    ready: Json = {
        "API_PUBLIC_URL": "https://api.neem.test/",
        "AI_WEBHOOK_SECRETS": {"nere": SecretStr("s")},
    }
    settings = get_settings()
    assert webhook_url(NERE, settings.model_copy(update=ready)) == (
        "https://api.neem.test/api/webhooks/providers/nere"
    )
    for name in ready:
        partial = {key: value for key, value in ready.items() if key != name}
        assert webhook_url(NERE, settings.model_copy(update=partial)) is None


# ── Divers ───────────────────────────────────────────────────────────────────


async def test_creation_controlee(bench: Bench) -> None:
    with pytest.raises(ValueError, match="inconnu"):
        await bench.create("rien.du_tout")
    # Coût réservé au lancement : un espace sans crédits est refusé (voir test_credits.py).
    with pytest.raises(AppError, match="insuffisants"):
        await bench.create(DEMO_FFMPEG, credits_estimated=2)


async def test_sans_redis_le_job_va_jusqu_au_bout(monkeypatch: pytest.MonkeyPatch) -> None:
    """Développement avec CELERY_TASK_ALWAYS_EAGER : mené jusqu'au bout par l'appelant."""
    steps = [datetime.now(UTC), datetime.now(UTC), None]
    ran: list[uuid.UUID] = []

    async def step(job_id: uuid.UUID, tools: Tools) -> None:
        assert tools.redis is None
        ran.append(job_id)

    async def due(*_: Any) -> datetime | None:
        return steps.pop(0)

    monkeypatch.setattr(tasks, "execute", step)
    monkeypatch.setattr(tasks, "_next_run", due)
    await tasks._run(uuid.uuid4(), until_done=True)
    assert len(ran) == 3
