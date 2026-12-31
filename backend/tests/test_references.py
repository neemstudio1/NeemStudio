# ruff: noqa: F401, F811
"""Étape Références : fiches du personnage, du produit, de taille et des décors.

Les fixtures viennent de test_casting.py. Sans fournisseur réel : FakeLLM et FakeImageProvider.
"""

import io
import uuid
from decimal import Decimal
from typing import Any

import pytest
from PIL import Image
from pydantic import ValidationError
from sqlalchemy import select

from app.modules.ai_gateway.errors import ProviderFailed
from app.modules.ai_gateway.fake import FakeImageProvider, FakeLLM
from app.modules.ai_gateway.interfaces import LLMMessage, LLMResult
from app.modules.casting import handlers, sheets
from app.modules.casting.models import MediaReference
from app.modules.catalog.rules import ModelKind
from app.modules.jobs.models import Job
from app.modules.jobs.rules import JobStatus
from app.modules.jobs.runner import Tools
from app.modules.media.models import Media
from app.modules.products.models import Product
from app.modules.projects.models import ProjectStepRow
from tests.test_casting import (
    TALENTS,
    Json,
    aicha,
    at_casting,
    available,
    client,
    draw_portrait,
    keep,
    kofi,
    run,
    storage,
    validate_cast,
    worker,
)
from tests.test_media import FakeStorage
from tests.test_products import CATALOG, User, upload_image

MODELS = {(m.kind, m.name): m for m in CATALOG.models}
CHEAP, FINE = "Muse Image 2", "Nano Banana 3"


class Asked:
    """Demandes envoyées au modèle d'images : prompt, nombre de références, format."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[str, int, str]] = []
        original = FakeImageProvider.generate

        async def spy(provider: Any, prompt: str, refs: Any = (), **options: Any) -> Any:
            self.calls.append((prompt, len(refs), options["ratio"]))
            return await original(provider, prompt, refs, **options)

        monkeypatch.setattr(FakeImageProvider, "generate", spy)


class Step:
    """L'étape Références d'un projet, pilotée par l'API."""

    def __init__(self, user: User, worker: Tools, sessions: Any, project: Json) -> None:
        self.user, self.worker, self.sessions = user, worker, sessions
        self.project_id = project["id"]
        self.base = f"/projects/{project['id']}"

    async def read(self) -> Json:
        step: Json = await self.user.ok("GET", f"{self.base}/refs")
        return step

    async def generate(self, target: str, **body: Any) -> Job:
        job = await self.user.ok("POST", f"{self.base}/refs/{target}/generate", body)
        done = await run(job, self.worker, self.sessions)
        assert done.status == JobStatus.SUCCEEDED, done.error_message
        return done

    async def places(self) -> None:
        job = await self.user.ok("POST", f"{self.base}/refs/places")
        assert job["credits_estimated"] == 0
        done = await run(job, self.worker, self.sessions)
        assert done.status == JobStatus.SUCCEEDED, done.error_message

    async def approve(self, kind: str) -> Json:
        step: Json = await self.user.ok("POST", f"{self.base}/refs/{kind}/approve")
        return step

    async def refused(self, method: str, path: str, body: Json | None = None) -> str:
        response = await self.user.call(method, f"{self.base}/{path}", body)
        assert response.status_code >= 400, response.text
        code: str = response.json()["error"]["code"]
        return code


class Eyes:
    """L'IA qui regarde la photo : note ce qu'elle reçoit et répond la taille voulue."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.size = (15.04, 5.0)
        self.calls: list[LLMMessage] = []
        original = FakeLLM.complete

        async def look(llm: Any, messages: Any, schema: Any = None, **options: Any) -> Any:
            result = await original(llm, messages, schema, **options)
            if schema is not sheets.SizeLook:
                return result
            self.calls.append(messages[-1])
            height, width = self.size
            seen = result.output.model_copy(update={"hauteur_cm": height, "largeur_cm": width})
            return LLMResult(seen, "fake", Decimal(0))

        monkeypatch.setattr(FakeLLM, "complete", look)


def approved(step: Json) -> dict[str, bool]:
    return {b["block"]: b["approved"] for b in step["blocks"] if b["required"]}


async def at_refs(
    user: User, worker: Tools, storage: FakeStorage, sessions: Any, talent: str | None = None
) -> Step:
    """Projet UGC (un personnage), Casting validé. Célestin a déjà sa fiche."""
    project = await at_casting(user, worker, storage, "UGC Studio")
    base = f"/projects/{project['id']}"
    await user.ok("PUT", f"{base}/cast", {"roles": {"host": talent or TALENTS["Célestin"]}})
    await validate_cast(user, base)
    return Step(user, worker, sessions, project)


# ── Textes ──────────────────────────────────────────────────────────────────


def test_phrase_de_taille_et_gabarits() -> None:
    answer = {
        "indices": "flacon de 30 ml",
        "hauteur_cm": 15,
        "largeur_cm": 6.5,
        "reperes": "de la paume au majeur.",
        "position": "d'une main",
        "geste_exact": "l'applique",
    }
    words = sheets.SizeLook.model_validate(answer)
    sentence = sheets.size_sentence(Decimal("15.0"), Decimal("6.5"), words)
    assert sentence == (
        "Le produit mesure environ 15 cm de haut et 6,5 cm de large, de la paume au majeur."
    )
    # Aucun chiffre dans les repères, et une taille plausible.
    for wrong in ({"reperes": "environ 20 cm"}, {"hauteur_cm": 0}, {"largeur_cm": 5000}):
        with pytest.raises(ValidationError):
            sheets.SizeLook.model_validate(answer | wrong)

    page = "Sérum Éclat\nFlacon de 30 ml\nLivraison en 3 jours\nHauteur : 11,5 cm\nFlacon de 30 ml"
    assert sheets.size_hints(page) == ["Flacon de 30 ml", "Hauteur : 11,5 cm"]
    assert sheets.size_hints(None) == []

    look = sheets.ProductLook(
        product_description="a serum", key_detail="the label", material_or_closure="the cap"
    )
    measured = sheets.product_prompt(look, Decimal(15), Decimal("6.5"))
    assert "Real size: 15 cm high, 6.5 cm wide. TILES" in measured
    assert "Real size" not in sheets.product_prompt(look, None, None)


# ── Parcours complet ────────────────────────────────────────────────────────


async def test_les_quatre_fiches(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked, eyes = Asked(monkeypatch), Eyes(monkeypatch)
    step = await at_refs(aicha, worker, storage, sessions)
    refs = await step.read()
    assert [b["label"] for b in refs["blocks"] if b["required"]] == [
        "Produit",
        "Décor",
        "Personnage",
        "Taille",
    ]
    # Célestin a sa fiche : rien à payer, seulement à approuver.
    assert refs["characters"][0]["sheet"]["url"] and not refs["characters"][0]["is_custom"]
    assert refs["product"]["sheet"] is None and len(refs["product"]["photos"]) == 1
    assert refs["scale"]["blocker"] == "Approuvez d’abord « Personnage » et « Produit »."
    assert await step.refused("POST", "refs/product/approve") == "refs_incomplete"
    await step.approve("character")

    # Produit : au prix du modèle choisi, retenu pour la suite.
    before = await available(aicha)
    model = MODELS[ModelKind.IMAGE_EDIT, FINE]
    done = await step.generate("product", model_id=str(model.id))
    assert done.credits_charged == done.credits_estimated >= 1
    assert await available(aicha) == before - done.credits_charged
    refs = await step.read()
    assert refs["product"]["sheet"]["url"] and not refs["product"]["sheet"]["approved"]
    await step.approve("product")
    async with sessions() as db:
        row = await db.scalar(
            select(ProjectStepRow).where(
                ProjectStepRow.project_id == uuid.UUID(step.project_id),
                ProjectStepRow.step == "refs",
            )
        )
    assert row.data["models"] == {"image_edit": str(model.id)}

    # Taille : rien à saisir, l'IA regarde la photo du produit.
    assert (await step.read())["scale"]["blocker"] is None
    await step.generate("scale")
    [seen] = eyes.calls
    assert "hauteur_cm" not in seen.content
    with Image.open(io.BytesIO(seen.images[0])) as photo:
        assert photo.format == "WEBP" and len(seen.images) == 1
    refs = await step.approve("scale")
    sentence = refs["scale"]["sentence"]
    assert sentence.startswith("Le produit mesure environ 15 cm de haut et 5 cm de large, ")

    # Décor : trois lieux proposés, le client en choisit un pour toute la vidéo.
    first = {"place": 0}
    assert await step.refused("POST", "refs/sets/0/generate", first) == "place_missing"
    await step.places()
    [scene_ref] = (await step.read())["sets"]
    assert len(scene_ref["places"]) == 3 and scene_ref["label"] == "Décor de la vidéo"
    assert await step.refused("POST", "refs/sets/1/generate", first) == "set_not_found"
    assert await step.refused("POST", "refs/set/approve") == "refs_incomplete"
    await step.generate("sets/0", place=2)
    refs = await step.approve("set")
    assert refs["sets"][0]["chosen"] == 2
    assert refs["sets"][0]["label"] == scene_ref["places"][2]["title"]
    assert approved(refs) == dict.fromkeys(("character", "product", "scale", "set"), True)

    product, scale, scene = asked.calls
    assert [(refs_sent, ratio) for _, refs_sent, ratio in asked.calls] == [
        (1, "16:9"),
        (2, "16:9"),
        (0, "16:9"),
    ]
    assert product[0].startswith("Professional product reference sheet")
    assert sentence in scale[0]
    assert "UN SEUL lieu" in scene[0] and "six angles" in scene[0] and "Ambiance UGC" in scene[0]
    assert not {"{", "}"} & set("".join(call[0] for call in asked.calls))

    # Régénérer la taille reprend la même phrase, mot pour mot.
    await step.generate("scale")
    assert sentence in asked.calls[-1][0] and len(eyes.calls) == 1
    assert await step.refused("POST", "steps/refs/validate") == "step_incomplete"
    await step.approve("scale")
    validated = await aicha.ok("POST", f"{step.base}/steps/refs/validate")
    assert validated["current_step"] == "board"
    assert await step.refused("POST", "refs/product/generate", {}) == "step_done"


async def test_la_fiche_produit_sert_aux_autres_videos(
    aicha: User,
    kofi: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
) -> None:
    one = await at_refs(aicha, worker, storage, sessions)
    await one.generate("product")
    kept = (await one.approve("product"))["product"]["sheet"]["media_id"]

    other = await at_refs(aicha, worker, storage, sessions)
    product = (await one.read())["product"]["id"]
    await aicha.ok("PATCH", other.base, {"product_id": product})
    # Déjà faite : il ne reste qu'à l'approuver.
    before = await available(aicha)
    refs = await other.read()
    assert refs["product"]["sheet"] == {
        "media_id": kept,
        "url": refs["product"]["sheet"]["url"],
        "approved": False,
    }
    await other.approve("product")
    assert await available(aicha) == before

    # Refaite depuis la deuxième vidéo : la première garde celle qu'elle a approuvée.
    job = await aicha.ok("POST", f"{other.base}/refs/product/generate", {})
    assert await one.refused("POST", "refs/product/generate", {}) == "generation_running"
    seen = [j["job"]["id"] for j in (await one.read())["jobs"] if j["kind"] == "refs.product"]
    assert seen == [job["id"]]  # la première vidéo voit aussi la progression
    await run(job, worker, sessions)
    fresh = (await other.read())["product"]["sheet"]
    assert fresh["media_id"] != kept and not fresh["approved"]
    assert (await one.read())["product"]["sheet"]["media_id"] == kept
    assert approved(await one.read())["product"]
    async with sessions() as db:
        slots = list(
            await db.scalars(
                select(Media.product_slot).where(Media.product_id == uuid.UUID(product))
            )
        )
    assert sorted(slots) == ["photo_1", "sheet"]

    # La fiche n'est pas une photo : elle n'entre pas dans les photos du produit.
    assert len((await aicha.ok("GET", f"/products/{product}"))["photos"]) == 1
    response = await aicha.call(
        "PUT", f"/products/{product}/photos", {"media_ids": [fresh["media_id"]]}
    )
    assert response.json()["error"]["code"] == "photo_invalid"
    assert (await kofi.call("POST", f"{one.base}/refs/product/generate", {})).status_code == 404


async def test_changer_la_tenue_ne_touche_pas_la_fiche_du_talent(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    talent = await keep(aicha, await draw_portrait(aicha, worker, sessions), worker, sessions)
    step = await at_refs(aicha, worker, storage, sessions, talent["id"])
    original = (await step.approve("character"))["characters"][0]["sheet"]["media_id"]
    await step.generate("product")
    await step.approve("product")
    await step.generate("scale")
    await step.approve("scale")

    asked = Asked(monkeypatch)
    await step.generate("character/host", outfit="Robe wax bleue, sandales")
    refs = await step.read()
    character = refs["characters"][0]
    assert character["is_custom"] and character["sheet"]["media_id"] != original
    assert "OUTFIT identical in every view: Robe wax bleue, sandales." in asked.calls[0][0]
    # Personnage et taille sont à approuver de nouveau ; la fiche du talent n'a pas bougé.
    state = approved(refs)
    assert (state["character"], state["product"], state["scale"]) == (False, True, False)
    after = await aicha.ok("GET", f"/talents/{talent['id']}")
    assert after["sheet_url"].split("?")[0] == talent["sheet_url"].split("?")[0]

    refs = await aicha.ok("DELETE", f"{step.base}/refs/character/host/sheet")
    character = refs["characters"][0]
    assert character["sheet"]["media_id"] == original and not character["is_custom"]


async def test_talent_neem_sans_fiche(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
) -> None:
    step = await at_refs(aicha, worker, storage, sessions, TALENTS["Aïcha"])
    assert (await step.read())["characters"][0]["sheet"] is None
    assert await step.refused("POST", "refs/character/approve") == "refs_incomplete"
    await step.generate("character/host")
    assert approved(await step.approve("character"))["character"]

    # Changer le casting : la fiche faite pour l'ancien personnage ne sert plus.
    await aicha.ok("POST", f"{step.base}/steps/cast/reopen")
    await aicha.ok("PUT", f"{step.base}/cast", {"roles": {"host": TALENTS["Fatou"]}})
    await validate_cast(aicha, step.base)
    refs = await step.read()
    assert refs["characters"][0]["talent"]["name"].startswith("Fatou")
    assert refs["characters"][0]["sheet"] is None and not approved(refs)["character"]


async def test_la_taille_suit_la_photo_du_produit(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def ready(step: Step) -> None:
        await step.approve("character")
        if (await step.read())["product"]["sheet"] is None:
            await step.generate("product")
        await step.approve("product")
        await step.generate("scale")
        assert approved(await step.approve("scale"))["scale"]

    eyes = Eyes(monkeypatch)
    one = await at_refs(aicha, worker, storage, sessions)
    await ready(one)
    product = (await one.read())["product"]["id"]

    # Une autre vidéo du même produit garde la même taille, même si l'IA en voit une autre.
    eyes.size = (20.5, 5)
    two = await at_refs(aicha, worker, storage, sessions)
    await aicha.ok("PATCH", two.base, {"product_id": product})
    await ready(two)
    assert '"hauteur_cm": 15.0' in eyes.calls[-1].content
    assert "environ 15 cm de haut" in (await two.read())["scale"]["sentence"]

    # Nouvelle photo : la taille sera estimée de nouveau ; la fiche approuvée reste d'ici là.
    photo = await upload_image(aicha, storage)
    await aicha.ok("PUT", f"/products/{product}/photos", {"media_ids": [photo]})
    refs = await one.read()
    assert approved(refs)["scale"] and refs["scale"]["sentence"] is None
    await two.generate("scale")
    assert "environ 20,5 cm de haut" in (await two.approve("scale"))["scale"]["sentence"]
    refs = await one.read()
    assert refs["scale"]["outdated"] and not approved(refs)["scale"]
    assert await one.refused("POST", "refs/scale/approve") == "refs_incomplete"
    await one.generate("scale")
    assert approved(await one.approve("scale"))["scale"]

    # Retirer l'approbation du produit retire celle de la taille.
    refs = await aicha.ok("DELETE", f"{one.base}/refs/product/approve")
    assert not approved(refs)["product"] and not approved(refs)["scale"]
    assert refs["product"]["sheet"] is not None


async def test_echec_rien_n_est_debite_et_la_fiche_reste(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    step = await at_refs(aicha, worker, storage, sessions)
    await step.generate("product")
    kept = (await step.approve("product"))["product"]["sheet"]
    before = await available(aicha)

    async def broken(*_: Any, **__: Any) -> Any:
        raise ProviderFailed(detail="simulé", retryable=False)

    # L'image échoue, puis le petit texte qui la prépare.
    for target in ((FakeImageProvider, "generate"), (handlers.sheets, "product_prompt")):
        with monkeypatch.context() as patch:
            patch.setattr(*target, broken if target[1] == "generate" else _explode)
            job = await aicha.ok("POST", f"{step.base}/refs/product/generate", {})
            done = await run(job, worker, sessions)
        assert done.status == JobStatus.FAILED and done.credits_charged == 0
        assert await available(aicha) == before
        same = (await step.read())["product"]["sheet"]
        assert same["media_id"] == kept["media_id"] and same["approved"]


def _explode(*_: Any) -> str:
    raise ProviderFailed(detail="simulé", retryable=False)


async def test_le_decor_vient_du_produit_pas_du_format(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[str] = []
    original = FakeLLM.complete

    async def spy(llm: Any, messages: Any, schema: Any = None, **options: Any) -> Any:
        if schema is sheets.ProposedPlaces:
            asked.append(messages[-1].content)
        return await original(llm, messages, schema, **options)

    monkeypatch.setattr(FakeLLM, "complete", spy)
    step = await at_refs(aicha, worker, storage, sessions)
    pads = await aicha.ok("POST", "/products", {"name": "Protège-tibias"})
    await aicha.ok("PATCH", f"/products/{pads['id']}", {"category": "Équipement de football"})
    # La vidéo vise un pays : il passe avant la ville du personnage (Cotonou).
    changes = {"product_id": pads["id"], "settings": {"market": "Côte d’Ivoire"}}
    await aicha.ok("PATCH", step.base, changes)
    await step.places()
    [request] = asked
    assert "Équipement de football" in request and "Ivoire" in request
    # Les décors habituels du format UGC (salle de bain, séjour, logement) ne sont pas soufflés.
    for word in ("Salle de bain", "Séjour", "logement", "intérieur", "Cotonou"):
        assert word not in request

    # Un autre produit : les lieux et la fiche du précédent disparaissent.
    await step.generate("sets/0", place=1)
    assert approved(await step.approve("set"))["set"]
    other = await aicha.ok("POST", "/products", {"name": "Savon noir"})
    late = await aicha.ok("POST", f"{step.base}/refs/sets/0/generate", {"place": 0})
    await aicha.ok("PATCH", step.base, {"product_id": other["id"]})
    [scene] = (await step.read())["sets"]
    assert scene["places"] == [] and scene["sheet"] is None
    # Une image lancée pour l'ancien produit n'est pas reprise par le nouveau.
    await run(late, worker, sessions)
    assert (await step.read())["sets"][0]["sheet"] is None


async def test_les_notes_n_effacent_pas_les_lieux(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
) -> None:
    step = await at_refs(aicha, worker, storage, sessions)
    await step.places()
    path = f"{step.base}/steps/refs"
    await aicha.ok("PUT", path, {"data": {"notes": "ok", "places": []}})
    assert [len(s["places"]) for s in (await step.read())["sets"]] == [3]


async def test_validation_bloquee_pendant_une_generation(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
) -> None:
    step = await at_refs(aicha, worker, storage, sessions)
    await aicha.ok("POST", f"{step.base}/refs/product/generate", {})
    assert await step.refused("POST", "refs/product/generate", {}) == "generation_running"
    response = await aicha.call("POST", f"{step.base}/steps/refs/validate")
    missing = response.json()["error"]["details"]["missing"]
    assert missing[-1] == "Génération en cours terminée"
    assert missing[:-1] == [
        "Produit approuvé",
        "Décor approuvé",
        "Personnage approuvé",
        "Taille approuvée",
    ]


async def test_changer_de_produit_et_dupliquer(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
) -> None:
    step = await at_refs(aicha, worker, storage, sessions)
    await step.approve("character")
    await step.generate("product")
    await step.approve("product")
    copy = await aicha.ok("POST", f"{step.base}/duplicate")
    copied = Step(aicha, worker, sessions, copy)
    assert approved(await copied.read())["product"]

    async with sessions() as db:
        product = await db.scalar(select(Product))
    other = await aicha.ok("POST", "/products", {"name": "Savon noir"})
    assert other["id"] != str(product.id)
    await aicha.ok("PATCH", step.base, {"product_id": other["id"]})
    refs = await step.read()
    assert refs["product"]["name"] == "Savon noir" and refs["product"]["sheet"] is None
    assert await step.refused("POST", "refs/product/generate", {}) == "photo_missing"
    async with sessions() as db:
        kinds = list(
            await db.scalars(
                select(MediaReference.kind).where(
                    MediaReference.project_id == uuid.UUID(step.project_id)
                )
            )
        )
    assert kinds == ["character"]
