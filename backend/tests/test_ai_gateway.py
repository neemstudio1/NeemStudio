"""Passerelle IA : aucun test n'appelle un vrai fournisseur.

fal est simulé avec respx. Le SDK d'Anthropic utilise httpx2, que respx ne voit pas : ses
réponses passent par le transport de test de httpx2.
"""

import hashlib
import json
import time
import uuid
from base64 import urlsafe_b64encode
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

import anthropic
import httpx
import httpx2
import pytest
import respx
import structlog
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx import Headers
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.modules.accounts.models import Workspace, WorkspaceKind
from app.modules.ai_gateway import fal
from app.modules.ai_gateway.anthropic_llm import AnthropicLLM
from app.modules.ai_gateway.errors import (
    ProviderError,
    ProviderFailed,
    ProviderInvalidInput,
    ProviderRateLimited,
    ProviderTimeout,
)
from app.modules.ai_gateway.fake import FakeLLM
from app.modules.ai_gateway.fal import (
    FalClient,
    FalImageProvider,
    FalProvider,
    FalVideoProvider,
    FalWebhook,
)
from app.modules.ai_gateway.fal_models import IMAGE_MODELS, SIZES, VIDEO_MODELS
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
from app.modules.catalog.rules import ModelKind
from app.modules.catalog.seed import load_catalog, seed_catalog
from app.modules.media.rules import MediaKind, MediaSource, MediaStatus
from app.modules.media.storage import StorageBackend

CATALOG = load_catalog()
MODELS = {model.name: model for model in CATALOG.models}
SEEDANCE = "bytedance/seedance-2.5/image-to-video"
SUBMIT = f"https://queue.fal.run/{SEEDANCE}"
REQUEST = "https://queue.fal.run/bytedance/seedance-2.5/requests/req-1"
IMAGE = MediaRef("https://stockage.test/image.png?token=secret")
PROMPT = "Aïcha montre le flacon"


def real_settings(**values: Any) -> Settings:
    return get_settings().model_copy(update={"AI_PROVIDER_MODE": "real", **values})


@pytest.fixture
def fal_api() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def video() -> FalVideoProvider:
    return FalVideoProvider(FalClient("cle-fal"), SEEDANCE)


def job(**values: Any) -> ProviderJob:
    defaults: dict[str, Any] = {
        "provider": "fal",
        "endpoint": SEEDANCE,
        "provider_job_id": "req-1",
        "status": JobStatus.QUEUED,
        "created_at": datetime.now(UTC),
    }
    return ProviderJob(**(defaults | values))


async def submit(provider: VideoProvider) -> ProviderJob:
    return await provider.generate(PROMPT, IMAGE, duration_s=5, ratio="9:16")


# ── fal : dépôt ──────────────────────────────────────────────────────────────


async def test_depot_envoie_les_parametres_du_modele(
    fal_api: respx.MockRouter, video: FalVideoProvider
) -> None:
    route = fal_api.post(SUBMIT).respond(json={"request_id": "req-1"})
    result = await submit(video)
    assert (result.status, result.provider_job_id) == (JobStatus.QUEUED, "req-1")
    request = route.calls.last.request
    assert request.headers["authorization"] == "Key cle-fal"
    assert json.loads(request.content) == {
        "prompt": PROMPT,
        "image_url": IMAGE.url,
        "duration": "5",
        "resolution": "720p",
        "generate_audio": False,
    }


async def test_depot_avec_webhook(fal_api: respx.MockRouter) -> None:
    route = fal_api.post(SUBMIT).respond(json={"request_id": "req-1"})
    await submit(FalVideoProvider(FalClient("k"), SEEDANCE, "https://api.test/fal"))
    assert route.calls.last.request.url.params["fal_webhook"] == "https://api.test/fal"


@pytest.mark.parametrize(
    ("status", "body", "expected", "retryable"),
    [
        (429, {"detail": "slow down"}, ProviderRateLimited, True),
        (500, {"detail": "x", "error_type": "internal_error"}, ProviderFailed, True),
        (503, None, ProviderFailed, True),
        (504, {"error_type": "startup_timeout"}, ProviderTimeout, True),
        (422, {"detail": [{"type": "image_too_small"}]}, ProviderInvalidInput, False),
        (422, {"detail": [{"type": "content_policy_violation"}]}, ProviderInvalidInput, False),
        (403, {"detail": "Exhausted balance"}, ProviderFailed, False),
    ],
)
async def test_erreurs_traduites(
    fal_api: respx.MockRouter,
    video: FalVideoProvider,
    status: int,
    body: Any,
    expected: type[ProviderError],
    retryable: bool,
) -> None:
    route = fal_api.post(SUBMIT).respond(status, json=body)
    with pytest.raises(expected) as caught:
        await submit(video)
    assert type(caught.value) is expected
    assert caught.value.retryable is retryable
    assert route.call_count == 1  # la relance appartient à la file de tâches (J10)


async def test_depot_sans_reponse_n_est_pas_a_refaire(
    fal_api: respx.MockRouter, video: FalVideoProvider
) -> None:
    fal_api.post(SUBMIT).mock(side_effect=httpx.ReadTimeout("trop long"))
    with pytest.raises(ProviderTimeout) as caught:
        await submit(video)
    assert caught.value.retryable is False


# ── fal : suivi ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "expected"),
    [("IN_QUEUE", JobStatus.QUEUED), ("IN_PROGRESS", JobStatus.RUNNING)],
)
async def test_suivi_en_cours(
    fal_api: respx.MockRouter, video: FalVideoProvider, status: str, expected: JobStatus
) -> None:
    fal_api.get(f"{REQUEST}/status").respond(202, json={"status": status})
    assert (await video.refresh(job())).status is expected


def price(fal_api: respx.MockRouter, unit_price: float = 0.0214) -> respx.Route:
    item = {"endpoint_id": SEEDANCE, "unit_price": unit_price, "unit": "x", "currency": "USD"}
    return fal_api.get(fal.PRICING_URL).respond(json={"prices": [item]})


async def test_succes_avec_cout_reel(fal_api: respx.MockRouter, video: FalVideoProvider) -> None:
    fal_api.get(f"{REQUEST}/status").respond(json={"status": "COMPLETED"})
    fal_api.get(REQUEST).respond(
        json={"video": {"url": "https://fal.media/v.mp4"}, "seed": 1},
        headers={"x-fal-billable-units": "110.5"},
    )
    prices = price(fal_api)
    done = await video.refresh(job())
    assert done.status is JobStatus.SUCCEEDED
    assert done.output_urls == ("https://fal.media/v.mp4",)
    assert done.real_cost == Decimal("110.5") * Decimal("0.0214")
    await video.refresh(job())
    assert prices.call_count == 1  # tarif gardé en mémoire
    assert await video.refresh(done) is done


async def test_cout_introuvable_ne_fait_pas_echouer(
    fal_api: respx.MockRouter, video: FalVideoProvider
) -> None:
    fal_api.get(f"{REQUEST}/status").respond(json={"status": "COMPLETED"})
    fal_api.get(REQUEST).respond(
        json={"video": {"url": "https://fal.media/v.mp4"}}, headers={"x-fal-billable-units": "5"}
    )
    fal_api.get(fal.PRICING_URL).respond(500)
    done = await video.refresh(job())
    assert (done.status, done.real_cost) == (JobStatus.SUCCEEDED, None)


async def test_echec_du_modele(fal_api: respx.MockRouter, video: FalVideoProvider) -> None:
    fal_api.get(f"{REQUEST}/status").respond(json={"status": "COMPLETED"})
    fal_api.get(REQUEST).respond(422, json={"detail": [{"type": "content_policy_violation"}]})
    done = await video.refresh(job())
    assert done.status is JobStatus.FAILED
    assert done.error is not None
    assert done.error.code == "provider_content_refused"


async def test_panne_de_la_file_n_est_pas_un_echec(
    fal_api: respx.MockRouter, video: FalVideoProvider
) -> None:
    """Résultat momentanément illisible : la vidéo est peut-être prête, on la relira."""
    fal_api.get(f"{REQUEST}/status").respond(json={"status": "COMPLETED"})
    fal_api.get(REQUEST).mock(
        side_effect=[
            httpx.Response(502),
            httpx.Response(200, json={"video": {"url": "https://fal.media/v.mp4"}}),
        ]
    )
    done = await wait(video, job(), every_s=0)
    assert done.status is JobStatus.SUCCEEDED


async def test_attente_limitee(fal_api: respx.MockRouter, video: FalVideoProvider) -> None:
    fal_api.get(f"{REQUEST}/status").respond(json={"status": "IN_PROGRESS"})
    with pytest.raises(ProviderTimeout):
        await wait(video, job(), timeout_s=0, every_s=0)


# ── fal : modèles du catalogue ───────────────────────────────────────────────


def test_chaque_modele_du_catalogue_est_pret() -> None:
    for model in CATALOG.models:
        assert model.provider_ref is not None, model.name
        endpoint = model.provider_ref.removeprefix("fal:")
        if model.kind is ModelKind.IMAGE:
            assert endpoint in IMAGE_MODELS
        elif model.kind is ModelKind.VIDEO:
            spec = VIDEO_MODELS[endpoint]
            assert set(model.durations_s or []) <= set(spec.durations), model.name


def test_tailles_en_pixels() -> None:
    for ratio, (width, height) in SIZES.items():
        left, right = map(int, ratio.split(":"))
        assert width * right == height * left
        assert width % 16 == height % 16 == 0
        assert 921_600 <= width * height <= 1536 * 1536


async def test_image_avec_references(fal_api: respx.MockRouter) -> None:
    route = fal_api.post("https://queue.fal.run/fal-ai/nano-banana-2/edit").respond(
        json={"request_id": "r"}
    )
    provider = FalImageProvider(FalClient("k"), "fal-ai/nano-banana-2")
    result = await provider.generate(PROMPT, [IMAGE], ratio="4:5", n=2, seed=7)
    assert result.endpoint == "fal-ai/nano-banana-2/edit"
    assert json.loads(route.calls.last.request.content) == {
        "prompt": PROMPT,
        "aspect_ratio": "4:5",
        "num_images": 2,
        "seed": 7,
        "image_urls": [IMAGE.url],
    }


async def test_kling_1080p_passe_par_la_version_pro(fal_api: respx.MockRouter) -> None:
    pro = "fal-ai/kling-video/v3/pro/image-to-video"
    fal_api.post(f"https://queue.fal.run/{pro}").respond(json={"request_id": "r"})
    provider = FalVideoProvider(FalClient("k"), "fal-ai/kling-video/v3/standard/image-to-video")
    result = await provider.generate(
        PROMPT, IMAGE, IMAGE, duration_s=5, ratio="9:16", resolution="1080p"
    )
    assert result.endpoint == pro


@pytest.mark.parametrize(
    "options",
    [
        {"duration_s": 5, "ratio": "9:16"},
        {"duration_s": 8, "ratio": "1:1"},
        {"duration_s": 8, "ratio": "9:16", "resolution": "4k"},
        {"duration_s": 8, "ratio": "9:16", "end_image": IMAGE},
    ],
)
async def test_demande_impossible_refusee_avant_l_appel(
    fal_api: respx.MockRouter, options: dict[str, Any]
) -> None:
    veo = FalVideoProvider(FalClient("k"), "fal-ai/veo3/image-to-video")
    with pytest.raises(ProviderInvalidInput):
        await veo.generate(PROMPT, IMAGE, **options)
    assert not fal_api.calls


# ── fal : webhook ────────────────────────────────────────────────────────────


async def test_signature_du_webhook(fal_api: respx.MockRouter) -> None:
    key = Ed25519PrivateKey.generate()
    public = urlsafe_b64encode(key.public_key().public_bytes_raw()).decode().rstrip("=")
    fal_api.get(fal.JWKS_URL).respond(json={"keys": [{"x": public}]})
    body = b'{"status": "OK"}'

    def headers(age_s: int = 0) -> Headers:
        stamp = str(int(time.time()) - age_s)
        message = "\n".join(("req-1", "u", stamp, hashlib.sha256(body).hexdigest())).encode()
        return Headers(
            {
                "X-Fal-Webhook-Request-Id": "req-1",
                "X-Fal-Webhook-User-Id": "u",
                "X-Fal-Webhook-Timestamp": stamp,
                "X-Fal-Webhook-Signature": key.sign(message).hex(),
            }
        )

    webhook = FalWebhook()
    assert await webhook.verify(headers(), body) == "req-1"
    for bad_headers, bad_body in (
        (headers(), b'{"status": "ERROR"}'),
        (headers(age_s=3600), body),
        (Headers(), body),
    ):
        with pytest.raises(AppError) as caught:
            await webhook.verify(bad_headers, bad_body)
        assert caught.value.status_code == 401


# ── LLM ──────────────────────────────────────────────────────────────────────


class Scene(BaseModel):
    texte: str
    plan: Literal["serré", "large"]


class Script(BaseModel):
    titre: str = Field(min_length=3)
    scenes: list[Scene] = Field(min_length=1, max_length=5)
    duree_s: int = Field(ge=5, le=60)


VALID = {"titre": "Éclat", "scenes": [{"texte": "Bonjour", "plan": "large"}], "duree_s": 15}
MESSAGES = [LLMMessage("system", "Tu écris des scripts."), LLMMessage("user", PROMPT)]


def reply(text: str, stop_reason: str = "end_turn") -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}],
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 500},
        },
    )


def api_error(status: int) -> httpx2.Response:
    body = {"type": "error", "error": {"type": "api_error", "message": "x"}}
    return httpx2.Response(status, json=body, headers={"retry-after-ms": "1"})


LLMFactory = Callable[..., tuple[AnthropicLLM, list[dict[str, Any]]]]


@pytest.fixture
def claude() -> LLMFactory:
    """Claude dont les réponses sont données d'avance ; la dernière se répète."""

    def build(*responses: httpx2.Response) -> tuple[AnthropicLLM, list[dict[str, Any]]]:
        calls: list[dict[str, Any]] = []

        def handle(request: httpx2.Request) -> httpx2.Response:
            calls.append(json.loads(request.content))
            return responses[min(len(calls), len(responses)) - 1]

        client = anthropic.AsyncAnthropic(
            api_key="k",
            max_retries=2,
            http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handle)),
        )
        return AnthropicLLM("k", "claude-opus-5-5", client), calls

    return build


async def test_llm_texte(claude: LLMFactory) -> None:
    llm, calls = claude(reply("Bonjour"))
    result = await llm.complete(MESSAGES, temperature=0.2)
    assert result.output == "Bonjour"
    assert result.real_cost == Decimal("0.014")  # 1000 x 4 $ + 500 x 20 $ par million
    assert calls[0]["system"] == "Tu écris des scripts."
    assert calls[0]["messages"] == [{"role": "user", "content": PROMPT}]
    assert "temperature" not in calls[0]  # refusée par les modèles actuels


async def test_llm_objet_valide(claude: LLMFactory) -> None:
    llm, calls = claude(reply(json.dumps(VALID)))
    result = await llm.complete(MESSAGES, Script)
    assert result.output == Script.model_validate(VALID)
    assert calls[0]["output_config"]["format"]["type"] == "json_schema"


async def test_llm_reponse_invalide_redemandee(claude: LLMFactory) -> None:
    llm, calls = claude(reply(json.dumps(VALID | {"duree_s": 900})), reply(json.dumps(VALID)))
    result = await llm.complete(MESSAGES, Script)
    assert result.output.duree_s == 15
    assert len(calls) == 2
    assert result.real_cost == Decimal("0.028")  # les deux essais sont payés


async def test_llm_reponse_toujours_invalide_rejetee(claude: LLMFactory) -> None:
    llm, calls = claude(reply("pas du JSON"))
    with pytest.raises(ProviderFailed) as caught:
        await llm.complete(MESSAGES, Script)
    assert caught.value.code == "provider_invalid_output"
    assert len(calls) == 3


@pytest.mark.parametrize("status", [429, 500, 529])
async def test_llm_erreur_temporaire_reessayee(claude: LLMFactory, status: int) -> None:
    llm, calls = claude(api_error(status), api_error(status), reply("ok"))
    assert (await llm.complete(MESSAGES)).output == "ok"
    assert len(calls) == 3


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
    claude: LLMFactory, status: int, expected: type[ProviderError], attempts: int
) -> None:
    llm, calls = claude(api_error(status))
    with pytest.raises(expected):
        await llm.complete(MESSAGES)
    assert len(calls) == attempts


@pytest.mark.parametrize(
    ("stop_reason", "code"),
    [("refusal", "provider_content_refused"), ("max_tokens", "provider_output_truncated")],
)
async def test_llm_refus_et_reponse_coupee(claude: LLMFactory, stop_reason: str, code: str) -> None:
    llm, calls = claude(reply("", stop_reason))
    with pytest.raises(ProviderError) as caught:
        await llm.complete(MESSAGES, Script)
    assert caught.value.code == code
    assert len(calls) == 1


# ── Mode factice ─────────────────────────────────────────────────────────────


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    async def refuse(*_: Any, **__: Any) -> None:
        raise AssertionError("appel réseau en mode factice")

    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)
    monkeypatch.setattr(httpx2.AsyncClient, "send", refuse)


@pytest.mark.usefixtures("no_network")
async def test_factice_texte_et_objet() -> None:
    llm = get_llm()
    assert isinstance(llm, FakeLLM)
    assert isinstance((await llm.complete(MESSAGES)).output, str)
    assert isinstance((await llm.complete(MESSAGES, Script)).output, Script)


async def test_factice_echec_simule() -> None:
    settings = get_settings().model_copy(update={"AI_FAKE_FAIL_RATE": 1.0})
    ref = MODELS["Seedance 2.5"].provider_ref
    provider = build_provider(ModelKind.VIDEO, ref, settings)
    assert isinstance(provider, VideoProvider)
    done = await provider.refresh(await submit(provider))
    assert (done.status, done.output_urls) == (JobStatus.FAILED, ())
    with pytest.raises(ProviderFailed):
        await get_llm(settings).complete(MESSAGES)


async def test_factice_delai_simule() -> None:
    settings = get_settings().model_copy(update={"AI_FAKE_DELAY_S": 60.0})
    provider = build_provider(ModelKind.VIDEO, "fal:a/b", settings)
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

    videos = await get_video_provider(db_session, MODELS["Seedance 2.5"].id)
    done = await wait(videos, await submit(videos), every_s=0)
    [media] = await save_outputs(
        db_session, storage, videos, done, workspace_id=workspace.id, kind=MediaKind.VIDEO
    )
    assert (media.status, media.source) == (MediaStatus.READY, MediaSource.GENERATED)
    assert (media.width, media.height, media.duration_ms) == (360, 640, 5000)
    assert media.storage_key in memory.files

    images = await get_image_provider(db_session, MODELS["FLUX 3"].id)
    done = await wait(images, await images.generate(PROMPT, ratio="1:1", n=2), every_s=0)
    medias = await save_outputs(
        db_session, storage, images, done, workspace_id=workspace.id, kind=MediaKind.IMAGE
    )
    assert [(item.width, item.height) for item in medias] == [(720, 720)] * 2


# ── Choix du fournisseur ─────────────────────────────────────────────────────


async def test_get_provider_lit_le_catalogue(db_session: AsyncSession) -> None:
    await seed_catalog(db_session, CATALOG)
    settings = real_settings(FAL_KEY=SecretStr("k"))
    provider = await get_provider(db_session, MODELS["Seedance 2.5"].id, settings)
    assert isinstance(provider, FalProvider)
    assert provider.endpoint == SEEDANCE
    for model_id, code in (
        (uuid.uuid4(), "model_not_found"),
        (MODELS["Seedance 2.5"].id, "model_kind_mismatch"),
        (MODELS["Eleven v4"].id, "model_unavailable"),
    ):
        with pytest.raises(AppError) as caught:
            await get_image_provider(db_session, model_id, settings)
        assert caught.value.code == code


def test_cle_absente_ou_factice_en_production() -> None:
    with pytest.raises(ProviderFailed):
        build_provider(ModelKind.VIDEO, f"fal:{SEEDANCE}", real_settings())
    with pytest.raises(ProviderFailed):
        get_llm(real_settings())
    with pytest.raises(RuntimeError):
        get_llm(get_settings().model_copy(update={"ENV": "production"}))


# ── Journal ──────────────────────────────────────────────────────────────────


async def test_journal_sans_donnee_personnelle(
    fal_api: respx.MockRouter, video: FalVideoProvider
) -> None:
    fal_api.post(SUBMIT).respond(json={"request_id": "req-1"})
    fal_api.get(f"{REQUEST}/status").respond(json={"status": "COMPLETED"})
    fal_api.get(REQUEST).respond(
        422, json={"detail": [{"type": "value_error", "msg": PROMPT, "input": IMAGE.url}]}
    )
    with structlog.testing.capture_logs() as logs:
        await video.refresh(await submit(video))
    calls = [entry for entry in logs if entry["event"] == "ai_call"]
    assert [entry["status"] for entry in calls] == ["submitted", "failed"]
    assert all(entry["model"] == SEEDANCE and "duration_s" in entry for entry in calls)
    text = str(logs)
    assert PROMPT not in text
    assert "secret" not in text
    assert "cle-fal" not in text
