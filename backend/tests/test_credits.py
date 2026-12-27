"""Crédits : réservation, débit, remboursement, concurrence, journal en ajout seul, API."""

# Fixtures importées de test_jobs : pytest les reconnaît sous le même nom que les paramètres.
# ruff: noqa: F811

import asyncio
import uuid
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError

from app.core.errors import AppError
from app.modules.accounts.models import User as UserRow
from app.modules.accounts.models import Workspace, WorkspaceKind
from app.modules.catalog.models import AiModel
from app.modules.catalog.rules import PricingUnit
from app.modules.catalog.seed import seed_catalog
from app.modules.credits import service as credits
from app.modules.credits.models import CreditAccount, CreditLedger
from app.modules.credits.rules import CreditEntryType, fmt, price
from app.modules.credits.schemas import EstimateItem
from app.modules.jobs.handlers import DEMO
from app.modules.jobs.models import Job
from app.modules.jobs.rules import JobStatus
from app.modules.jobs.runner import execute
from app.modules.jobs.service import JobSpec, change_status, create_job, create_jobs

# Fixtures partagées avec les tests des jobs.
from tests.test_jobs import (  # noqa: F401
    CATALOG,
    Bench,
    Sessions,
    User,
    aicha,
    bench,
    kofi,
    queue,
    redis,
)

pytestmark = pytest.mark.usefixtures("redis")


async def new_space(sessions: Sessions, credit: int = 50) -> uuid.UUID:
    async with sessions() as db, db.begin():
        space = Workspace(name="Atelier", kind=WorkspaceKind.BRAND)
        db.add(space)
        await db.flush()
        await credits.open_account(db, space.id)
        await credits.give_welcome(db, space.id, credit)
        return space.id


async def account(sessions: Sessions, workspace_id: uuid.UUID) -> tuple[int, int]:
    async with sessions() as db:
        row = await db.get_one(CreditAccount, workspace_id)
        return row.balance, row.reserved


async def launch(sessions: Sessions, workspace_id: uuid.UUID, amount: int = 6, **input: Any) -> Job:
    async with sessions() as db, db.begin():
        job = await create_job(
            db,
            kind=DEMO,
            input={"seconds": 0, **input},
            workspace_id=workspace_id,
            credits_estimated=amount,
        )
    async with sessions() as db:
        return await db.get_one(Job, job.id)


async def assert_ledger_matches(sessions: Sessions, workspace_id: uuid.UUID) -> None:
    """Le solde est toujours la somme du journal."""
    async with sessions() as db:
        sums = (
            await db.execute(
                select(
                    func.coalesce(func.sum(CreditLedger.delta_balance), 0),
                    func.coalesce(func.sum(CreditLedger.delta_reserved), 0),
                ).where(CreditLedger.workspace_id == workspace_id)
            )
        ).one()
    assert tuple(sums) == await account(sessions, workspace_id)


# ── Critères d'acceptation ───────────────────────────────────────────────────


async def test_job_reussi_debite(bench: Bench) -> None:
    space = await new_space(bench.sessions)
    job = await launch(bench.sessions, space)
    assert await account(bench.sessions, space) == (
        50,
        6,
    )  # 44 affichés pendant le job
    job = await bench.finish(job)
    assert job.status == JobStatus.SUCCEEDED
    assert job.credits_charged == 6
    assert await account(bench.sessions, space) == (44, 0)
    await assert_ledger_matches(bench.sessions, space)


async def test_job_echoue_ne_coute_rien(bench: Bench) -> None:
    space = await new_space(bench.sessions)
    job = await bench.finish(await launch(bench.sessions, space, fail="invalid_input"))
    assert (job.status, job.credits_charged) == (JobStatus.FAILED, 0)
    assert await account(bench.sessions, space) == (50, 0)
    await assert_ledger_matches(bench.sessions, space)


async def test_job_annule_ne_coute_rien(bench: Bench) -> None:
    space = await new_space(bench.sessions)
    job = await launch(bench.sessions, space)
    async with bench.sessions() as db, db.begin():
        locked = await db.get_one(Job, job.id, with_for_update=True)
        await change_status(db, locked, JobStatus.CANCELLED)
    assert await account(bench.sessions, space) == (50, 0)


async def test_vingt_lancements_simultanes_dix_acceptes(bench: Bench) -> None:
    space = await new_space(bench.sessions, 50)
    results = await asyncio.gather(
        *(launch(bench.sessions, space, 5) for _ in range(20)), return_exceptions=True
    )
    accepted = [r for r in results if isinstance(r, Job)]
    refused = [r for r in results if isinstance(r, AppError)]
    assert (len(accepted), len(refused)) == (10, 10)
    assert {e.status_code for e in refused} == {402}
    assert await account(bench.sessions, space) == (50, 50)
    async with bench.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Job)) == 10  # refusés : annulés
    await assert_ledger_matches(bench.sessions, space)


async def test_double_reglement_un_seul_debit(bench: Bench) -> None:
    """Webhook reçu deux fois, ou deux workers : la réservation n'est débitée qu'une fois."""
    space = await new_space(bench.sessions)
    job = await launch(bench.sessions, space)

    async def settle() -> None:
        async with bench.sessions() as db, db.begin():
            row = await db.get_one(Job, job.id)
            await credits.capture(db, row)

    await asyncio.gather(settle(), settle())
    await settle()
    await credits_release_too(bench.sessions, job.id)
    assert await account(bench.sessions, space) == (44, 0)
    async with bench.sessions() as db:
        types = (
            await db.scalars(select(CreditLedger.entry_type).where(CreditLedger.job_id == job.id))
        ).all()
        assert sorted(types) == ["capture", "reserve"]
        assert (await db.get_one(Job, job.id)).credits_charged == 6


async def credits_release_too(sessions: Sessions, job_id: uuid.UUID) -> None:
    """Un remboursement après débit n'a pas d'effet non plus."""
    async with sessions() as db, db.begin():
        await credits.release(db, await db.get_one(Job, job_id))


# ── Règles ───────────────────────────────────────────────────────────────────


async def test_solde_insuffisant_refuse(bench: Bench) -> None:
    space = await new_space(bench.sessions, 5)
    with pytest.raises(AppError) as refused:
        await launch(bench.sessions, space, 6)
    assert (refused.value.status_code, refused.value.code) == (402, "insufficient_credits")
    assert refused.value.details == {"needed": 6, "available": 5, "missing": 1}
    assert await account(bench.sessions, space) == (5, 0)


async def test_lot_tout_ou_rien(bench: Bench) -> None:
    space = await new_space(bench.sessions, 20)
    spec = JobSpec(DEMO, {"seconds": 0}, credits_estimated=6)
    async with bench.sessions() as db, db.begin():
        with pytest.raises(AppError):
            await create_jobs(db, [spec] * 4, workspace_id=space)
    assert await account(bench.sessions, space) == (20, 0)
    async with bench.sessions() as db, db.begin():
        jobs = await create_jobs(db, [spec] * 3, workspace_id=space, reason="Génération — 3 plans")
    assert await account(bench.sessions, space) == (20, 18)
    async with bench.sessions() as db:
        batches = set(
            await db.scalars(
                select(CreditLedger.batch_id).where(CreditLedger.job_id.in_([j.id for j in jobs]))
            )
        )
    assert len(batches) == 1 and None not in batches


async def test_relancer_reserve_a_nouveau(bench: Bench) -> None:
    space = await new_space(bench.sessions, 6)
    job = await bench.finish(await launch(bench.sessions, space, fail="invalid_input"))
    async with bench.sessions() as db, db.begin():
        row = await db.get_one(Job, job.id, with_for_update=True)
        await change_status(db, row, JobStatus.PENDING)
        row.input = {"seconds": 0}
        row.next_run_at = func.now()
    assert await account(bench.sessions, space) == (6, 6)
    job = await bench.finish(job)
    assert job.status == JobStatus.SUCCEEDED
    assert await account(bench.sessions, space) == (0, 0)
    async with bench.sessions() as db:
        runs = (
            await db.execute(
                select(CreditLedger.job_run, CreditLedger.entry_type)
                .where(CreditLedger.job_id == job.id)
                .order_by(CreditLedger.created_at)
            )
        ).all()
    assert [tuple(r) for r in runs] == [
        (1, "reserve"),
        (1, "release"),
        (2, "reserve"),
        (2, "capture"),
    ]


async def test_relancer_sans_credits_refuse(bench: Bench) -> None:
    space = await new_space(bench.sessions, 6)
    job = await bench.finish(await launch(bench.sessions, space, fail="invalid_input"))
    await launch(bench.sessions, space, 1)  # le solde ne suffit plus pour 6
    async with bench.sessions() as db, db.begin():
        row = await db.get_one(Job, job.id, with_for_update=True)
        with pytest.raises(AppError) as refused:
            await change_status(db, row, JobStatus.PENDING)
    assert refused.value.status_code == 402


async def test_job_gratuit_sans_ecriture(bench: Bench) -> None:
    space = await new_space(bench.sessions)
    await bench.finish(await launch(bench.sessions, space, 0))
    async with bench.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(CreditLedger)) == 1  # bienvenue


async def test_bienvenue_une_seule_fois(bench: Bench) -> None:
    space = await new_space(bench.sessions)
    with pytest.raises(DBAPIError):
        async with bench.sessions() as db, db.begin():
            await credits.give_welcome(db, space, 50)


@pytest.mark.parametrize(
    ("cost", "unit", "quantity", "expected"),
    [
        # Toujours un nombre entier, arrondi au crédit supérieur, minimum 1.
        ("0.819", PricingUnit.PER_SECOND, 30, 25),  # 360p, 30 s : 24,57
        ("2.457", PricingUnit.PER_SECOND, 30, 74),  # 720p, 30 s : 73,71
        ("0.09", PricingUnit.PER_IMAGE, 1, 1),
        ("1.194", PricingUnit.PER_IMAGE, 1, 2),
        ("2", PricingUnit.PER_IMAGE, 1, 2),
        ("0.0696", PricingUnit.PER_CALL, 1, 1),
        ("3", PricingUnit.PER_1000_CHARS, 1500, 5),
        ("0", PricingUnit.PER_CALL, 1, 0),  # gratuit
    ],
)
def test_prix(cost: str, unit: PricingUnit, quantity: int, expected: int) -> None:
    result = price(Decimal(cost), unit, quantity)
    assert (result, type(result)) == (expected, int)


def test_montants_affiches() -> None:
    assert (fmt(53), fmt(1250)) == ("53", "1\u202f250")


# Gemini Omni Flash 1.2 en 360p : 0,0273 $ la seconde, soit 1,092 crédit.
VIDEO_360P = uuid.UUID("da213bfd-79cf-4e14-9e52-408e6af2ca99")


async def test_estimation(bench: Bench) -> None:
    async with bench.sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
        video = await db.get_one(AiModel, VIDEO_360P)
        # 16,38 crédits ; puis 3 plans de 5,46 crédits, chacun arrondi à 6.
        whole = EstimateItem(model_id=VIDEO_360P, duration_s=15)
        assert credits.estimate(video, whole) == 17
        shots = EstimateItem(model_id=VIDEO_360P, duration_s=5, count=3)
        assert credits.estimate(video, shots) == 18


async def test_prix_d_une_video_par_qualite(bench: Bench) -> None:
    async with bench.sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
        assert await credits.video_costs(db, 30) == {
            "360p": 33,
            "480p": 43,
            "720p": 72,
            "1080p": 148,
            "4k": 192,
        }
        # Plus aucun modèle actif dans une qualité : elle disparaît.
        await db.execute(update(AiModel).where(AiModel.quality == "4k").values(is_active=False))
        assert "4k" not in await credits.video_costs(db, 30)


# ── Journal en ajout seul ────────────────────────────────────────────────────


async def test_journal_ni_modifie_ni_efface(bench: Bench) -> None:
    space = await new_space(bench.sessions)
    job = await launch(bench.sessions, space)
    for statement in (
        update(CreditLedger).values(delta_balance=500),
        update(CreditLedger).values(reason="autre"),
        delete(CreditLedger),
        delete(Job).where(Job.id == job.id),  # un job ne part pas seul avec ses lignes
    ):
        with pytest.raises(DBAPIError, match="ajout seul"):
            async with bench.sessions() as db, db.begin():
                await db.execute(statement)
    async with bench.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(CreditLedger)) == 2


async def test_suppression_de_l_espace_emporte_le_journal(bench: Bench) -> None:
    space = await new_space(bench.sessions)
    await bench.finish(await launch(bench.sessions, space))
    async with bench.sessions() as db, db.begin():
        await db.execute(delete(Workspace).where(Workspace.id == space))
    async with bench.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(CreditLedger)) == 0
        assert await db.get(CreditAccount, space) is None


async def test_administrateur_supprime_la_ligne_reste(bench: Bench) -> None:
    space = await new_space(bench.sessions)
    async with bench.sessions() as db, db.begin():
        admin = UserRow(id=uuid.uuid4(), email="admin@neem.studio", is_platform_admin=True)
        db.add(admin)
        await db.flush()
        await credits.grant(db, space, 10, "Geste commercial", admin.id)
    async with bench.sessions() as db, db.begin():
        await db.execute(delete(UserRow).where(UserRow.id == admin.id))
    async with bench.sessions() as db:
        line = await db.scalar(
            select(CreditLedger).where(CreditLedger.entry_type == CreditEntryType.GRANT)
        )
        assert line is not None
        assert (line.delta_balance, line.created_by) == (10, None)


# ── API ──────────────────────────────────────────────────────────────────────


async def test_nouveau_compte_50_credits_autres_espaces_0(aicha: User) -> None:
    balance = (await aicha.call("GET", "/credits/balance")).json()
    assert balance == {"balance": 50, "reserved": 0, "available": 50}
    created = (await aicha.call("POST", "/workspaces", {"name": "Agence", "kind": "agency"})).json()
    other = {**aicha.headers, "X-Workspace-Id": created["id"]}
    response = await aicha.client.get("/api/credits/balance", headers=other)
    assert response.json()["available"] == 0


async def test_lancer_relire_historique(aicha: User, bench: Bench, queue: Any) -> None:
    async with bench.sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
    studio = str(CATALOG.studios[0].id)
    created = await aicha.call("POST", "/projects", {"name": "Sérum Éclat", "studio_id": studio})
    project = created.json()
    body = {"seconds": 0, "credits": 6, "count": 6, "project_id": project["id"]}
    jobs = (await aicha.call("POST", "/jobs/demo", body)).json()
    assert len(jobs) == 6
    assert (await aicha.call("GET", "/credits/balance")).json()["available"] == 14
    refused = await aicha.call("POST", "/jobs/demo", {"seconds": 0, "credits": 15})
    assert refused.status_code == 402
    assert refused.json()["error"]["code"] == "insufficient_credits"
    for job in jobs[:4]:
        await execute(uuid.UUID(job["id"]), bench.tools)
    async with bench.sessions() as db, db.begin():
        for job in jobs[4:]:
            row = await db.get_one(Job, uuid.UUID(job["id"]), with_for_update=True)
            await change_status(db, row, JobStatus.CANCELLED)
    assert (await aicha.call("GET", "/credits/balance")).json() == {
        "balance": 26,
        "reserved": 0,
        "available": 26,
    }
    page = (await aicha.call("GET", "/credits/ledger")).json()
    assert page["has_more"] is False
    generation, welcome = page["items"]
    assert generation["reason"] == f"Génération — Démonstration, 6 tâches ({project['name']})"
    assert (generation["amount"], generation["jobs"], generation["jobs_launched"]) == (
        -24,
        4,
        6,
    )
    assert generation["project_name"] == project["name"]
    assert (welcome["entry_type"], welcome["amount"]) == ("welcome", 50)


async def test_estimation_api(aicha: User, bench: Bench) -> None:
    async with bench.sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
    items = [
        {"model_id": str(VIDEO_360P), "duration_s": 7},
        {"model_id": str(VIDEO_360P), "duration_s": 5, "count": 2},
    ]
    response = (await aicha.call("POST", "/credits/estimate", {"items": items})).json()
    assert response["total"] == 8 + 2 * 6
    unknown = [{"model_id": str(uuid.uuid4())}]
    assert (await aicha.call("POST", "/credits/estimate", {"items": unknown})).status_code == 404


async def test_offrir_reserve_aux_admins(aicha: User, kofi: User, bench: Bench) -> None:
    body = {"workspace_id": kofi.workspace, "amount": 100, "reason": "Lancement"}
    assert (await aicha.call("POST", "/admin/credits/grant", body)).status_code == 403
    async with bench.sessions() as db, db.begin():
        await db.execute(
            update(UserRow)
            .where(UserRow.email == "aicha@neem.studio")
            .values(is_platform_admin=True)
        )
    granted = (await aicha.call("POST", "/admin/credits/grant", body)).json()
    assert granted["available"] == 150
    line = (await kofi.call("GET", "/credits/ledger")).json()["items"][0]
    assert (line["reason"], line["amount"]) == ("Lancement", 100)


async def test_credits_isoles_entre_espaces(aicha: User, kofi: User) -> None:
    await aicha.call("POST", "/jobs/demo", {"seconds": 0, "credits": 10})
    assert (await kofi.call("GET", "/credits/balance")).json()["available"] == 50
    assert len((await kofi.call("GET", "/credits/ledger")).json()["items"]) == 1
