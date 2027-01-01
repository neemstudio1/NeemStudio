"""Point d'entrée de la passerelle : ce que les autres modules appellent.

provider = await get_video_provider(db, model_id)
job = await provider.generate(prompt, images, voice, duration_s=5, ratio="9:16")
job = await provider.refresh(job)  # jusqu'à job.is_done
medias = await save_outputs(db, storage, provider, job, workspace_id=..., kind=...)
"""

import asyncio
import time
import uuid
from collections.abc import Sequence
from decimal import Decimal
from importlib import import_module
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.modules.ai_gateway.aggregators import Aggregator, ModelSpec, load_aggregators
from app.modules.ai_gateway.errors import ProviderError, ProviderFailed, ProviderTimeout
from app.modules.ai_gateway.fake import (
    FakeImageProvider,
    FakeLLM,
    FakeTTSProvider,
    FakeVideoProvider,
)
from app.modules.ai_gateway.http import unavailable
from app.modules.ai_gateway.http_llm import HttpLLM
from app.modules.ai_gateway.http_media import (
    HttpImageProvider,
    HttpTTSProvider,
    HttpVideoProvider,
)
from app.modules.ai_gateway.interfaces import (
    Download,
    ImageProvider,
    JobProvider,
    JobStatus,
    LLMProvider,
    MediaRef,
    ProviderJob,
    TTSProvider,
    VideoProvider,
)
from app.modules.catalog.models import AiModel
from app.modules.catalog.rules import ModelKind
from app.modules.media.models import Media
from app.modules.media.probe import UnreadableMediaError
from app.modules.media.rules import MediaKind
from app.modules.media.service import save_generated_media
from app.modules.media.storage import StorageBackend

# Les images attendent parfois longtemps dans la file du fournisseur.
REF_URL_TTL = 6 * 3600
IMAGE_KINDS = (ModelKind.IMAGE, ModelKind.IMAGE_EDIT)


def _unavailable() -> AppError:
    return AppError("model_unavailable", "Ce modèle n’est pas encore disponible.", 409)


def _is_fake(settings: Settings) -> bool:
    if settings.AI_PROVIDER_MODE != "fake":
        return False
    if settings.is_production:  # sinon des clients paieraient des images d'exemple
        raise RuntimeError("AI_PROVIDER_MODE=fake est interdit en production")
    return True


def _connect(kind: ModelKind, ref: str, settings: Settings) -> Any:
    """Adaptateur réel. ref : « <agrégateur>:<modèle chez lui> »."""
    name, _, model = ref.partition(":")
    aggregator = load_aggregators().get(name)
    if aggregator is None:
        raise unavailable(f"agrégateur {name} inconnu")
    secret = settings.AI_KEYS.get(name)
    key = secret.get_secret_value() if secret else ""
    if not key and needs_key(aggregator):
        raise unavailable(f"clé AI_KEYS__{name.upper()} manquante")
    if path := aggregator.adapters.get(kind.value):
        module, _, class_name = path.partition(":")
        return getattr(import_module(module), class_name)(aggregator, model, key)
    if kind is ModelKind.LLM and aggregator.llm:
        return HttpLLM(aggregator, model, key)
    http = {
        ModelKind.IMAGE: HttpImageProvider,
        ModelKind.IMAGE_EDIT: HttpImageProvider,
        ModelKind.VIDEO_REF: HttpVideoProvider,
        ModelKind.TTS: HttpTTSProvider,
    }.get(kind)
    if http is None or aggregator.jobs is None or model not in aggregator.models:
        raise unavailable(f"{name} : {model} n'est pas décrit")
    return http(aggregator, model, key, webhook_url(aggregator, settings))


def webhook_url(aggregator: Aggregator, settings: Settings) -> str | None:
    """Adresse où l'agrégateur nous prévient ; None s'il faut l'interroger."""
    ready = aggregator.name in settings.AI_WEBHOOK_SECRETS or "webhook" in aggregator.adapters
    if not (settings.API_PUBLIC_URL and ready and (aggregator.webhook or aggregator.adapters)):
        return None
    return f"{settings.API_PUBLIC_URL.rstrip('/')}/api/webhooks/providers/{aggregator.name}"


def needs_key(aggregator: Aggregator) -> bool:
    return bool(aggregator.auth or aggregator.adapters)


def build_provider(kind: ModelKind, provider_ref: str | None, settings: Settings) -> JobProvider:
    """Adaptateur d'un modèle d'images ou de vidéos (voix : get_tts)."""
    if kind not in (*IMAGE_KINDS, ModelKind.VIDEO_REF):
        raise _unavailable()
    if _is_fake(settings):  # marche aussi pour un modèle qui n'est relié à aucun agrégateur
        fake = FakeImageProvider if kind in IMAGE_KINDS else FakeVideoProvider
        return fake(
            provider_ref or "fake",
            delay_s=settings.AI_FAKE_DELAY_S,
            fail_rate=settings.AI_FAKE_FAIL_RATE,
        )
    if provider_ref is None:
        raise _unavailable()
    provider: JobProvider = _connect(kind, provider_ref, settings)
    return provider


def spec_of(provider_ref: str | None) -> ModelSpec:
    """Ce qu'accepte un modèle (images, voix) et comment son prompt les désigne. Modèle relié à
    aucun agrégateur, ou qui a son propre adaptateur : les réglages par défaut."""
    name, _, model = (provider_ref or "").partition(":")
    aggregator = load_aggregators().get(name)
    return (aggregator.models.get(model) if aggregator else None) or ModelSpec()


async def get_provider(
    db: AsyncSession, model_id: uuid.UUID, settings: Settings | None = None
) -> JobProvider:
    """Adaptateur d'un modèle du catalogue, selon son provider_ref."""
    model = await db.get(AiModel, model_id)
    if model is None or not model.is_active:
        raise AppError("model_not_found", "Modèle d’IA introuvable.", 404)
    return build_provider(ModelKind(model.kind), model.provider_ref, settings or get_settings())


def _mismatch() -> AppError:
    return AppError("model_kind_mismatch", "Ce modèle ne convient pas à cette étape.", 422)


async def get_image_provider(
    db: AsyncSession, model_id: uuid.UUID, settings: Settings | None = None
) -> ImageProvider:
    provider = await get_provider(db, model_id, settings)
    if not isinstance(provider, ImageProvider):
        raise _mismatch()
    return provider


async def get_video_provider(
    db: AsyncSession, model_id: uuid.UUID, settings: Settings | None = None
) -> VideoProvider:
    provider = await get_provider(db, model_id, settings)
    if not isinstance(provider, VideoProvider):
        raise _mismatch()
    return provider


def video_provider_of(model: AiModel, settings: Settings | None = None) -> VideoProvider:
    """Adaptateur d'un modèle vidéo déjà chargé."""
    provider = build_provider(ModelKind(model.kind), model.provider_ref, settings or get_settings())
    if not isinstance(provider, VideoProvider):
        raise _mismatch()
    return provider


def image_provider_of(model: AiModel, settings: Settings | None = None) -> ImageProvider:
    """Adaptateur d'un modèle d'images déjà chargé."""
    provider = build_provider(ModelKind(model.kind), model.provider_ref, settings or get_settings())
    if not isinstance(provider, ImageProvider):
        raise _mismatch()
    return provider


async def draw(
    provider: ImageProvider,
    prompt: str,
    refs: Sequence[MediaRef] = (),
    *,
    ratio: str,
    seed: int | None = None,
    timeout_s: float = 300,
) -> tuple[Download, Decimal | None]:
    """Une image, en attendant la fin (tâches de fond seulement) : le fichier et le coût réel
    en dollars (None si le fournisseur ne le donne pas)."""
    job = await provider.generate(prompt, refs, ratio=ratio, n=1, seed=seed)
    if not job.is_done:
        job = await wait(provider, job, timeout_s=timeout_s, every_s=2)
    if job.status is not JobStatus.SUCCEEDED or not job.output_urls:
        raise job.error or ProviderFailed(detail="aucune image produite")
    return await provider.download(job.output_urls[0], MediaKind.IMAGE), job.real_cost


def get_llm(provider_ref: str | None, settings: Settings | None = None) -> LLMProvider:
    """L'IA qui écrit les textes (fiche produit, scripts) : un modèle `llm` du catalogue.

    - AI_PROVIDER_MODE=fake : un faux modèle, sans appel ni coût (tests, développement) ;
    - sinon son provider_ref, par exemple gemini:gemini-2.5-flash. Le fournisseur est décrit par
      aggregators/<fournisseur>.yaml, sa clé est AI_KEYS__<FOURNISSEUR>.
    """
    settings = settings or get_settings()
    if _is_fake(settings):
        return FakeLLM(delay_s=settings.AI_FAKE_DELAY_S, fail_rate=settings.AI_FAKE_FAIL_RATE)
    if provider_ref is None:
        raise unavailable("modèle de texte relié à aucun fournisseur")
    llm: LLMProvider = _connect(ModelKind.LLM, provider_ref, settings)
    return llm


def get_tts(settings: Settings | None = None) -> TTSProvider:
    """La voix (extraits des talents, plans des vidéos), choisie dans .env.

    - AI_PROVIDER_MODE=fake : un son d'exemple, sans appel ni coût ;
    - sinon AI_TTS=<fournisseur>:<modèle>, par exemple elevenlabs:eleven_multilingual_v2. Le
      fournisseur est décrit par aggregators/<fournisseur>.yaml, sa clé est AI_KEYS__<NOM>.
    """
    settings = settings or get_settings()
    if _is_fake(settings):
        return FakeTTSProvider("fake-voice", delay_s=0, fail_rate=settings.AI_FAKE_FAIL_RATE)
    if not settings.AI_TTS:
        raise unavailable("AI_TTS manquant")
    tts: TTSProvider = _connect(ModelKind.TTS, settings.AI_TTS, settings)
    return tts


async def media_refs(storage: StorageBackend, medias: Sequence[Media]) -> list[MediaRef]:
    """URL temporaires de nos fichiers privés, lisibles par le fournisseur."""
    urls = await storage.create_read_urls(
        [media.storage_key for media in medias], expires_in=REF_URL_TTL
    )
    return [MediaRef(urls[media.storage_key]) for media in medias]


async def wait(
    provider: JobProvider, job: ProviderJob, *, timeout_s: float = 900, every_s: float = 3
) -> ProviderJob:
    """Attend la fin (scripts et tâches de fond, jamais une requête HTTP). Une panne passagère du
    fournisseur n'interrompt pas l'attente."""
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            job = await provider.refresh(job)
        except ProviderError as exc:
            if not exc.retryable:
                raise
        if job.is_done:
            return job
        if time.monotonic() >= deadline:
            raise ProviderTimeout(detail=f"toujours en cours après {timeout_s:.0f} s")
        await asyncio.sleep(every_s)


async def save_outputs(
    db: AsyncSession,
    storage: StorageBackend,
    provider: JobProvider,
    job: ProviderJob,
    *,
    workspace_id: uuid.UUID,
    kind: MediaKind,
    created_by: uuid.UUID | None = None,
) -> list[Media]:
    """Copie les fichiers produits dans notre stockage. L'appelant planifie les miniatures
    (enqueue_thumbnail) après le commit."""
    if job.status is not JobStatus.SUCCEEDED:
        raise job.error or ProviderFailed(detail="génération non terminée")
    medias = []
    for url in job.output_urls:
        file = await provider.download(url, kind)
        try:
            media = await save_generated_media(
                db,
                storage,
                workspace_id=workspace_id,
                content=file.content,
                kind=kind,
                mime=file.mime,
                created_by=created_by,
            )
        except UnreadableMediaError as exc:
            raise ProviderFailed(detail="fichier illisible", retryable=False) from exc
        medias.append(media)
    return medias
