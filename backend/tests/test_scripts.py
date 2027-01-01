"""Étape Script : génération (un gabarit par type de script), règles, modification, choix.

Sans IA réelle : FakeLLM (mode factice) ou StubLLM pour imposer une réponse. Le test
@pytest.mark.live appelle la vraie IA (lancé à la main : uv run pytest -m live).
"""

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.main import create_app
from app.modules.ai_gateway.fake import FakeLLM
from app.modules.ai_gateway.interfaces import LLMMessage, LLMProvider, LLMResult
from app.modules.ai_gateway.service import get_llm
from app.modules.catalog import service as catalog_service
from app.modules.catalog.rules import ModelKind, ScriptKind
from app.modules.catalog.seed import seed_catalog
from app.modules.creative import context, generation, handlers, rules
from app.modules.creative.context import Brief
from app.modules.creative.examples import example
from app.modules.creative.generation import Draft, check, draft_model
from app.modules.creative.models import ScriptBeat
from app.modules.creative.rules import ScriptPart
from app.modules.jobs import tasks
from app.modules.jobs.runner import Tools, execute
from app.modules.media.storage import get_storage
from app.modules.media.tasks import get_thumbnail_queue
from tests.conftest import TokenFactory
from tests.test_media import FakeStorage
from tests.test_products import CATALOG, User, settings_with, upload_image

Json = dict[str, Any]
STUDIOS = {s.name: str(s.id) for s in CATALOG.studios}
SERUM = "Sérum Éclat Karité"
EXCLUDED = "Efface les taches en 7 jours"
TO_CONFIRM = "Convient aux peaux sensibles"
OFFER = "paiement à la livraison"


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


async def project_ready(user: User, storage: FakeStorage, studio: str = "UGC Studio") -> Json:
    """Projet dont l'étape Produit est validée : Sérum Éclat Karité, prix non confirmé, une
    allégation exclue, une information à confirmer, une vérifiée."""
    product = await user.ok("POST", "/products", {"name": SERUM, "brand_name": "Karité Maison"})
    sheet = await user.ok(
        "PATCH",
        f"/products/{product['id']}",
        {
            "price_amount": 25000,
            "price_currency": "XOF",
            "lists": {
                "benefits": [{"text": "Texture légère, absorbée vite"}],
                "claims": [{"text": EXCLUDED}, {"text": TO_CONFIRM}],
                "reviews": [{"text": "Les clientes parlent d'une peau plus douce"}],
            },
        },
    )
    base = f"/products/{product['id']}/claims"
    await user.ok("POST", f"{base}/{sheet['benefits'][0]['id']}/confirm")
    await user.ok("POST", f"{base}/{sheet['reviews'][0]['id']}/confirm")
    await user.ok("POST", f"{base}/{sheet['claims'][0]['id']}/exclude")
    media = await upload_image(user, storage)
    await user.ok("PUT", f"/products/{product['id']}/photos", {"media_ids": [media]})
    project = await user.ok("POST", "/projects", {"studio_id": STUDIOS[studio]})
    await user.ok(
        "PATCH",
        f"/projects/{project['id']}",
        {
            "product_id": product["id"],
            "target_duration_s": 30,
            "market": "Côte d'Ivoire",
            "language": "Français",
            "offer": OFFER,
        },
    )
    await user.ok("POST", f"/projects/{project['id']}/steps/product/validate")
    return {**project, "product_id": product["id"]}


async def generate(user: User, worker: Tools, project: Json, replace: bool = False) -> Json:
    job = await user.ok("POST", f"/projects/{project['id']}/script/generate", {"replace": replace})
    await execute(uuid.UUID(job["id"]), worker)
    step: Json = await user.ok("GET", f"/projects/{project['id']}/script")
    return step


def all_texts(step: Json) -> list[str]:
    return [*step["hooks"], *(b["text"] for v in step["versions"] for b in v["beats"])]


# ── Règles de durée ─────────────────────────────────────────────────────────


def test_duree_estimee_a_2_6_mots_par_seconde() -> None:
    texts = ["Un deux trois quatre cinq six sept huit neuf dix onze douze treize", "fin"]
    assert rules.words("C’est l’heure d’y aller") == 4
    assert rules.starts(texts) == [0.0, 5.0]
    assert rules.duration_s(texts) == pytest.approx(14 / 2.6)
    long = ["mot " * 94]  # 36,2 s pour 30 s : plus de 20 % au-delà
    assert rules.is_too_long(long, 30) and not rules.is_too_long(["mot " * 93], 30)
    assert rules.hook_too_long("Un deux trois quatre cinq six sept huit")
    assert not rules.hook_too_long("Arrêtez d’acheter quatre produits.")


# ── Gabarits : un par type de script, un schéma commun ─────────────────────

KINDS = {
    ScriptKind.MONOLOGUE: ("host",),
    ScriptKind.DIALOGUE: ("h1", "h2"),
    ScriptKind.INTERVIEW: ("pres", "p1", "p2"),
    ScriptKind.SCENES: ("r1", "r2", "r3"),
    ScriptKind.VOICE: ("contact", "moi"),
    ScriptKind.VOICEOVER: (),
}


def brief(kind: ScriptKind, **changes: Any) -> Brief:
    roles = KINDS[kind]
    values: Json = {
        "kind": kind,
        "studio": "Studio",
        "studio_prompt": f"Consignes du Studio pour un {kind.value}.",
        "roles": [{"key": r, "label": r.upper(), "description": ""} for r in roles],
        "allowed": roles,
        "target_s": 30,
        "settings": {"offer": OFFER, "market": "Sénégal"},
        "product": {"nom": SERUM},
        "price": Decimal(25000),
        "price_confirmed": False,
        "excluded": [EXCLUDED],
    }
    return Brief(**{**values, **changes})


@pytest.mark.parametrize("kind", list(ScriptKind))
async def test_chaque_type_de_script_respecte_le_schema(kind: ScriptKind) -> None:
    written = await generation.write(FakeLLM(delay_s=0), brief(kind))
    draft = written.draft
    assert written.prompt_version.startswith("r5-") and written.prompt_version != "r5-aucun"
    system = generation.instructions(brief(kind))[0]
    assert "<brief>" in system and f"Consignes du Studio pour un {kind.value}." in system
    assert len(draft.versions) == 3 and len(draft.hooks) == 4
    for version in draft.versions:
        parts = [b.key for b in version.beats]
        assert rules.structure_problem(kind, parts) is None
        assert len(parts) == 3 or kind not in rules.SOLO
        assert not rules.hook_too_long(version.beats[0].text)
    schema = draft_model(brief(kind))
    schema.model_validate(draft.model_dump())  # rôles du Studio ou voix off seulement
    assert not check(brief(kind), draft)
    roles = {b.speaker_role for v in draft.versions for b in v.beats}
    assert roles <= {*KINDS[kind], None}
    if kind is ScriptKind.VOICEOVER:
        assert roles == {None}
    if kind is ScriptKind.MONOLOGUE:  # la personne face caméra dit tout, CTA compris
        silent = draft.model_dump()
        silent["versions"][0]["beats"][-1]["speaker_role"] = None
        with pytest.raises(ValidationError):
            schema.model_validate(silent)
    assert all(not rules.hook_too_long(h) for h in draft.hooks)
    assert any(OFFER in b.text.lower() for b in draft.versions[0].beats)


def test_chaque_studio_a_ses_consignes() -> None:
    ugc = generation.instructions(brief(ScriptKind.MONOLOGUE, studio_prompt="Ton UGC."))
    vsl = generation.instructions(brief(ScriptKind.MONOLOGUE, studio_prompt="Ton VSL."))
    assert "Ton UGC." in ugc[0] and "Ton VSL." in vsl[0]
    assert ugc[1] != vsl[1]  # même type de script, consignes et version différentes
    bare = generation.instructions(brief(ScriptKind.MONOLOGUE, studio_prompt=None))
    assert bare[1] == "r5-aucun" and "Consignes du Studio" not in bare[0]


def test_le_schema_refuse_un_role_inconnu() -> None:
    schema = draft_model(brief(ScriptKind.DIALOGUE))
    sample = example(brief(ScriptKind.DIALOGUE))
    sample["versions"][0]["beats"][0]["speaker_role"] = "h3"
    with pytest.raises(ValueError):
        schema.model_validate(sample)


def test_l_exemple_n_est_jamais_envoye_a_l_ia() -> None:
    from app.modules.ai_gateway.http_llm import strict_schema

    spec = draft_model(brief(ScriptKind.MONOLOGUE)).model_json_schema()
    assert "examples" in spec and "examples" not in str(strict_schema(spec))


# ── Ce qui ne sort jamais ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "Elle efface les taches en 7 jours, promis.",
        "Seulement 25 000 FCFA aujourd'hui !",
        "À 25.000 seulement.",
        "Prix : 25000",
        "Moins de 20 000 F CFA",
    ],
)
def test_allegation_exclue_ou_prix_non_confirme_detectes(text: str) -> None:
    assert context.problems(brief(ScriptKind.MONOLOGUE), [text])


@pytest.mark.parametrize(
    "text", ["Trois gouttes le matin.", "Livraison en 24 h, paiement à la livraison."]
)
def test_texte_sans_probleme(text: str) -> None:
    assert not context.problems(brief(ScriptKind.MONOLOGUE), [text])


def test_prix_confirme_permis() -> None:
    confirmed = brief(ScriptKind.MONOLOGUE, price_confirmed=True)
    assert not context.problems(confirmed, ["Seulement 25 000 FCFA."])


class StubLLM(LLMProvider):
    """Renvoie les brouillons donnés, dans l'ordre (le dernier se répète)."""

    name = "stub"

    def __init__(self, *drafts: Json) -> None:
        self.drafts = list(drafts)
        self.calls: list[list[LLMMessage]] = []

    async def complete(self, messages: Any, schema: Any = None, **_: Any) -> Any:
        self.calls.append(list(messages))
        value = self.drafts[min(len(self.calls), len(self.drafts)) - 1]
        return LLMResult(schema.model_validate(value), "stub-model", Decimal("0.003"))


def with_text(draft: Json, text: str) -> Json:
    versions = [{**v, "beats": [dict(b) for b in v["beats"]]} for v in draft["versions"]]
    versions[1]["beats"][1]["text"] = text
    return {**draft, "versions": versions}


async def test_regles_enfreintes_l_ia_recommence_une_fois() -> None:
    clean = example(brief(ScriptKind.MONOLOGUE))
    stub = StubLLM(with_text(clean, f"Il {EXCLUDED.lower()} !"), clean)
    written = await generation.write(stub, brief(ScriptKind.MONOLOGUE))
    assert len(stub.calls) == 2 and written.cost_usd == Decimal("0.006")
    retry = stub.calls[1][-1].content
    assert "allégation exclue" in retry and EXCLUDED in retry


def test_script_en_trois_parties() -> None:
    hook, body, cta = ScriptPart
    solo, duo = ScriptKind.MONOLOGUE, ScriptKind.DIALOGUE
    assert rules.structure_problem(solo, [hook, body, cta]) is None
    assert rules.structure_problem(duo, [hook, body, body, cta]) is None
    assert rules.structure_problem(solo, [hook, body, body, cta])  # une voix : 3 répliques
    for wrong in ([hook, cta], [body, hook, cta], [hook, hook, cta], [hook, body, body]):
        assert rules.structure_problem(duo, wrong)
    # Un script d'avant les 3 parties se range par la place de ses répliques.
    old = ["Accroche", "Problème", "Solution", "Preuve", "Fin"]
    assert [rules.part_of(k, i, 5) for i, k in enumerate(old)] == [hook, body, body, body, cta]


async def test_mauvais_decoupage_l_ia_recommence() -> None:
    clean = example(brief(ScriptKind.MONOLOGUE))
    cut = example(brief(ScriptKind.MONOLOGUE))
    cut["versions"][0]["beats"].insert(1, cut["versions"][0]["beats"][1])
    stub = StubLLM(cut, clean)
    await generation.write(stub, brief(ScriptKind.MONOLOGUE))
    assert "3 répliques exactement" in stub.calls[1][-1].content


# ── Parcours complet par l'API ──────────────────────────────────────────────


async def test_ugc_serum_quatre_hooks_et_versions_de_30_s(
    aicha: User, worker: Tools, storage: FakeStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[list[LLMMessage]] = []
    fake = FakeLLM(delay_s=0)
    original = fake.complete

    async def spy(messages: Any, *args: Any, **kwargs: Any) -> Any:
        sent.append(list(messages))
        return await original(messages, *args, **kwargs)

    monkeypatch.setattr(fake, "complete", spy)
    monkeypatch.setattr(handlers, "get_llm", lambda *_: fake)
    project = await project_ready(aicha, storage)
    empty = await aicha.ok("GET", f"/projects/{project['id']}/script")
    assert empty["versions"] == [] and empty["kind"] == "monologue"
    assert empty["roles"] == [{"key": "host", "label": "Créatrice UGC"}]

    step = await generate(aicha, worker, project)
    assert step["job"]["status"] == "succeeded" and step["job"]["credits_charged"] == 1
    assert len(step["hooks"]) == 4
    assert len(step["versions"]) == 3
    for version in step["versions"]:
        assert version["kind"] == "monologue" and version["source"] == "generated"
        assert version["prompt_version"].startswith("r5-")
        assert 20 <= version["duration_s"] <= 36 and not version["too_long"]
        assert all(b["speaker_role"] == "host" for b in version["beats"])
        assert [b["position"] for b in version["beats"]] == list(range(len(version["beats"])))
        assert [b["key"] for b in version["beats"]] == ["Hook", "Body", "CTA"]
        assert version["beats"][0]["start_s"] == 0
    assert [v["is_selected"] for v in step["versions"]] == [True, False, False]
    assert any("prix n’est pas confirmé" in note for note in step["notes"])
    assert any("allégation(s) exclue(s)" in note for note in step["notes"])

    # Recherche de texte : ni l'allégation exclue, ni le prix non confirmé.
    for text in all_texts(step):
        assert "taches en 7 jours" not in text.lower()
        assert "25 000" not in text and "25000" not in text and "FCFA" not in text
    # Le gabarit n'a reçu que le vérifié : ni l'exclu, ni le « à confirmer », ni le prix.
    data = sent[0][1].content
    assert "Texture légère" in data and "peau plus douce" in data
    assert EXCLUDED not in data and TO_CONFIRM not in data and "25000" not in data
    assert OFFER in data and "Côte d'Ivoire" in data and '"duree_cible_s": 30' in data
    # Les consignes du Studio UGC (catalogue) suivent les règles communes.
    system = sent[0][0].content
    assert "Consignes du Studio « UGC Studio »" in system and "vraie cliente" in system


async def test_podcast_dialogue_h1_ou_h2(aicha: User, worker: Tools, storage: FakeStorage) -> None:
    project = await project_ready(aicha, storage, "Podcast Studio")
    step = await generate(aicha, worker, project)
    assert step["kind"] == "dialogue"
    assert {r["key"] for r in step["roles"]} == {"h1", "h2"}
    beats = [b for v in step["versions"] for b in v["beats"]]
    assert beats and all(b["speaker_role"] in ("h1", "h2") for b in beats)


async def test_ia_toujours_en_faute_la_generation_echoue(
    aicha: User, worker: Tools, storage: FakeStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = await project_ready(aicha, storage)
    bad = with_text(
        example(brief(ScriptKind.MONOLOGUE, product={"nom": SERUM})),
        "Seulement 25 000 FCFA.",
    )
    stub = StubLLM(bad)
    monkeypatch.setattr(handlers, "get_llm", lambda *_: stub)
    step = await generate(aicha, worker, project)
    assert len(stub.calls) == 2
    assert step["job"]["status"] == "failed" and step["job"]["error_code"] == "script_rules"
    assert step["versions"] == []


async def test_modifier_une_replique_puis_recharger(
    aicha: User, worker: Tools, storage: FakeStorage
) -> None:
    project = await project_ready(aicha, storage)
    step = await generate(aicha, worker, project)
    base = f"/projects/{project['id']}/script"
    version = step["versions"][1]
    first, second, *rest = version["beats"]
    beats = [
        {**first, "text": "Nouvelle phrase écrite à la main."},
        {"key": "Body", "speaker_role": None, "text": "Voix off ajoutée.", "direction": "Plan"},
        second,
        *rest,
    ]
    saved = await aicha.ok("PUT", f"{base}/{version['id']}", {"name": "Ma version", "beats": beats})
    assert saved["name"] == "Ma version"
    assert saved["beats"][0]["id"] == first["id"]  # gardée : même identifiant
    assert saved["beats"][0]["text"] == "Nouvelle phrase écrite à la main."
    assert saved["beats"][1]["speaker_role"] is None and saved["beats"][2]["id"] == second["id"]

    reloaded = await aicha.ok("GET", base)
    again = next(v for v in reloaded["versions"] if v["id"] == version["id"])
    assert [b["text"] for b in again["beats"]] == [b["text"] for b in saved["beats"]]

    response = await aicha.call("PUT", f"{base}/{version['id']}", {"beats": [second, first]})
    assert response.json()["error"]["code"] == "parts_order"
    unknown_role = [{**first, "speaker_role": "h9"}]
    response = await aicha.call("PUT", f"{base}/{version['id']}", {"beats": unknown_role})
    assert response.status_code == 422
    foreign = [{**first, "id": str(uuid.uuid4())}]
    response = await aicha.call("PUT", f"{base}/{version['id']}", {"beats": foreign})
    assert response.json()["error"]["code"] == "unknown_beat"

    # Choisir cette version ; une réplique vide empêche de valider.
    chosen = await aicha.ok("POST", f"{base}/{version['id']}/select")
    assert [v["is_selected"] for v in chosen["versions"]].count(True) == 1
    emptied = [{**saved["beats"][0], "text": ""}, *saved["beats"][1:]]
    await aicha.ok("PUT", f"{base}/{version['id']}", {"beats": emptied})
    validate = f"/projects/{project['id']}/steps/script/validate"
    refused = await aicha.call("POST", validate)
    assert refused.status_code == 422
    assert refused.json()["error"]["details"]["missing"] == ["Aucune réplique vide"]
    await aicha.ok("PUT", f"{base}/{version['id']}", {"beats": saved["beats"]})
    done = await aicha.ok("POST", validate)
    assert next(s for s in done["steps"] if s["key"] == "script")["status"] == "done"
    locked = await aicha.call("PUT", f"{base}/{version['id']}", {"beats": saved["beats"]})
    assert locked.status_code == 409

    # Le projet dupliqué garde ses versions, indépendantes.
    copy = await aicha.ok("POST", f"/projects/{project['id']}/duplicate")
    copied = await aicha.ok("GET", f"/projects/{copy['id']}/script")
    assert [v["name"] for v in copied["versions"]] == [v["name"] for v in reloaded["versions"]]
    assert copied["versions"][1]["id"] != version["id"]


async def test_ancien_script_le_body_devient_un_seul_paragraphe(
    aicha: User, worker: Tools, storage: FakeStorage, sessions: Any
) -> None:
    project = await project_ready(aicha, storage)
    step = await generate(aicha, worker, project)
    base = f"/projects/{project['id']}/script"
    version = step["versions"][0]
    # Un script d'avant les 3 parties : une réplique par idée.
    script_id = uuid.UUID(version["id"])
    async with sessions() as db, db.begin():
        await db.execute(delete(ScriptBeat).where(ScriptBeat.script_id == script_id))
        old = [("Hook", "Stop."), ("Problème", "Un."), ("Solution", "Deux."), ("Preuve", "Trois.")]
        db.add_all(
            ScriptBeat(
                script_id=script_id,
                position=i,
                beat_key=key,
                speaker_role="host",
                text=text,
                direction=f"Plan {i}",
            )
            for i, (key, text) in enumerate([*old, ("CTA", "Commandez.")])
        )

    seen = (await aicha.ok("GET", base))["versions"][0]["beats"]
    assert [b["key"] for b in seen] == ["Hook", "Body", "CTA"]
    assert (seen[1]["text"], seen[1]["direction"]) == ("Un. Deux. Trois.", "Plan 1. Plan 2. Plan 3")
    # Une correction enregistre le paragraphe entier, sans perdre ni doubler de texte.
    seen[1]["text"] += " Quatre."
    await aicha.ok("PUT", f"{base}/{version['id']}", {"beats": seen})
    async with sessions() as db:
        rows = await db.scalars(
            select(ScriptBeat.text)
            .where(ScriptBeat.script_id == script_id)
            .order_by(ScriptBeat.position)
        )
        assert list(rows) == ["Stop.", "Un. Deux. Trois. Quatre.", "Commandez."]


async def test_regenerer_remplace_apres_confirmation(
    aicha: User, kofi: User, worker: Tools, storage: FakeStorage
) -> None:
    project = await project_ready(aicha, storage)
    first = await generate(aicha, worker, project)
    base = f"/projects/{project['id']}/script"
    refused = await aicha.call("POST", f"{base}/generate", {})
    assert refused.json()["error"]["code"] == "scripts_exist"
    second = await generate(aicha, worker, project, replace=True)
    assert {v["id"] for v in second["versions"]}.isdisjoint(v["id"] for v in first["versions"])

    # Un autre espace ne voit rien.
    assert (await kofi.call("GET", base)).status_code == 404
    assert (await kofi.call("POST", f"{base}/generate", {})).status_code == 404


async def test_choisir_le_modele_du_script(
    aicha: User, worker: Tools, storage: FakeStorage
) -> None:
    project = await project_ready(aicha, storage)
    models = {m.name: str(m.id) for m in CATALOG.models if m.kind is ModelKind.LLM}
    flux = next(str(m.id) for m in CATALOG.models if m.kind is ModelKind.IMAGE)
    path = f"/projects/{project['id']}/script/generate"
    refused = await aicha.call("POST", path, {"model_id": flux})
    assert refused.json()["error"]["code"] == "model_unavailable"  # ne fait pas de texte
    job = await aicha.ok("POST", path, {"model_id": models["Claude Sonnet 5"]})
    assert (job["model_id"], job["credits_estimated"]) == (models["Claude Sonnet 5"], 1)
    saved = await aicha.ok("GET", f"/projects/{project['id']}")
    assert saved["steps"][1]["data"]["models"] == {"llm": models["Claude Sonnet 5"]}


async def test_etape_script_fermee_tant_que_le_produit_n_est_pas_valide(aicha: User) -> None:
    project = await aicha.ok("POST", "/projects", {"studio_id": STUDIOS["UGC Studio"]})
    response = await aicha.call("POST", f"/projects/{project['id']}/script/generate", {})
    assert response.json()["error"]["code"] == "step_locked"
    empty = await aicha.call("POST", f"/projects/{project['id']}/steps/script/validate")
    assert empty.status_code == 409


# ── Vraie IA (à la main : uv run pytest -m live) ────────────────────────────


@pytest.mark.live
@pytest.mark.parametrize("kind", [ScriptKind.MONOLOGUE, ScriptKind.DIALOGUE])
async def test_vraie_ia(kind: ScriptKind) -> None:
    settings = get_settings()
    if settings.AI_PROVIDER_MODE != "real":
        pytest.skip("AI_PROVIDER_MODE=real requis")
    model = next(m for m in CATALOG.models if m.name == "Gemini 2.5 Flash")
    product = {
        "nom": SERUM,
        "benefices": ["Texture légère, absorbée vite"],
        "avis": ["Les clientes parlent d'une peau plus douce"],
    }
    written = await generation.write(
        get_llm(model.provider_ref, settings), brief(kind, product=product)
    )
    draft: Draft = written.draft
    assert len(draft.hooks) == 4 and len(draft.versions) == 3
    for version in draft.versions:
        assert not rules.is_too_long([b.text for b in version.beats], 30)
    assert not check(brief(kind, product=product), draft)
