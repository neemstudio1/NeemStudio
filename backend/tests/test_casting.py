"""Étapes Casting et Références : attribution des rôles et des voix, création de talent,
références.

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
from app.modules.catalog.rules import ModelKind
from app.modules.catalog.seed import seed_catalog
from app.modules.creative.models import Script, ScriptBeat
from app.modules.jobs import tasks
from app.modules.jobs.models import Job
from app.modules.jobs.rules import JobStatus
from app.modules.jobs.runner import Tools, execute
from app.modules.media.models import Media
from app.modules.media.storage import get_storage
from app.modules.media.tasks import get_thumbnail_queue
from app.modules.talents import handlers as talent_handlers
from app.modules.talents.models import Talent
from app.modules.talents.seed import load_talents, seed_talents
from tests.conftest import TokenFactory
from tests.test_media import FakeStorage
from tests.test_products import CATALOG, User, settings_with, upload_image
from tests.test_scripts import generate, project_ready
from tests.test_voices import ALIMATA, INACTIVE, TONY, add_voices, no_download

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
    no_download(monkeypatch)
    async with sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
        await seed_talents(db, storage)
        add_voices(db)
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


async def validate_cast(user: User, base: str) -> Json:
    """Donne une voix à chaque rôle qui parle, puis valide le Casting."""
    cast = await user.ok("GET", f"{base}/cast")
    speaking = {r["key"]: TONY for r in cast["roles"] if r["speaks"]}
    await user.ok("PUT", f"{base}/cast/voices", {"roles": speaking})
    validated: Json = await user.ok("POST", f"{base}/steps/cast/validate")
    return validated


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


# ── Casting ─────────────────────────────────────────────────────────────────


async def test_podcast_casting_valide_seulement_avec_les_2_roles(
    aicha: User, worker: Tools, storage: FakeStorage
) -> None:
    project = await at_casting(aicha, worker, storage, "Podcast Studio")
    base = f"/projects/{project['id']}"
    cast = await aicha.ok("GET", f"{base}/cast")
    assert [r["key"] for r in cast["roles"]] == ["h1", "h2"]
    assert all(r["talent"] is None for r in cast["roles"])

    refused = await aicha.call("POST", f"{base}/steps/cast/validate")
    assert refused.status_code == 422 and refused.json()["error"]["details"]["missing"] == [
        "Talent pour « Hôte principal »",
        "Voix pour « Hôte principal »",
        "Talent pour « Co-hôte »",
        "Voix pour « Co-hôte »",
    ]

    voiced = {"roles": {"h1": TONY, "h2": ALIMATA}}
    cast = await aicha.ok("PUT", f"{base}/cast/voices", voiced)
    assert [r["voice"]["id"] for r in cast["roles"]] == [TONY, ALIMATA]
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
    theirs = await keep(kofi, await draw_portrait(kofi, worker, sessions), worker, sessions)
    project = await at_casting(aicha, worker, storage, "UGC Studio")
    response = await aicha.call(
        "PUT",
        f"/projects/{project['id']}/cast",
        {"roles": {"host": theirs["id"]}},
    )
    assert response.status_code == 404


# ── Création d'un personnage : portrait, puis fiche ─────────────────────────

MODELS = {(m.kind, m.name): str(m.id) for m in CATALOG.models}
ASKED = {
    "description": "femme 28 ans, Cotonou, coiffeuse, joyeuse",
    "gender": "female",
    "age": 28,
    "city": "Cotonou",
}


async def draw_portrait(user: User, worker: Tools, sessions: Any, **changes: Any) -> Json:
    """Crée un personnage et renvoie sa fiche : un portrait, pas encore gardé."""
    done = await run(await user.ok("POST", "/talents", {**ASKED, **changes}), worker, sessions)
    assert done.status == JobStatus.SUCCEEDED, done.error_message
    talent: Json = await user.ok("GET", f"/talents/{(done.output or {})['result_id']}")
    return talent


async def keep(user: User, talent: Json, worker: Tools, sessions: Any, **body: Any) -> Json:
    """« Garder » : la fiche complète."""
    job = await user.ok("POST", f"/talents/{talent['id']}/portrait/approve", body)
    assert job["result_id"] == talent["id"]  # l'écran retrouve la génération en cours
    done = await run(job, worker, sessions)
    assert done.status == JobStatus.SUCCEEDED, done.error_message
    ready: Json = await user.ok("GET", f"/talents/{talent['id']}")
    return ready


class Drawn:
    """Demandes envoyées au modèle d'images."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[str, int, str]] = []
        original = talent_handlers.draw

        async def spy(provider: Any, prompt: str, refs: Any = (), **options: Any) -> Any:
            self.calls.append((prompt, len(refs), options["ratio"]))
            return await original(provider, prompt, refs, **options)

        monkeypatch.setattr(talent_handlers, "draw", spy)


async def test_creer_un_personnage_portrait_puis_fiche(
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
    drawn = Drawn(monkeypatch)
    project = await at_casting(aicha, worker, storage, "UGC Studio")
    cast_url = f"/projects/{project['id']}/cast"
    before = await available(aicha)

    # 1. Le portrait seul, au prix du modèle choisi.
    portrait_model = MODELS[ModelKind.IMAGE, "Nano Banana 3"]
    job = await aicha.ok(
        "POST", "/talents", {**ASKED, "project_id": project["id"], "model_id": portrait_model}
    )
    price = job["credits_estimated"]
    assert (job["kind"], job["model_id"]) == ("talent.portrait", portrait_model)
    assert price >= 1 and await available(aicha) == before - price
    done = await run(job, worker, sessions)
    talent_id = (done.output or {})["result_id"]
    draft = await aicha.ok("GET", f"/talents/{talent_id}")
    assert (draft["age"], draft["city"]) == (28, "Cotonou") and draft["portrait_url"]
    assert not draft["is_ready"] and draft["sheet_url"] is None
    assert "Consignes du Studio « UGC Studio »" in sent[0][0].content
    assert "Cotonou" in sent[0][1].content and "<demande>" in sent[0][1].content
    assert "model_id" not in sent[0][1].content
    # Visible dans la bibliothèque, mais pas encore attribuable à un rôle.
    assert talent_id in {t["id"] for t in await aicha.ok("GET", "/talents")}
    refused = await aicha.call("PUT", cast_url, {"roles": {"host": talent_id}})
    assert refused.status_code == 404

    # 2. « Garder » : la fiche complète, avec le portrait en référence.
    sheet_model = MODELS[ModelKind.IMAGE_EDIT, "Muse Image 2"]
    ready = await keep(aicha, draft, worker, sessions, model_id=sheet_model)
    assert ready["is_ready"] and ready["sheet_url"] and not ready["is_public"]
    assert ready["portrait_url"].split("?")[0] == draft["portrait_url"].split("?")[0]
    cast = await aicha.ok("PUT", cast_url, {"roles": {"host": talent_id}})
    assert cast["roles"][0]["talent"]["id"] == talent_id

    (portrait, no_ref, tall), (sheet, one_ref, wide) = drawn.calls
    assert (no_ref, tall, one_ref, wide) == (0, "3:4", 1, "16:9")
    assert portrait.startswith("Passport-style identity photograph of a 28-year-old")
    assert "same face" in sheet and "Chemisier jaune uni" in sheet
    assert not {"{", "}"} & set(portrait + sheet) and "version:" not in portrait + sheet

    # Une fois la fiche faite, plus rien à garder, régénérer ou abandonner.
    for method, path in (("POST", "/portrait"), ("POST", "/portrait/approve"), ("DELETE", "")):
        late = await aicha.call(method, f"/talents/{talent_id}{path}", {})
        assert late.json()["error"]["code"] == "talent_ready"


async def test_regenerer_le_portrait(
    aicha: User, kofi: User, worker: Tools, sessions: Any, storage: FakeStorage
) -> None:
    draft = await draw_portrait(aicha, worker, sessions)
    url = f"/talents/{draft['id']}/portrait"
    async with sessions() as db:
        first = await db.scalar(select(Media).where(Media.talent_id == uuid.UUID(draft["id"])))

    job = await aicha.ok("POST", url, {})
    # Un second clic, ou un abandon, pendant la génération.
    assert (await aicha.call("POST", url, {})).json()["error"]["code"] == "generation_running"
    assert (await aicha.call("DELETE", f"/talents/{draft['id']}")).status_code == 409
    await run(job, worker, sessions)
    async with sessions() as db:
        rows = list(
            await db.scalars(select(Media).where(Media.talent_id == uuid.UUID(draft["id"])))
        )
    assert len(rows) == 1 and rows[0].storage_key != first.storage_key
    assert await storage.stat(first.storage_key) is None  # l'ancien fichier est effacé
    again = await aicha.ok("GET", f"/talents/{draft['id']}")
    assert again["name"] == draft["name"] and not again["is_ready"]

    # Avec une nouvelle description, la fiche est réécrite.
    await run(await aicha.ok("POST", url, {"description": "homme, Lomé"}), worker, sessions)

    # Un autre espace n'y touche pas ; abandonné, le personnage disparaît.
    assert (await kofi.call("POST", url, {})).status_code == 404
    assert (await aicha.call("DELETE", f"/talents/{draft['id']}")).status_code == 204
    assert (await aicha.call("GET", f"/talents/{draft['id']}")).status_code == 404


async def test_echec_rien_n_est_debite_et_le_portrait_reste(
    aicha: User, worker: Tools, sessions: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = await draw_portrait(aicha, worker, sessions)

    async def broken(*_: Any, **__: Any) -> Any:
        raise ProviderFailed(detail="simulé", retryable=False)

    monkeypatch.setattr(talent_handlers, "draw", broken)
    before = await available(aicha)
    async with sessions() as db:
        talents_before = await db.scalar(select(func.count()).select_from(Talent))
    base = f"/talents/{draft['id']}/portrait"
    for path, body in (("/talents", ASKED), (base, {}), (f"{base}/approve", {})):
        done = await run(await aicha.ok("POST", path, body), worker, sessions)
        assert done.status == JobStatus.FAILED and done.credits_charged == 0
        assert await available(aicha) == before
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Talent)) == talents_before
    same = await aicha.ok("GET", f"/talents/{draft['id']}")
    assert same["portrait_url"] and not same["is_ready"]


async def test_personnage_depuis_une_vraie_photo(
    aicha: User,
    kofi: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    drawn = Drawn(monkeypatch)
    photo = await upload_image(aicha, storage)
    body = {**ASKED, "name": "Awa", "photo_id": photo, "consent": True}
    before = await available(aicha)
    for changes, code in (
        ({"consent": False}, "consent_required"),
        ({"age": None}, "photo_identity"),
        ({"age": 17}, "photo_minor"),
    ):
        refused = await aicha.call("POST", "/talents", {**body, **changes})
        assert refused.status_code == 422 and refused.json()["error"]["code"] == code
    assert (await kofi.call("POST", "/talents", body)).status_code == 404  # sa photo à elle
    assert await available(aicha) == before

    job = await aicha.ok("POST", "/talents", body)
    assert job["kind"] == "talent.sheet"
    done = await run(job, worker, sessions)
    assert done.status == JobStatus.SUCCEEDED, done.error_message
    ready = await aicha.ok("GET", f"/talents/{(done.output or {})['result_id']}")
    assert ready["is_ready"] and ready["from_photo"] and ready["name"] == "Awa"
    assert ready["portrait_url"] and ready["sheet_url"]
    # Une seule image générée ; l'IA n'invente pas le physique de la personne.
    [(prompt, refs, ratio)] = drawn.calls
    assert (refs, ratio) == (1, "16:9")
    assert "the woman in the reference photo, about 28 years old" in prompt
    async with sessions() as db:
        talent = await db.get_one(Talent, uuid.UUID(ready["id"]))
    assert talent.consent_confirmed_at is not None


async def test_demande_vide_refusee(aicha: User) -> None:
    for body in ({"description": "  "}, {"consent": True, "model_id": str(uuid.uuid4())}):
        assert (await aicha.call("POST", "/talents", body)).status_code == 422


# ── Références ──────────────────────────────────────────────────────────────


async def test_references_valides_seulement_quand_les_3_blocs_sont_approuves(
    aicha: User, worker: Tools, storage: FakeStorage, sessions: Any
) -> None:
    project = await at_casting(aicha, worker, storage, "UGC Studio")
    base = f"/projects/{project['id']}"
    await aicha.ok("PUT", f"{base}/cast", {"roles": {"host": TALENTS["Aïcha"]}})
    await validate_cast(aicha, base)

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
    assert Decimal(job["credits_estimated"]) == 2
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
    await validate_cast(aicha, base)
    await aicha.ok("POST", f"{base}/refs/character/approve")
    await aicha.ok("POST", f"{base}/steps/cast/reopen")
    await aicha.ok("PUT", f"{base}/cast", {"roles": {"host": TALENTS["Fatou"]}})
    await validate_cast(aicha, base)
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
    base = f"/projects/{project['id']}"
    # Pas de personnage, mais une voix à choisir.
    [voiceover] = (await aicha.ok("GET", f"{base}/cast"))["roles"]
    assert (voiceover["key"], voiceover["label"]) == ("voiceover", "Voix off")
    assert not voiceover["has_character"] and voiceover["speaks"] and voiceover["voice"] is None
    refused = await aicha.call("POST", f"{base}/steps/cast/validate")
    assert refused.json()["error"]["details"]["missing"] == ["Voix pour « Voix off »"]
    await validate_cast(aicha, base)
    refs = await aicha.ok("GET", f"{base}/refs")
    character = next(b for b in refs["blocks"] if b["block"] == "character")
    assert not character["required"] and refs["characters"] == []


# ── Voix du casting ─────────────────────────────────────────────────────────


async def test_projet_commence_par_sa_voix(
    aicha: User, sessions: Any, worker: Tools, storage: FakeStorage
) -> None:
    studios = {s["name"]: s["id"] for s in await aicha.ok("GET", "/catalog/studios")}
    for studio, role in {
        "UGC Studio": "host",
        "Product Demo": "voiceover",
        "Voice / WhatsApp": "contact",
    }.items():
        project = await aicha.ok(
            "POST", "/projects", {"studio_id": studios[studio], "voice_id": ALIMATA}
        )
        cast = await aicha.ok("GET", f"/projects/{project['id']}/cast")
        assert cast["roles"][0]["key"] == role
        assert cast["roles"][0]["voice"]["id"] == ALIMATA
    # L'extrait de la voix choisie est gardé chez nous.
    async with sessions() as db:
        kept = await db.scalar(select(Media).where(Media.voice_id == uuid.UUID(ALIMATA)))
    assert kept is not None and kept.storage_key in storage.objects

    # Changer, puis retirer la voix, avant même d'ouvrir l'étape ; la copie d'un projet la garde.
    base = f"/projects/{project['id']}"
    changed = await aicha.ok("PUT", f"{base}/cast/voices", {"roles": {"contact": TONY}})
    assert changed["roles"][0]["voice"]["id"] == TONY
    copy = await aicha.ok("POST", f"{base}/duplicate")
    removed = await aicha.ok("PUT", f"{base}/cast/voices", {"roles": {"contact": None}})
    assert removed["roles"][0]["voice"] is None
    copied = await aicha.ok("GET", f"/projects/{copy['id']}/cast")
    assert copied["roles"][0]["voice"]["id"] == TONY


async def test_voix_refusees(aicha: User, kofi: User) -> None:
    studios = {s["name"]: s["id"] for s in await aicha.ok("GET", "/catalog/studios")}
    unknown = {"studio_id": studios["UGC Studio"], "voice_id": str(uuid.uuid4())}
    assert (await aicha.call("POST", "/projects", unknown)).status_code == 404
    assert (await aicha.ok("GET", "/projects"))["total"] == 0  # rien n'est créé à moitié
    project = await aicha.ok("POST", "/projects", {"studio_id": studios["UGC Studio"]})
    path = f"/projects/{project['id']}/cast/voices"
    assert (await aicha.call("PUT", path, {"roles": {"h1": TONY}})).status_code == 422
    assert (await aicha.call("PUT", path, {"roles": {"host": INACTIVE}})).status_code == 404
    assert (await kofi.call("PUT", path, {"roles": {"host": TONY}})).status_code == 404


async def set_speakers(sessions: Any, project_id: str, first: str | None, rest: str | None) -> None:
    """Script choisi : qui dit la première réplique, qui dit les suivantes (None : voix off)."""
    chosen = select(Script.id).where(Script.project_id == uuid.UUID(project_id), Script.is_selected)
    beats = update(ScriptBeat).where(ScriptBeat.script_id.in_(chosen))
    async with sessions() as db, db.begin():
        await db.execute(beats.where(ScriptBeat.position == 0).values(speaker_role=first))
        await db.execute(beats.where(ScriptBeat.position > 0).values(speaker_role=rest))


@pytest.mark.parametrize("rest", ["host", None])
async def test_voix_off_d_un_personnage_seul(
    aicha: User, worker: Tools, storage: FakeStorage, sessions: Any, rest: str | None
) -> None:
    """Un seul personnage : c'est lui qu'on entend en voix off, pas de deuxième voix à choisir."""
    project = await at_casting(aicha, worker, storage, "UGC Studio")
    base = f"/projects/{project['id']}"
    await set_speakers(sessions, project["id"], None, rest)
    [host] = (await aicha.ok("GET", f"{base}/cast"))["roles"]
    assert (host["key"], host["has_character"], host["speaks"]) == ("host", True, True)
    await aicha.ok("PUT", f"{base}/cast", {"roles": {"host": TALENTS["Aïcha"]}})
    refused = await aicha.call("POST", f"{base}/steps/cast/validate")
    assert refused.json()["error"]["details"]["missing"] == ["Voix pour « Créatrice UGC »"]
    await aicha.ok("PUT", f"{base}/cast/voices", {"roles": {"host": TONY}})
    assert (await aicha.ok("POST", f"{base}/steps/cast/validate"))["current_step"] == "refs"


async def test_voix_off_avec_plusieurs_personnages(
    aicha: User, worker: Tools, storage: FakeStorage, sessions: Any
) -> None:
    project = await at_casting(aicha, worker, storage, "Podcast Studio")
    base = f"/projects/{project['id']}"
    await set_speakers(sessions, project["id"], None, "h1")
    roles = (await aicha.ok("GET", f"{base}/cast"))["roles"]
    # Le co-hôte ne parle pas dans ce script : sa voix est facultative.
    assert [(r["key"], r["has_character"], r["speaks"]) for r in roles] == [
        ("h1", True, True),
        ("h2", True, False),
        ("voiceover", False, True),
    ]
    talents = {"h1": TALENTS["Aïcha"], "h2": TALENTS["Kofi"]}
    await aicha.ok("PUT", f"{base}/cast", {"roles": talents})
    await aicha.ok("PUT", f"{base}/cast/voices", {"roles": {"h1": TONY}})
    refused = await aicha.call("POST", f"{base}/steps/cast/validate")
    assert refused.json()["error"]["details"]["missing"] == ["Voix pour « Voix off »"]
    # La même voix peut servir à plusieurs rôles.
    await aicha.ok("PUT", f"{base}/cast/voices", {"roles": {"voiceover": TONY}})
    assert (await aicha.ok("POST", f"{base}/steps/cast/validate"))["current_step"] == "refs"
