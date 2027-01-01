"""Passerelle IA : aucun test n'appelle un vrai agrégateur.

Les agrégateurs d'ici sont inventés, chacun avec sa façon de faire ; respx joue leur rôle.
"""

import base64
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

import httpx
import pytest
import respx
import structlog
import yaml
from pydantic import BaseModel, Field, SecretStr, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.modules.accounts.models import Workspace, WorkspaceKind
from app.modules.ai_gateway import http_llm, http_media, interfaces, service
from app.modules.ai_gateway.aggregators import (
    AGGREGATORS_DIR,
    Aggregator,
    load_aggregators,
    read_aggregator,
)
from app.modules.ai_gateway.errors import (
    ProviderError,
    ProviderFailed,
    ProviderInvalidInput,
    ProviderRateLimited,
    ProviderTimeout,
)
from app.modules.ai_gateway.fake import FakeLLM, FakeVideoProvider
from app.modules.ai_gateway.http_llm import HttpLLM
from app.modules.ai_gateway.http_media import HttpImageProvider, HttpVideoProvider
from app.modules.ai_gateway.interfaces import (
    JobStatus,
    LLMMessage,
    MediaRef,
    ProviderJob,
    VideoProvider,
)
from app.modules.ai_gateway.service import (
    build_provider,
    get_image_provider,
    get_llm,
    get_provider,
    get_video_provider,
    save_outputs,
    wait,
)
from app.modules.catalog.models import AiModel
from app.modules.catalog.rules import ModelKind
from app.modules.catalog.seed import ModelEntry, load_catalog, seed_catalog
from app.modules.media.rules import MediaKind, MediaSource, MediaStatus
from app.modules.media.storage import StorageBackend

CATALOG = load_catalog()
MODELS = {model.name: model for model in CATALOG.models}
IMAGE = MediaRef("https://stockage.test/image.png?token=secret")
PROMPT = "Aïcha montre le flacon"
MESSAGES = [LLMMessage("system", "Tu écris des scripts."), LLMMessage("user", PROMPT)]


def describe(name: str, text: str) -> Aggregator:
    return Aggregator.model_validate({"name": name, **yaml.safe_load(text)})


# File d'attente, résultat à une autre adresse, coût dans un en-tête.
BAOBAB = describe(
    "baobab",
    """
auth: {Authorization: "Key {key}"}
errors:
  paths: [error_type, detail.*.type]
  refused: [content_policy]
  timeout: [startup_timeout]
jobs:
  url: "https://baobab.test/{route}"
  id: request_id
  status:
    url: "https://baobab.test/{app}/requests/{id}/status"
    path: status
    queued: [IN_QUEUE]
    running: [IN_PROGRESS]
    succeeded: [COMPLETED]
    result_url: "https://baobab.test/{app}/requests/{id}"
  outputs: {paths: [video.url, "images.*.url"]}
  cost: {header: x-units}
models:
  studio/film:
    vars: {app: studio/film, route: "studio/film/{resolution}"}
    body:
      prompt: "{prompt}"
      image_urls: "{images}"
      duration: "{duration}"
      voices: "{audios}"
    items: {audios: {name: "voix{n}", url: "{url}"}}
    voice: {name: "@voix1", min_s: 2, max_s: 10}
    max_images: 3
    values: {duration: {5: "5", 8: "8"}, resolution: {720p: standard, 1080p: pro}}
    unit_price: 0.02
    price: {per: second, amount: {720p: 0.08, 1080p: 0.12}}
  studio/photo:
    vars: {app: studio/photo, route: studio/photo}
    body: {prompt: "{prompt}", aspect_ratio: "{ratio}", num: "{n}", seed: "{seed}"}
    with_images:
      vars: {route: studio/photo/edit}
      body: {prompt: "{prompt}", aspect_ratio: "{ratio}", num: "{n}", image_urls: "{images}"}
    max_images: 2
    price: {per: image, amount: 0.04}
""",
)

# Adresse unique, HTTP 200 même en cas d'erreur, coût en crédits.
KARITE = describe(
    "karite",
    """
auth: {X-Api-Key: "{key}"}
success: {path: code, values: [200]}
errors: {paths: [data.reason], refused: [nsfw]}
jobs:
  url: https://karite.test/tasks
  images_as: data_uri
  id: data.id
  status:
    url: "https://karite.test/tasks/{id}"
    path: data.state
    queued: [0]
    running: [1]
    succeeded: [2]
    failed: [3]
  outputs: {paths: [data.files.*], needs_key: true}
  cost: {path: data.credits, unit_price: 0.005}
models:
  film-x:
    body:
      model: "{model}"
      input: {text: "{prompt}", first: "{images}", size: "{ratio}"}
    values: {ratio: {"9:16": portrait}}
""",
)

# Réponse immédiate, fichier dans la réponse, aucun coût annoncé.
MORINGA = describe(
    "moringa",
    """
jobs:
  url: "https://moringa.test/{model}"
  outputs: {paths: [images.*.data], encoding: base64, mime: image/png}
models:
  photo: {body: {prompt: "{prompt}", n: "{n}"}, price: {per: image, amount: 0.04}}
""",
)

# Textes : consigne système dans les messages, JSON garanti par l'agrégateur.
NERE = describe(
    "nere",
    """
auth: {Authorization: "Bearer {key}"}
llm:
  url: https://nere.test/chat
  body: {model: "{model}", messages: "{messages}", temperature: "{temperature}"}
  schema_body: {response_format: {type: json_schema, schema: "{schema}"}}
  text: choices.0.message.content
  stop: choices.0.finish_reason
  truncated: [length]
  refused: [content_filter]
  tokens_in: usage.in
  tokens_out: usage.out
models:
  plume: {price_in: 4, price_out: 20}
""",
)

# Textes : consigne à part, rôles et messages différents, schéma décrit dans la consigne.
FONIO = describe(
    "fonio",
    """
auth: {x-key: "{key}"}
llm:
  url: "https://fonio.test/{model}:generate"
  body: {system: "{system}", contents: "{messages}", max: "{max_tokens}"}
  message: {role: "{role}", parts: [{text: "{content}"}]}
  roles: {assistant: model}
  system: field
  text: parts.*.text
""",
)

PLUGGED = {item.name: item for item in (BAOBAB, KARITE, MORINGA, NERE, FONIO)}
KEYS = {name: SecretStr(f"cle-{name}") for name in PLUGGED}
SUBMIT = "https://baobab.test/studio/film/standard"
REQUEST = "https://baobab.test/studio/film/requests/req-1"
TASK = "https://karite.test/tasks/t1"
FILE = "https://fichiers.test/v.mp4"


@pytest.fixture(autouse=True)
def _plug(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "load_aggregators", lambda: PLUGGED)
    monkeypatch.setattr(http_llm, "BACKOFF_S", 0)


@pytest.fixture
def api() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def video() -> HttpVideoProvider:
    return HttpVideoProvider(BAOBAB, "studio/film", "cle-baobab")


def real_settings(**values: Any) -> Settings:
    return get_settings().model_copy(update={"AI_PROVIDER_MODE": "real", "AI_KEYS": KEYS, **values})


def job(**values: Any) -> ProviderJob:
    defaults: dict[str, Any] = {
        "provider": "baobab",
        "endpoint": "studio/film",
        "provider_job_id": "req-1",
        "status": JobStatus.QUEUED,
        "created_at": datetime.now(UTC),
    }
    return ProviderJob(**(defaults | values))


def sent(route: respx.Route) -> Any:
    return json.loads(route.calls.last.request.content)


async def submit(provider: VideoProvider) -> ProviderJob:
    return await provider.generate(PROMPT, [IMAGE], duration_s=5, ratio="9:16")


# ── Dépôt ────────────────────────────────────────────────────────────────────


async def test_depot_suit_la_description(api: respx.MockRouter, video: HttpVideoProvider) -> None:
    route = api.post(SUBMIT).respond(json={"request_id": "req-1"})
    result = await submit(video)
    assert (result.status, result.provider_job_id) == (JobStatus.QUEUED, "req-1")
    assert result.planned_cost == Decimal("0.40")  # 5 s en 720p, résolution par défaut
    assert route.calls.last.request.headers["authorization"] == "Key cle-baobab"
    assert sent(route) == {
        "prompt": PROMPT,
        "image_urls": [IMAGE.url],
        "duration": "5",
    }


async def test_adresse_selon_la_resolution(api: respx.MockRouter, video: HttpVideoProvider) -> None:
    api.post("https://baobab.test/studio/film/pro").respond(json={"request_id": "r"})
    result = await video.generate(PROMPT, [IMAGE], duration_s=8, ratio="9:16", resolution="1080p")
    assert result.planned_cost == Decimal("0.96")


async def test_image_avec_et_sans_references(api: respx.MockRouter) -> None:
    plain = api.post("https://baobab.test/studio/photo").respond(json={"request_id": "r"})
    edit = api.post("https://baobab.test/studio/photo/edit").respond(json={"request_id": "r"})
    provider = HttpImageProvider(BAOBAB, "studio/photo", "k")
    await provider.generate(PROMPT, ratio="4:5")
    assert sent(plain) == {"prompt": PROMPT, "aspect_ratio": "4:5", "num": 1}
    await provider.generate(PROMPT, [IMAGE], ratio="4:5", n=2)
    assert sent(edit)["image_urls"] == [IMAGE.url]
    with pytest.raises(ProviderInvalidInput):
        await provider.generate(PROMPT, [IMAGE] * 3, ratio="4:5")


async def test_images_envoyees_dans_la_demande(
    api: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pour un agrégateur qui ne lit pas une adresse."""

    async def download(url: str, headers: Any = None) -> tuple[bytes, str]:
        return b"pixels", "image/png"

    monkeypatch.setattr(http_media, "download_file", download)
    route = api.post("https://karite.test/tasks").respond(json={"code": 200, "data": {"id": 7}})
    result = await submit(HttpVideoProvider(KARITE, "film-x", "k"))
    assert result.provider_job_id == "7"
    assert sent(route) == {
        "model": "film-x",
        "input": {
            "text": PROMPT,
            "first": [f"data:image/png;base64,{base64.b64encode(b'pixels').decode()}"],
            "size": "portrait",
        },
    }


@pytest.mark.parametrize(
    ("status", "body", "expected", "retryable"),
    [
        (429, {"detail": "slow down"}, ProviderRateLimited, True),
        (500, {"error_type": "internal_error"}, ProviderFailed, True),
        (503, None, ProviderFailed, True),
        (504, {"error_type": "startup_timeout"}, ProviderTimeout, True),
        (422, {"detail": [{"type": "image_too_small"}]}, ProviderInvalidInput, False),
        (422, {"detail": [{"type": "content_policy"}]}, ProviderInvalidInput, False),
        (403, {"detail": "solde épuisé"}, ProviderFailed, False),
        (200, {"autre": 1}, ProviderFailed, False),
    ],
)
async def test_erreurs_traduites(
    api: respx.MockRouter,
    video: HttpVideoProvider,
    status: int,
    body: Any,
    expected: type[ProviderError],
    retryable: bool,
) -> None:
    route = api.post(SUBMIT).respond(status, json=body)
    with pytest.raises(ProviderError) as caught:
        await submit(video)
    assert type(caught.value) is expected
    assert caught.value.retryable is retryable
    assert route.call_count == 1  # la relance appartient à la file de tâches (J10)


@pytest.mark.parametrize(
    ("code", "expected"), [(429, ProviderRateLimited), (500, ProviderFailed), (7, ProviderFailed)]
)
async def test_erreur_cachee_dans_une_reponse_200(
    api: respx.MockRouter, code: int, expected: type[ProviderError]
) -> None:
    api.get(TASK).respond(json={"code": code})
    with pytest.raises(expected):
        await HttpVideoProvider(KARITE, "film-x", "k").refresh(job(provider_job_id="t1"))


@pytest.mark.parametrize(
    ("failure", "retryable"),
    [(httpx.ReadTimeout("x"), False), (httpx.ConnectError("x"), True)],
)
async def test_depot_sans_reponse_pas_paye_deux_fois(
    api: respx.MockRouter, video: HttpVideoProvider, failure: Exception, retryable: bool
) -> None:
    """Sans réponse, la demande a peut-être été acceptée. Sans connexion, non."""
    api.post(SUBMIT).mock(side_effect=failure)
    with pytest.raises(ProviderError) as caught:
        await submit(video)
    assert caught.value.retryable is retryable


@pytest.mark.parametrize(
    "options",
    [
        {"duration_s": 7},
        {"duration_s": 5, "resolution": "4k"},
        {"duration_s": 5, "refs": [IMAGE] * 4},
        {"duration_s": 5, "voice": MediaRef("https://stockage.test/v.mp3", 1.5)},
        {"duration_s": 5, "voice": MediaRef("https://stockage.test/v.mp3", 12)},
    ],
)
async def test_demande_impossible_refusee_avant_l_appel(
    api: respx.MockRouter, video: HttpVideoProvider, options: dict[str, Any]
) -> None:
    with pytest.raises(ProviderInvalidInput):
        await video.generate(PROMPT, **({"refs": [IMAGE], "ratio": "9:16"} | options))
    assert not api.calls


# ── Suivi ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "expected"),
    [("IN_QUEUE", JobStatus.QUEUED), ("IN_PROGRESS", JobStatus.RUNNING)],
)
async def test_suivi_en_cours(
    api: respx.MockRouter, video: HttpVideoProvider, status: str, expected: JobStatus
) -> None:
    api.get(f"{REQUEST}/status").respond(202, json={"status": status})
    assert (await video.refresh(job())).status is expected


@pytest.mark.parametrize(
    ("headers", "cost"),
    [({"x-units": "110.5"}, Decimal("2.21")), ({}, Decimal("0.40"))],
)
async def test_succes_avec_cout(
    api: respx.MockRouter, video: HttpVideoProvider, headers: dict[str, str], cost: Decimal
) -> None:
    """Coût annoncé, sinon tarif public."""
    api.get(f"{REQUEST}/status").respond(json={"status": "COMPLETED"})
    api.get(REQUEST).respond(json={"video": {"url": FILE}}, headers=headers)
    done = await video.refresh(job(planned_cost=Decimal("0.40")))
    assert (done.status, done.output_urls, done.real_cost) == (JobStatus.SUCCEEDED, (FILE,), cost)
    assert await video.refresh(done) is done


async def test_suivi_a_une_seule_adresse(api: respx.MockRouter) -> None:
    provider = HttpVideoProvider(KARITE, "film-x", "cle-karite")
    data = {"state": 2, "files": [FILE], "credits": 80}
    api.get(TASK).respond(json={"code": 200, "data": data})
    done = await provider.refresh(job(provider_job_id="t1"))
    assert (done.output_urls, done.real_cost) == ((FILE,), Decimal("0.400"))

    api.get(TASK).respond(json={"code": 200, "data": {"state": 3, "reason": "nsfw"}})
    refused = await provider.refresh(job(provider_job_id="t1"))
    assert refused.status is JobStatus.FAILED
    assert refused.error is not None
    assert refused.error.code == "provider_content_refused"


async def test_cle_envoyee_au_telechargement_si_exigee(
    api: respx.MockRouter, video: HttpVideoProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []

    async def download(url: str, headers: Any = None) -> tuple[bytes, str]:
        seen.append(headers)
        return b"x", "video/mp4"

    monkeypatch.setattr(http_media, "download_file", download)
    await video.download(FILE, MediaKind.VIDEO)
    await HttpVideoProvider(KARITE, "film-x", "k").download(FILE, MediaKind.VIDEO)
    assert seen == [None, {"X-Api-Key": "k"}]


async def test_reponse_immediate(api: respx.MockRouter) -> None:
    files = [{"data": base64.b64encode(content).decode()} for content in (b"un", b"deux")]
    api.post("https://moringa.test/photo").respond(json={"images": files})
    provider = HttpImageProvider(MORINGA, "photo", "")
    done = await provider.generate(PROMPT, ratio="1:1", n=2)
    assert (done.status, done.real_cost) == (JobStatus.SUCCEEDED, Decimal("0.08"))
    second = await provider.download(done.output_urls[1], MediaKind.IMAGE)
    assert (second.content, second.mime) == (b"deux", "image/png")


async def test_echec_du_modele(api: respx.MockRouter, video: HttpVideoProvider) -> None:
    api.get(f"{REQUEST}/status").respond(json={"status": "COMPLETED"})
    api.get(REQUEST).respond(422, json={"detail": [{"type": "content_policy"}]})
    done = await video.refresh(job())
    assert done.status is JobStatus.FAILED
    assert done.error is not None
    assert done.error.code == "provider_content_refused"


async def test_panne_du_suivi_n_est_pas_un_echec(
    api: respx.MockRouter, video: HttpVideoProvider
) -> None:
    """Résultat momentanément illisible : la vidéo est peut-être prête, on la relira."""
    api.get(f"{REQUEST}/status").respond(json={"status": "COMPLETED"})
    api.get(REQUEST).mock(
        side_effect=[httpx.Response(502), httpx.Response(200, json={"video": {"url": FILE}})]
    )
    assert (await wait(video, job(), every_s=0)).status is JobStatus.SUCCEEDED


async def test_attente_limitee(api: respx.MockRouter, video: HttpVideoProvider) -> None:
    api.get(f"{REQUEST}/status").respond(json={"status": "IN_PROGRESS"})
    with pytest.raises(ProviderTimeout):
        await wait(video, job(), timeout_s=0, every_s=0)


# ── Textes ───────────────────────────────────────────────────────────────────


class Scene(BaseModel):
    texte: str
    plan: Literal["serré", "large"]


class Script(BaseModel):
    titre: str = Field(min_length=3)
    scenes: list[Scene] = Field(min_length=1, max_length=5)
    duree_s: int = Field(ge=5, le=60)


VALID = {"titre": "Éclat", "scenes": [{"texte": "Bonjour", "plan": "large"}], "duree_s": 15}


def reply(text: str, stop: str = "stop") -> httpx.Response:
    choice = {"message": {"content": text}, "finish_reason": stop}
    return httpx.Response(200, json={"choices": [choice], "usage": {"in": 1000, "out": 500}})


@pytest.fixture
def chat(api: respx.MockRouter) -> respx.Route:
    return api.post("https://nere.test/chat")


@pytest.fixture
def llm() -> HttpLLM:
    return HttpLLM(NERE, "plume", "k")


async def test_llm_texte(chat: respx.Route, llm: HttpLLM) -> None:
    chat.mock(return_value=reply("Bonjour"))
    result = await llm.complete(MESSAGES, temperature=0.2)
    assert result.output == "Bonjour"
    assert result.real_cost == Decimal("0.014")  # 1000 x 4 $ + 500 x 20 $ par million
    assert sent(chat) == {
        "model": "plume",
        "messages": [
            {"role": "system", "content": "Tu écris des scripts."},
            {"role": "user", "content": PROMPT},
        ],
        "temperature": 0.2,
    }


async def test_llm_objet_valide(chat: respx.Route, llm: HttpLLM) -> None:
    chat.mock(return_value=reply(json.dumps(VALID)))
    assert (await llm.complete(MESSAGES, Script)).output == Script.model_validate(VALID)
    schema = sent(chat)["response_format"]["schema"]
    assert schema["required"] == ["titre", "scenes", "duree_s"]
    assert schema["additionalProperties"] is False


async def test_llm_autre_format_d_agregateur(api: respx.MockRouter) -> None:
    text = f"```json\n{json.dumps(VALID)}\n```"
    route = api.post("https://fonio.test/mil:generate").respond(json={"parts": [{"text": text}]})
    messages = [*MESSAGES, LLMMessage("assistant", "D’accord")]
    result = await HttpLLM(FONIO, "mil", "k").complete(messages, Script, max_tokens=50)
    assert result.output == Script.model_validate(VALID)
    assert result.real_cost is None  # tarif non décrit
    body = sent(route)
    assert body["system"].startswith("Tu écris des scripts.")
    assert '"duree_s"' in body["system"]
    assert body["contents"] == [
        {"role": "user", "parts": [{"text": PROMPT}]},
        {"role": "model", "parts": [{"text": "D’accord"}]},
    ]
    assert body["max"] == 50


@respx.mock
async def test_llm_regarde_une_image() -> None:
    """Chaque fournisseur reçoit l'image dans sa forme, avec le texte."""
    ask = [LLMMessage("system", "Regarde."), LLMMessage("user", PROMPT, (b"photo",))]
    data = base64.b64encode(b"photo").decode()
    openai = [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": f"data:image/webp;base64,{data}"}},
    ]
    source = {"type": "base64", "media_type": "image/webp", "data": data}
    google = [{"text": PROMPT}, {"inlineData": {"mimeType": "image/webp", "data": data}}]
    for name, field, expected in (
        ("fal", "messages", {"role": "user", "content": openai}),
        ("gemini", "contents", {"role": "user", "parts": google}),
        (
            "anthropic",
            "messages",
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT},
                    {"type": "image", "source": source},
                ],
            },
        ),
    ):
        route = respx.post(url__regex=".*").respond(json={})
        with pytest.raises(ProviderError):
            await HttpLLM(load_aggregators()[name], "m", "k").complete(ask, Script)
        assert sent(route)[field][-1] == expected


async def test_llm_reponse_invalide_redemandee(chat: respx.Route, llm: HttpLLM) -> None:
    bad, good = reply(json.dumps(VALID | {"duree_s": 900})), reply(json.dumps(VALID))
    chat.mock(side_effect=[bad, good])
    result = await llm.complete(MESSAGES, Script)
    assert result.output.duree_s == 15
    assert result.real_cost == Decimal("0.028")  # les deux essais sont payés


async def test_llm_reponse_toujours_invalide_rejetee(chat: respx.Route, llm: HttpLLM) -> None:
    chat.mock(return_value=reply("pas du JSON"))
    with pytest.raises(ProviderFailed) as caught:
        await llm.complete(MESSAGES, Script)
    assert caught.value.code == "provider_invalid_output"
    assert chat.call_count == 3


async def test_llm_attente_croissante(
    chat: respx.Route, llm: HttpLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    pauses: list[float] = []

    async def sleep(seconds: float) -> None:
        pauses.append(seconds)

    monkeypatch.setattr(http_llm, "BACKOFF_S", 1.0)
    monkeypatch.setattr("app.modules.ai_gateway.http_llm.asyncio.sleep", sleep)
    chat.mock(side_effect=[httpx.Response(429), httpx.Response(500), reply("ok")])
    assert (await llm.complete(MESSAGES)).output == "ok"
    assert pauses == [1, 2]


@pytest.mark.parametrize(
    ("status", "expected", "attempts"),
    [
        (429, ProviderRateLimited, 3),
        (500, ProviderFailed, 3),
        (400, ProviderInvalidInput, 1),
        (401, ProviderFailed, 1),
    ],
)
async def test_llm_erreurs_traduites(
    chat: respx.Route, llm: HttpLLM, status: int, expected: type[ProviderError], attempts: int
) -> None:
    chat.respond(status)
    with pytest.raises(expected):
        await llm.complete(MESSAGES)
    assert chat.call_count == attempts


@pytest.mark.parametrize(
    ("stop", "code"),
    [("content_filter", "provider_content_refused"), ("length", "provider_output_truncated")],
)
async def test_llm_refus_et_reponse_coupee(
    chat: respx.Route, llm: HttpLLM, stop: str, code: str
) -> None:
    chat.mock(return_value=reply("", stop))
    with pytest.raises(ProviderError) as caught:
        await llm.complete(MESSAGES, Script)
    assert caught.value.code == code
    assert chat.call_count == 1


# ── Mode factice ─────────────────────────────────────────────────────────────


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    async def refuse(*_: Any, **__: Any) -> None:
        raise AssertionError("appel réseau en mode factice")

    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)


@pytest.mark.usefixtures("no_network")
async def test_factice_texte_et_objet() -> None:
    llm = get_llm(None)
    assert isinstance(llm, FakeLLM)
    assert isinstance((await llm.complete(MESSAGES)).output, str)
    assert isinstance((await llm.complete(MESSAGES, Script)).output, Script)


async def test_factice_echec_simule() -> None:
    settings = get_settings().model_copy(update={"AI_FAKE_FAIL_RATE": 1.0})
    provider = build_provider(ModelKind.VIDEO_REF, None, settings)
    assert isinstance(provider, VideoProvider)
    done = await provider.refresh(await submit(provider))
    assert (done.status, done.output_urls) == (JobStatus.FAILED, ())
    with pytest.raises(ProviderFailed):
        await get_llm(None, settings).complete(MESSAGES)


async def test_factice_delai_simule() -> None:
    settings = get_settings().model_copy(update={"AI_FAKE_DELAY_S": 60.0})
    provider = build_provider(ModelKind.VIDEO_REF, None, settings)
    assert isinstance(provider, VideoProvider)
    assert (await provider.refresh(await submit(provider))).status is JobStatus.RUNNING


class MemoryStorage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def write(self, key: str, data: bytes, *, content_type: str) -> None:
        self.files[key] = data


@pytest.mark.usefixtures("no_network")
async def test_factice_jusqu_au_media(db_session: AsyncSession) -> None:
    await seed_catalog(db_session, CATALOG)
    workspace = Workspace(name="Atelier", kind=WorkspaceKind.BRAND)
    db_session.add(workspace)
    await db_session.flush()
    memory = MemoryStorage()
    storage: StorageBackend = memory  # type: ignore[assignment]

    videos = await get_video_provider(db_session, MODELS["Wan 3.0"].id)
    done = await wait(videos, await submit(videos), every_s=0)
    [media] = await save_outputs(
        db_session, storage, videos, done, workspace_id=workspace.id, kind=MediaKind.VIDEO
    )
    assert (media.status, media.source) == (MediaStatus.READY, MediaSource.GENERATED)
    assert (media.width, media.height, media.duration_ms) == (360, 640, 5000)
    assert media.storage_key in memory.files

    images = await get_image_provider(db_session, MODELS["FLUX schnell"].id)
    done = await wait(images, await images.generate(PROMPT, ratio="1:1", n=2), every_s=0)
    medias = await save_outputs(
        db_session, storage, images, done, workspace_id=workspace.id, kind=MediaKind.IMAGE
    )
    assert [(item.width, item.height) for item in medias] == [(720, 720)] * 2


# ── Brancher un agrégateur ───────────────────────────────────────────────────


async def test_get_provider_lit_le_catalogue(db_session: AsyncSession) -> None:
    await seed_catalog(db_session, CATALOG)
    model = await db_session.get(AiModel, MODELS["Wan 3.0"].id)
    assert model is not None
    settings = real_settings()
    for ref, name in (("baobab:studio/film", "baobab"), ("karite:film-x", "karite")):
        model.provider_ref = ref  # changer d'agrégateur : une donnée, pas du code
        provider = await get_provider(db_session, model.id, settings)
        assert isinstance(provider, HttpVideoProvider)
        assert provider.name == name
        assert f"cle-{name}" in str(provider.client.auth)
    for model_id, code in (
        (uuid.uuid4(), "model_not_found"),
        (model.id, "model_kind_mismatch"),
        (MODELS["FLUX schnell"].id, "provider_unavailable"),  # relié, mais sans clé ici
        (MODELS["Eleven v4"].id, "model_unavailable"),
    ):
        with pytest.raises(AppError) as caught:
            await get_image_provider(db_session, model_id, settings)
        assert caught.value.code == code


@pytest.mark.parametrize(
    ("ref", "keys"),
    [
        ("baobab:studio/film", {}),  # clé absente
        ("inconnu:film", KEYS),
        ("baobab:studio/inconnu", KEYS),
        ("nere:plume", KEYS),  # ne fait que du texte
    ],
)
def test_agregateur_mal_branche(ref: str, keys: dict[str, SecretStr]) -> None:
    with pytest.raises(ProviderFailed) as caught:
        build_provider(ModelKind.VIDEO_REF, ref, real_settings(AI_KEYS=keys))
    assert (caught.value.code, caught.value.retryable) == ("provider_unavailable", False)


def test_modele_de_texte_du_catalogue() -> None:
    llm = get_llm("nere:plume", real_settings())
    assert isinstance(llm, HttpLLM)
    assert (llm.name, llm.model) == ("nere", "plume")
    with pytest.raises(ProviderFailed):
        get_llm(None, real_settings())


def test_factice_interdit_en_production() -> None:
    with pytest.raises(RuntimeError):
        get_llm(None, get_settings().model_copy(update={"ENV": "production"}))


class SpecialVideo(FakeVideoProvider):
    """Adaptateur écrit à la main, pour une API impossible à décrire."""

    def __init__(self, aggregator: Aggregator, model: str, key: str) -> None:
        super().__init__(f"{aggregator.name}/{model}/{key}")


def test_adaptateur_sur_mesure(monkeypatch: pytest.MonkeyPatch) -> None:
    special = describe("special", f"adapters: {{video_ref: '{__name__}:SpecialVideo'}}")
    monkeypatch.setitem(PLUGGED, "special", special)
    settings = real_settings(AI_KEYS={"special": SecretStr("k")})
    provider = build_provider(ModelKind.VIDEO_REF, "special:film", settings)
    assert isinstance(provider, SpecialVideo)
    assert provider.endpoint == "special/film/k"


def test_cles_lues_dans_l_environnement(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_KEYS__KARITE", "valeur")
    settings = Settings()
    assert settings.AI_KEYS["karite"].get_secret_value() == "valeur"
    assert "valeur" not in repr(settings)


def test_modele_a_copier_et_agregateurs_branches_valides() -> None:
    assert read_aggregator(AGGREGATORS_DIR / "_modele.yaml").models
    plugged = load_aggregators()
    assert "_modele" not in plugged
    for model in CATALOG.models:
        if model.provider_ref:
            name, _, ref = model.provider_ref.partition(":")
            spec = plugged[name].models[ref]
            durations = {str(value) for value in spec.values.get("duration", [])}
            assert not durations or {str(d) for d in model.durations_s or []} <= durations


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"{prompt}"', '"{promt}"'),
        ("{route}", "{rout}"),
        ("{app}/requests/{id}/status", "{route}/requests/{id}/status"),
        ("Key {key}", "Key {cle}"),
        ("request_id", "request_id\n  inconnu: 1"),
    ],
)
def test_description_fausse_refusee_au_chargement(old: str, new: str) -> None:
    text = yaml.safe_dump(BAOBAB.model_dump(mode="json", exclude={"name"}, exclude_none=True))
    describe("baobab", text)
    assert old.strip('"') in text
    with pytest.raises(ValidationError):
        describe("baobab", text.replace(old.strip('"'), new.strip('"')))


# ── fal.ai : la vraie description, avec les réponses de sa documentation ──────

FAL = "https://queue.fal.run"


@pytest.fixture
def fal(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setitem(PLUGGED, "fal", load_aggregators()["fal"])
    return real_settings(AI_KEYS={"fal": SecretStr("cle-fal")})


@respx.mock
async def test_fal_image_a_partir_de_references(fal: Settings) -> None:
    model = next(m for m in CATALOG.models if m.name == "FLUX 3 Klein")
    provider = build_provider(ModelKind.IMAGE_EDIT, model.provider_ref, fal)
    assert isinstance(provider, HttpImageProvider)
    submit_route = respx.post(f"{FAL}/blackforestlabs/flux-3/klein/edit-image").respond(
        json={"request_id": "r1"}
    )
    # Le suivi se fait sur le début du nom seulement (propriétaire/application).
    request = f"{FAL}/blackforestlabs/flux-3/requests/r1"
    status = respx.get(f"{request}/status").respond(json={"status": "IN_PROGRESS"})
    respx.get(request).respond(json={"images": [{"url": "https://v3.fal.test/a.png"}]})

    job = await provider.generate(PROMPT, [IMAGE], ratio="16:9", seed=7)
    sent = submit_route.calls.last.request
    assert sent.headers["Authorization"] == "Key cle-fal"
    assert json.loads(sent.content) == {
        "prompt": PROMPT,
        "image_urls": [IMAGE.url],
        "image_size": {"width": 1312, "height": 736},  # sous 1 mégapixel
        "num_images": 1,
        "seed": 7,
    }
    assert (await provider.refresh(job)).status is JobStatus.RUNNING
    status.respond(json={"status": "COMPLETED"})
    done = await provider.refresh(job)
    assert (done.status, done.output_urls) == (JobStatus.SUCCEEDED, ("https://v3.fal.test/a.png",))
    assert done.real_cost == Decimal("0.009")


@respx.mock
@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"detail": [{"type": "content_policy_violation"}]}, "provider_content_refused"),
        ({"detail": "échec", "error_type": "generation_timeout"}, "provider_timeout"),
    ],
)
async def test_fal_erreurs(fal: Settings, body: dict[str, Any], code: str) -> None:
    provider = build_provider(ModelKind.IMAGE, "fal:fal-ai/flux/schnell", fal)
    assert isinstance(provider, HttpImageProvider)
    respx.post(f"{FAL}/fal-ai/flux/schnell").respond(json={"request_id": "r1"})
    respx.get(f"{FAL}/fal-ai/flux/requests/r1/status").respond(json={"status": "COMPLETED"})
    respx.get(f"{FAL}/fal-ai/flux/requests/r1").respond(422, json=body)
    done = await provider.refresh(await provider.generate(PROMPT, ratio="3:4"))
    assert done.status is JobStatus.FAILED
    assert done.error is not None and done.error.code == code


FAL_IMAGES = [
    m
    for m in CATALOG.models
    if (m.provider_ref or "").startswith("fal:")
    and m.kind in (ModelKind.IMAGE, ModelKind.IMAGE_EDIT)
]


@respx.mock
@pytest.mark.parametrize("model", FAL_IMAGES, ids=lambda m: f"{m.name} {m.kind.value}")
async def test_fal_chaque_modele_d_image(fal: Settings, model: ModelEntry) -> None:
    """Chaque format du studio est accepté, et le suivi vise la bonne adresse."""
    provider = build_provider(model.kind, model.provider_ref, fal)
    assert isinstance(provider, HttpImageProvider)
    endpoint = (model.provider_ref or "").removeprefix("fal:")
    app = "/".join(endpoint.split("/")[:2])
    submit_route = respx.post(f"{FAL}/{endpoint}").respond(json={"request_id": "r1"})
    respx.get(f"{FAL}/{app}/requests/r1/status").respond(json={"status": "COMPLETED"})
    respx.get(f"{FAL}/{app}/requests/r1").respond(
        json={"images": [{"url": "https://v3.fal.test/a.png"}]}
    )
    refs = [IMAGE] if model.kind is ModelKind.IMAGE_EDIT else []
    for ratio in ("1:1", "3:4", "4:5", "9:16", "16:9"):
        job = await provider.generate(PROMPT, refs, ratio=ratio, seed=7)
        sent = json.loads(submit_route.calls.last.request.content)
        assert sent["prompt"] == PROMPT
        assert sent.get("image_urls") == ([IMAGE.url] if refs else None)
        size = sent.get("image_size")
        assert sent.get("aspect_ratio") == (None if size else ratio)
        if size:
            width, height = (int(part) for part in ratio.split(":"))
            assert size["width"] / size["height"] == pytest.approx(width / height, rel=0.01)
            assert size["width"] * size["height"] <= 2_601_123  # au-delà, Seedream coûte plus
    done = await provider.refresh(job)
    assert done.status is JobStatus.SUCCEEDED
    assert done.real_cost == model.provider_cost_usd  # le même coût des deux côtés


FAL_VIDEOS = [m for m in CATALOG.models if m.kind is ModelKind.VIDEO_REF]
VOICE = MediaRef("https://stockage.test/voix.mp3?token=secret", 4)


def _names(value: Any) -> set[str]:
    """Clés d'un corps de demande qui portent ce fichier."""
    return {key for key, sent in value.items() if VOICE.url in json.dumps(sent)}


@respx.mock
@pytest.mark.parametrize("model", FAL_VIDEOS, ids=lambda m: f"{m.name} {m.quality}")
async def test_fal_chaque_modele_video(fal: Settings, model: ModelEntry) -> None:
    """Fiches, voix et prompt dans une seule demande, à la qualité choisie et au prix annoncé."""
    provider = build_provider(model.kind, model.provider_ref, fal)
    assert isinstance(provider, HttpVideoProvider)
    endpoint = (model.provider_ref or "").removeprefix("fal:")
    assert endpoint in (model.source_url or "")
    app = "/".join(endpoint.split("/")[:2])
    submit_route = respx.post(f"{FAL}/{endpoint}").respond(json={"request_id": "r1"})
    respx.get(f"{FAL}/{app}/requests/r1/status").respond(json={"status": "COMPLETED"})
    respx.get(f"{FAL}/{app}/requests/r1").respond(
        json={"video": {"url": "https://v3.fal.test/a.mp4"}}
    )
    quality = str(model.quality)
    durations = model.durations_s or []
    for ratio in ("9:16", "1:1", "4:5", "16:9"):
        for seconds in (min(durations), max(durations)):
            await provider.generate(
                PROMPT, [IMAGE] * 5, duration_s=seconds, ratio=ratio, resolution=quality
            )
            sent = json.loads(submit_route.calls.last.request.content)
            assert int(sent["duration"]) == seconds and not _names(sent)
            # Le 4:5 n'existe chez aucun : demandé en 3:4, recadré au montage.
            assert sent["aspect_ratio"] == ("3:4" if ratio == "4:5" else ratio)
    job = await provider.generate(
        PROMPT, [IMAGE] * 2, VOICE, duration_s=5, ratio="9:16", resolution=quality
    )
    sent = json.loads(submit_route.calls.last.request.content)
    assert sent["prompt"] == PROMPT and len(_names(sent)) == 1
    assert json.dumps(sent).count(IMAGE.url) == 2
    assert sent["resolution"].lower() in (quality, {"720p": "768p"}.get(quality))
    if model.provider == "MiniMax":  # notre voix, gardée telle quelle
        assert sent["target_audio_url"] == VOICE.url
    done = await provider.refresh(job)
    assert (done.status, done.output_urls) == (JobStatus.SUCCEEDED, ("https://v3.fal.test/a.mp4",))
    assert done.real_cost == 5 * (model.provider_cost_usd or 0)  # le même coût des deux côtés


@respx.mock
async def test_fal_cout_annonce_par_le_modele(fal: Settings) -> None:
    provider = build_provider(ModelKind.IMAGE, "fal:google/nano-banana-3", fal)
    assert isinstance(provider, HttpImageProvider)
    respx.post(f"{FAL}/google/nano-banana-3").respond(json={"request_id": "r1"})
    request = f"{FAL}/google/nano-banana-3/requests/r1"
    respx.get(f"{request}/status").respond(json={"status": "COMPLETED"})
    respx.get(request).respond(
        json={"images": [{"url": "https://v3.fal.test/a.png"}], "usage": {"cost": 0.0521}}
    )
    done = await provider.refresh(await provider.generate(PROMPT, ratio="3:4"))
    assert done.real_cost == Decimal("0.0521")


@respx.mock
async def test_fal_textes(fal: Settings) -> None:
    """Toutes les IA de texte de fal.ai passent par une adresse, qui annonce son coût."""
    route = respx.post("https://fal.run/openrouter/router/openai/v1/chat/completions").respond(
        json={
            "choices": [{"message": {"content": json.dumps(VALID)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 40, "completion_tokens": 227, "cost": 0.0005795},
        }
    )
    refs = [
        m.provider_ref
        for m in CATALOG.models
        if m.kind is ModelKind.LLM and (m.provider_ref or "").startswith("fal:")
    ]
    assert len(refs) == 4
    for ref in refs:
        result = await get_llm(ref, fal).complete(MESSAGES, Script, temperature=0.8)
        assert result.output == Script.model_validate(VALID)
        assert result.real_cost == Decimal("0.0005795")
        sent = route.calls.last.request
        assert sent.headers["Authorization"] == "Key cle-fal"
        body = json.loads(sent.content)
        assert f"fal:{body['model']}" == ref
        assert body["response_format"]["json_schema"]["strict"] is True
        assert "temperature" not in body


def test_fal_tailles_sous_un_megapixel() -> None:
    """fal.ai facture chaque mégapixel commencé : une image plus grande coûterait le double."""
    for name in ("fal-ai/flux/schnell", "blackforestlabs/flux-3/klein/edit-image"):
        sizes = load_aggregators()["fal"].models[name].values["ratio"]
        assert isinstance(sizes, dict)
        for ratio, size in sizes.items():
            width, height = (int(part) for part in str(ratio).split(":"))
            assert size["width"] * size["height"] <= 1_000_000
            assert size["width"] / size["height"] == pytest.approx(width / height, rel=0.01)


# ── Journal ──────────────────────────────────────────────────────────────────


async def test_journal_sans_donnee_personnelle(
    api: respx.MockRouter, video: HttpVideoProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Journal neuf : voir test_jobs.py, un test précédent a pu le mettre en cache.
    monkeypatch.setattr(interfaces, "logger", structlog.get_logger("app.ai"))
    api.post(SUBMIT).respond(json={"request_id": "req-1"})
    api.get(f"{REQUEST}/status").respond(json={"status": "COMPLETED"})
    api.get(REQUEST).respond(
        422, json={"detail": [{"type": "value_error", "msg": PROMPT}, {"type": PROMPT}]}
    )
    with structlog.testing.capture_logs() as logs:
        await video.refresh(await submit(video))
    calls = [entry for entry in logs if entry["event"] == "ai_call"]
    assert [entry["status"] for entry in calls] == ["submitted", "failed"]
    assert all(entry["model"] == "studio/film" and "duration_s" in entry for entry in calls)
    text = str(logs)
    assert "value_error" in text
    for private in (PROMPT, "secret", "cle-baobab"):
        assert private not in text
