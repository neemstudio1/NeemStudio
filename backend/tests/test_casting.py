"""Étapes Casting et Références : attribution des rôles, création de talent, références.

Sans fournisseur réel : FakeLLM et FakeImageProvider (mode factice).
"""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, update

from app.main import create_app
from app.modules.ai_gateway.errors import ProviderFailed
from app.modules.ai_gateway.fake import FakeLLM
from app.modules.ai_gateway.interfaces import LLMMessage
from app.modules.catalog import service as catalog_service
from app.modules.catalog.seed import seed_catalog
from app.modules.jobs import tasks
from app.modules.jobs.models import Job
from app.modules.jobs.rules import JobStatus
from app.modules.jobs.runner import Tools, execute
from app.modules.media.models import Media
from app.modules.media.storage import get_storage
from app.modules.media.tasks import get_thumbnail_queue
from app.modules.talents import creation
from app.modules.talents import handlers as talent_handlers
from app.modules.talents.models import Talent
from app.modules.talents.rules import Gender
from app.modules.talents.seed import load_talents, seed_talents
from tests.conftest import TokenFactory
from tests.test_media import FakeStorage
from tests.test_products import CATALOG, User, settings_with
from tests.test_scripts import generate, project_ready

Json = dict[str, Any]
TALENTS = {t.name.split()[0]: str(t.id) for t in load_talents()}
TERMINAL = {JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED}


@pytest.fixture
def storage(tmp_path: Path) -> FakeStorage:
    return FakeStorage(tmp_path)


@pytest.fixture
async def client(
    sessions: Any, tokens: TokenFactory, storage: FakeStorage, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setattr(tasks, "send", lambda _: None)
    async with sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
        await seed_talents(db, storage)
    catalog_service.invalidate_cache()
    app = create_app()
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_thumbnail_queue] = lambda: lambda _: None
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as http:
        yield http
    catalog_service.invalidate_cache()


@pytest.fixture
def worker(sessions: Any, storage: FakeStorage) -> Tools:
    return Tools(
        sessions=sessions,
        redis=None,
        storage=storage,
        settings=settings_with(AI_PROVIDER_MODE="fake", AI_FAKE_DELAY_S=0),
        thumbnails=lambda _: None,
    )


@pytest.fixture
async def aicha(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, "aicha@neem.studio").login()


@pytest.fixture
async def kofi(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, "kofi@neem.studio").login()


async def run(job: Json, worker: Tools, sessions: Any) -> Job:
    """Exécute le job jusqu'au bout (une demande suivie peut demander plusieurs passages)."""
    for _ in range(10):
        await execute(uuid.UUID(job["id"]), worker)
        async with sessions() as db:
            found: Job = await db.get_one(Job, uuid.UUID(job["id"]))
        if JobStatus(found.status) in TERMINAL:
            return found
        async with sessions() as db, db.begin():  # le prochain passage, tout de suite
            await db.execute(
                update(Job).where(Job.id == found.id).values(next_run_at=datetime.now(UTC))
            )
    raise AssertionError("le job ne se termine pas")


async def at_casting(user: User, worker: Tools, storage: FakeStorage, studio: str) -> Json:
    """Projet dont les étapes Produit et Script sont validées : le Casting est ouvert."""
    project = await project_ready(user, storage, studio)
    await generate(user, worker, project)
    await user.ok("POST", f"/projects/{project['id']}/steps/script/validate")
    return project


async def available(user: User) -> Decimal:
    return Decimal((await user.ok("GET", "/credits/balance"))["available"])


# ── Catalogue ───────────────────────────────────────────────────────────────


def test_prompts_de_casting_et_de_references_par_studio() -> None:
    for studio in CATALOG.studios:
        has_cast = studio.profile is None or bool(studio.profile.roles)
        if studio.name == "Voice / WhatsApp":
            continue
        assert studio.references_prompt, studio.name
        assert bool(studio.casting_prompt) == has_cast, studio.name


def test_trois_voix_proches_du_talent() -> None:
    voices = creation.propose_voices(Gender.FEMALE, 28, "fr")
    assert len(voices) == 3
    assert all(v.gender is Gender.FEMALE and v.language == "fr" for v in voices)
    men = creation.propose_voices(Gender.MALE, 35, "en")
    assert men[0].gender is Gender.MALE and men[0].language == "en"


# ── Casting ─────────────────────────────────────────────────────────────────


async def test_podcast_casting_valide_seulement_avec_les_2_roles(
    aicha: User, worker: Tools, storage: FakeStorage
) -> None:
    project = await at_casting(aicha, worker, storage, "Podcast Studio")
    base = f"/projects/{project['id']}"
    cast = await aicha.ok("GET", f"{base}/cast")
    assert [r["key"] for r in cast["roles"]] == ["h1", "h2"]
    assert all(r["talent"] is None for r in cast["roles"])
    assert Decimal(cast["create_cost"]) == 6

    refused = await aicha.call("POST", f"{base}/steps/cast/validate")
    assert refused.status_code == 422 and len(refused.json()["error"]["details"]["missing"]) == 2

    cast = await aicha.ok("PUT", f"{base}/cast", {"roles": {"h1": TALENTS["Kofi"]}})
    assert cast["roles"][0]["talent"]["name"].startswith("Kofi")
    refused = await aicha.call("POST", f"{base}/steps/cast/validate")
    assert refused.status_code == 422 and refused.json()["error"]["details"]["missing"] == [
        "Talent pour « Co-hôte »"
    ]

    # Un talent ne joue qu'un rôle ; un rôle inconnu est refusé.
    twice = await aicha.call("PUT", f"{base}/cast", {"roles": {"h2": TALENTS["Kofi"]}})
    assert twice.status_code == 409
    unknown = await aicha.call("PUT", f"{base}/cast", {"roles": {"host": TALENTS["Awa"]}})
    assert unknown.status_code == 422

    await aicha.ok("PUT", f"{base}/cast", {"roles": {"h2": TALENTS["Awa"]}})
    validated = await aicha.ok("POST", f"{base}/steps/cast/validate")
    assert validated["current_step"] == "refs"
    sheet = await aicha.ok("GET", f"/talents/{TALENTS['Kofi']}")
    assert sheet["usage_count"] == 1

    # Validé : le casting ne se modifie plus sans rouvrir l'étape.
    locked = await aicha.call("PUT", f"{base}/cast", {"roles": {"h2": None}})
    assert locked.status_code == 409


async def test_talent_d_un_autre_espace_refuse(
    aicha: User, kofi: User, worker: Tools, storage: FakeStorage, sessions: Any
) -> None:
    job = await kofi.ok("POST", "/talents", {"description": "homme 40 ans, Lomé, chauffeur"})
    done = await run(job, worker, sessions)
    project = await at_casting(aicha, worker, storage, "UGC Studio")
    response = await aicha.call(
        "PUT",
        f"/projects/{project['id']}/cast",
        {"roles": {"host": (done.output or {})["result_id"]}},
    )
    assert response.status_code == 404


# ── Création de talent ──────────────────────────────────────────────────────


async def test_creer_un_talent_portrait_fiche_3_voix_6_credits(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[list[LLMMessage]] = []
    fake = FakeLLM(delay_s=0)
    original = fake.complete

    async def spy(messages: Any, *args: Any, **kwargs: Any) -> Any:
        sent.append(list(messages))
        return await original(messages, *args, **kwargs)

    monkeypatch.setattr(fake, "complete", spy)
    monkeypatch.setattr(talent_handlers, "get_llm", lambda *_: fake)
    project = await at_casting(aicha, worker, storage, "UGC Studio")
    before = await available(aicha)

    job = await aicha.ok(
        "POST",
        "/talents",
        {
            "description": "femme 28 ans, Cotonou, coiffeuse, joyeuse",
            "gender": "female",
            "age": 28,
            "city": "Cotonou",
            "project_id": project["id"],
        },
    )
    assert Decimal(job["credits_estimated"]) == 6
    assert await available(aicha) == before - 6  # réservés
    done = await run(job, worker, sessions)
    assert done.status == JobStatus.SUCCEEDED and done.credits_charged == 6
    assert await available(aicha) == before - 6

    talent_id = (done.output or {})["result_id"]
    sheet = await aicha.ok("GET", f"/talents/{talent_id}")
    assert not sheet["is_public"] and sheet["can_edit"]
    assert (sheet["age"], sheet["city"]) == (28, "Cotonou")
    assert sheet["portrait_url"]
    assert [v["slot"] for v in sheet["views"]] == ["face", "three_quarter", "profile", "full_body"]
    voices = await aicha.ok("GET", f"/talents/{talent_id}/voices")
    assert len(voices) == 3 and sum(v["is_current"] for v in voices) == 1
    assert sheet["voice_label"] == next(v["label"] for v in voices if v["is_current"])
    # Les consignes de casting du Studio UGC guident l'IA ; la demande arrive comme donnée.
    assert "Consignes du Studio « UGC Studio »" in sent[0][0].content
    assert "Cotonou" in sent[0][1].content and "<demande>" in sent[0][1].content

    # Le talent est privé : visible dans l'espace, et attribuable au rôle.
    cast = await aicha.ok("PUT", f"/projects/{project['id']}/cast", {"roles": {"host": talent_id}})
    assert cast["roles"][0]["talent"]["id"] == talent_id

    # Changer de voix parmi les propositions.
    other = next(v for v in voices if not v["is_current"])
    changed = await aicha.ok("PUT", f"/talents/{talent_id}/voice", {"voice_id": other["id"]})
    assert changed["voice_label"] == other["label"]
    public = await aicha.call(
        "PUT", f"/talents/{TALENTS['Aïcha']}/voice", {"voice_id": other["id"]}
    )
    assert public.status_code == 403


async def test_echec_de_creation_rien_n_est_debite(
    aicha: User, worker: Tools, sessions: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_: Any, **__: Any) -> Any:
        raise ProviderFailed(detail="simulé", retryable=False)

    monkeypatch.setattr(talent_handlers, "draw", broken)
    before = await available(aicha)
    async with sessions() as db:
        talents_before = await db.scalar(select(func.count()).select_from(Talent))
    job = await aicha.ok("POST", "/talents", {"description": "homme 35 ans, Accra, DJ"})
    done = await run(job, worker, sessions)
    assert done.status == JobStatus.FAILED and done.credits_charged == 0
    assert await available(aicha) == before
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Talent)) == talents_before


async def test_demande_vide_refusee(aicha: User) -> None:
    response = await aicha.call("POST", "/talents", {"description": "  "})
    assert response.status_code == 422


# ── Références ──────────────────────────────────────────────────────────────


async def test_references_valides_seulement_quand_les_3_blocs_sont_approuves(
    aicha: User, worker: Tools, storage: FakeStorage, sessions: Any
) -> None:
    project = await at_casting(aicha, worker, storage, "UGC Studio")
    base = f"/projects/{project['id']}"
    await aicha.ok("PUT", f"{base}/cast", {"roles": {"host": TALENTS["Aïcha"]}})
    await aicha.ok("POST", f"{base}/steps/cast/validate")

    refs = await aicha.ok("GET", f"{base}/refs")
    blocks = {b["block"]: b for b in refs["blocks"]}
    assert all(b["required"] and not b["approved"] for b in blocks.values())
    assert refs["characters"][0]["talent"]["name"].startswith("Aïcha")
    character = refs["characters"][0]
    assert len(character["views"]) == 4 and len(character["expressions"]) == 6
    assert [s["label"] for s in refs["sets"]] == ["Salle de bain — matin", "Séjour — golden hour"]
    assert all(s["image"] is None and s["placeholder_url"] for s in refs["sets"])
    assert len(refs["product"]) == 1 and refs["product"][0]["id"] is None
    refused = await aicha.call("POST", f"{base}/steps/refs/validate")
    assert refused.status_code == 422 and len(refused.json()["error"]["details"]["missing"]) == 3

    # Décors : pas d'approbation sans image ; une image par décor, 3 crédits chacune.
    early = await aicha.call("POST", f"{base}/refs/set/approve")
    assert early.status_code == 422
    before = await available(aicha)
    for position in (0, 1):
        job = await aicha.ok("POST", f"{base}/refs/sets/{position}/generate")
        assert Decimal(job["credits_estimated"]) == 3
        done = await run(job, worker, sessions)
        assert done.status == JobStatus.SUCCEEDED, done.error_message
    assert await available(aicha) == before - 6
    refs = await aicha.ok("GET", f"{base}/refs")
    assert {(j["kind"], j["position"]) for j in refs["jobs"]} == {("refs.set", 0), ("refs.set", 1)}
    first = refs["sets"][0]["image"]["media_id"]
    # Une variante remplace l'image du décor ; l'ancienne reste dans les médias.
    await run(await aicha.ok("POST", f"{base}/refs/sets/0/generate"), worker, sessions)
    refs = await aicha.ok("GET", f"{base}/refs")
    assert refs["sets"][0]["image"]["media_id"] != first
    async with sessions() as db:
        assert await db.get(Media, uuid.UUID(first)) is not None
    await aicha.ok("POST", f"{base}/refs/set/approve")

    # Produit : les photos de la fiche deviennent des références à l'approbation.
    refs = await aicha.ok("POST", f"{base}/refs/product/approve")
    assert refs["product"][0]["id"] is not None
    refs = await aicha.ok("POST", f"{base}/refs/character/approve")
    assert all(b["approved"] for b in refs["blocks"])

    # Un packshot (1,5 crédit) arrive non approuvé : le bloc Produit repasse à approuver.
    job = await aicha.ok("POST", f"{base}/refs/product/packshot")
    assert Decimal(job["credits_estimated"]) == Decimal("1.5")
    await run(job, worker, sessions)
    refs = await aicha.ok("GET", f"{base}/refs")
    assert [p["label"] for p in refs["product"]] == ["Photo 1", "Packshot"]
    assert not {b["block"]: b for b in refs["blocks"]}["product"]["approved"]
    refused = await aicha.call("POST", f"{base}/steps/refs/validate")
    assert refused.json()["error"]["details"]["missing"] == ["Produit approuvé"]

    await aicha.ok("POST", f"{base}/refs/product/approve")
    validated = await aicha.ok("POST", f"{base}/steps/refs/validate")
    assert validated["current_step"] == "board"


async def test_changer_le_casting_annule_l_approbation_du_personnage(
    aicha: User, worker: Tools, storage: FakeStorage
) -> None:
    project = await at_casting(aicha, worker, storage, "UGC Studio")
    base = f"/projects/{project['id']}"
    await aicha.ok("PUT", f"{base}/cast", {"roles": {"host": TALENTS["Aïcha"]}})
    await aicha.ok("POST", f"{base}/steps/cast/validate")
    await aicha.ok("POST", f"{base}/refs/character/approve")
    await aicha.ok("POST", f"{base}/steps/cast/reopen")
    await aicha.ok("PUT", f"{base}/cast", {"roles": {"host": TALENTS["Fatou"]}})
    await aicha.ok("POST", f"{base}/steps/cast/validate")
    refs = await aicha.ok("GET", f"{base}/refs")
    character = next(b for b in refs["blocks"] if b["block"] == "character")
    assert not character["approved"]
    assert refs["characters"][0]["talent"]["name"].startswith("Fatou")


async def test_studio_sans_casting_pas_de_bloc_personnage(
    aicha: User, worker: Tools, storage: FakeStorage
) -> None:
    project = await project_ready(aicha, storage, "Product Demo")
    await generate(aicha, worker, project)
    await aicha.ok("POST", f"/projects/{project['id']}/steps/script/validate")
    refs = await aicha.ok("GET", f"/projects/{project['id']}/refs")
    character = next(b for b in refs["blocks"] if b["block"] == "character")
    assert not character["required"] and refs["characters"] == []
