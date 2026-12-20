"""Point d'entrée de la passerelle : ce que les autres modules appellent.

provider = await get_video_provider(db, model_id)
job = await provider.generate(prompt, image, duration_s=5, ratio="9:16")
job = await provider.refresh(job)  # jusqu'à job.is_done
medias = await save_outputs(db, storage, provider, job, workspace_id=..., kind=...)
"""

import asyncio
import time
import uuid
from collections.abc import Sequence
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.modules.ai_gateway.anthropic_llm import AnthropicLLM
from app.modules.ai_gateway.errors import ProviderError, ProviderFailed, ProviderTimeout
from app.modules.ai_gateway.fake import FakeImageProvider, FakeLLM, FakeVideoProvider
from app.modules.ai_gateway.fal import FalClient, FalImageProvider, FalVideoProvider
from app.modules.ai_gateway.interfaces import (
    ImageProvider,
    JobProvider,
    JobStatus,
    LLMProvider,
    MediaRef,
    ProviderJob,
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


def _missing_key(name: str) -> ProviderError:
    return ProviderFailed(
        "Le service d’IA est momentanément indisponible.",
        code="provider_unavailable",
        retryable=False,
        detail=f"{name} manquante",
    )


def _unavailable() -> AppError:
    return AppError("model_unavailable", "Ce modèle n’est pas encore disponible.", 409)


def _is_fake(settings: Settings) -> bool:
    if settings.AI_PROVIDER_MODE != "fake":
        return False
    if settings.is_production:  # sinon des clients paieraient des images d'exemple
        raise RuntimeError("AI_PROVIDER_MODE=fake est interdit en production")
    return True


@lru_cache
def _fal_client(api_key: str) -> FalClient:
    return FalClient(api_key)


def build_provider(kind: ModelKind, provider_ref: str | None, settings: Settings) -> JobProvider:
    """Adaptateur d'un modèle. provider_ref : « <agrégateur>:<identifiant exact chez lui> »."""
    if provider_ref is None or kind not in (ModelKind.IMAGE, ModelKind.VIDEO):
        raise _unavailable()  # voix : J19, synchronisation des lèvres : J20
    aggregator, _, endpoint = provider_ref.partition(":")
    if _is_fake(settings):
        fake = FakeImageProvider if kind is ModelKind.IMAGE else FakeVideoProvider
        return fake(
            endpoint, delay_s=settings.AI_FAKE_DELAY_S, fail_rate=settings.AI_FAKE_FAIL_RATE
        )
    if aggregator != "fal":
        raise _unavailable()
    api_key = settings.FAL_KEY.get_secret_value()
    if not api_key:
        raise _missing_key("FAL_KEY")
    real = FalImageProvider if kind is ModelKind.IMAGE else FalVideoProvider
    return real(_fal_client(api_key), endpoint, settings.FAL_WEBHOOK_URL or None)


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


def get_llm(settings: Settings | None = None) -> LLMProvider:
    settings = settings or get_settings()
    if _is_fake(settings):
        return FakeLLM(delay_s=settings.AI_FAKE_DELAY_S, fail_rate=settings.AI_FAKE_FAIL_RATE)
    api_key = settings.ANTHROPIC_API_KEY.get_secret_value()
    if not api_key:
        raise _missing_key("ANTHROPIC_API_KEY")
    return AnthropicLLM(api_key, settings.ANTHROPIC_MODEL)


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
            raise ProviderFailed(detail="fichier illisible") from exc
        medias.append(media)
    return medias
