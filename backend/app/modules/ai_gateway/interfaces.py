"""Ce que le reste de l'application connaît de l'IA : une interface par capacité.

Aucun nom de fournisseur ici. Une génération de média est asynchrone : `generate` renvoie un
ProviderJob, que `refresh` met à jour jusqu'à la fin ; un ProviderJob se suffit à lui-même, il peut
être enregistré puis suivi depuis un autre processus (J10).
"""

import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal, overload

import structlog
from pydantic import BaseModel

from app.modules.ai_gateway.errors import ProviderError
from app.modules.media.rules import MediaKind

logger = structlog.get_logger("app.ai")


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class MediaRef:
    """Fichier fourni au modèle : une URL que le fournisseur peut lire (signée, temporaire)."""

    url: str
    # Durée d'un son, en secondes.
    seconds: float | None = None


@dataclass(frozen=True, slots=True)
class SpokenWord:
    """Un mot d'une voix, ponctuation comprise ; secondes depuis le début du son."""

    text: str
    start_s: float
    end_s: float


@dataclass(frozen=True, slots=True)
class ProviderJob:
    provider: str
    # Identifiant exact du modèle appelé : avec provider_job_id, il suffit à suivre la demande.
    endpoint: str
    provider_job_id: str
    status: JobStatus
    created_at: datetime
    output_urls: tuple[str, ...] = ()
    error: ProviderError | None = None
    # Ce que le fournisseur nous facture, en dollars. None : pas encore connu.
    real_cost: Decimal | None = None
    # Tarif public de la demande, calculé au dépôt.
    planned_cost: Decimal | None = None
    # Voix : quand chaque mot est dit. Vide : le fournisseur ne le dit pas.
    words: tuple[SpokenWord, ...] = ()

    @property
    def is_done(self) -> bool:
        return self.status in (JobStatus.SUCCEEDED, JobStatus.FAILED)


@dataclass(frozen=True, slots=True)
class Download:
    content: bytes
    mime: str | None


def log_call(
    *,
    provider: str,
    model: str,
    status: str,
    duration_s: float,
    real_cost: Decimal | None = None,
    error: BaseException | None = None,
) -> None:
    """Journal d'un appel. Jamais de prompt, d'URL ni d'identifiant de client."""
    fields: dict[str, object] = {
        "provider": provider,
        "model": model,
        "status": status,
        "duration_s": round(duration_s, 2),
        "real_cost_usd": None if real_cost is None else str(real_cost),
    }
    if isinstance(error, ProviderError):
        fields |= {"error": error.code, "retryable": error.retryable, "detail": error.detail}
    elif error is not None:
        fields["error"] = type(error).__name__
    (logger.info if error is None else logger.warning)("ai_call", **fields)


class JobProvider(ABC):
    """Base des fournisseurs de médias : suivi, téléchargement et journal, communs à tous."""

    name: str
    # Délai entre deux vérifications ; plus long si l'agrégateur nous prévient (webhook).
    poll_s: float = 10

    @abstractmethod
    async def _refresh(self, job: ProviderJob) -> ProviderJob: ...

    @abstractmethod
    async def download(self, url: str, kind: MediaKind) -> Download:
        """Lit un fichier de `output_urls`."""

    async def refresh(self, job: ProviderJob) -> ProviderJob:
        """État actuel de la demande. Lève une ProviderError si le fournisseur est injoignable ;
        un échec de la génération elle-même est dans `job.error`."""
        if job.is_done:
            return job
        updated = await self._refresh(job)
        if updated.is_done:
            log_call(
                provider=job.provider,
                model=job.endpoint,
                status=updated.status.value,
                duration_s=(datetime.now(UTC) - job.created_at).total_seconds(),
                real_cost=updated.real_cost,
                error=updated.error,
            )
        return updated

    async def _submit(
        self, endpoint: str, submit: Callable[[], Awaitable[ProviderJob]]
    ) -> ProviderJob:
        """Dépose une demande, et journalise ce qu'il en advient."""
        start = time.perf_counter()
        error: ProviderError | None = None
        job: ProviderJob | None = None
        try:
            job = await submit()
        except ProviderError as exc:
            error = exc
            raise
        finally:
            # Un agrégateur sans file d'attente répond directement par le résultat.
            status = "submitted" if job is None or not job.is_done else job.status.value
            log_call(
                provider=self.name,
                model=endpoint,
                status="rejected" if error else status,
                duration_s=time.perf_counter() - start,
                real_cost=job.real_cost if job else None,
                error=error or (job.error if job else None),
            )
        return job


def failed(job: ProviderJob, error: ProviderError) -> ProviderJob:
    return replace(job, status=JobStatus.FAILED, error=error)


class ImageProvider(JobProvider):
    @abstractmethod
    async def generate(
        self,
        prompt: str,
        refs: Sequence[MediaRef] = (),
        *,
        ratio: str,
        n: int = 1,
        seed: int | None = None,
    ) -> ProviderJob: ...


class VideoProvider(JobProvider):
    """Vidéo à partir d'images de référence, jamais d'une image de départ."""

    @abstractmethod
    async def generate(
        self,
        prompt: str,
        refs: Sequence[MediaRef] = (),
        voice: MediaRef | None = None,
        *,
        duration_s: int,
        ratio: str,
        resolution: str | None = None,
    ) -> ProviderJob:
        """Une seule demande : le prompt, les images et la voix enregistrée, que celui qui parle
        suit des lèvres. `resolution` None : celle par défaut du modèle."""


class TTSProvider(JobProvider):
    """Voix : un texte dit par une voix du fournisseur (extraits des talents, voix des plans)."""

    @abstractmethod
    async def generate(
        self, text: str, voice: str, *, language: str | None = None, speed: float = 1.0
    ) -> ProviderJob: ...


class LipsyncProvider(JobProvider):
    """Synchronisation des lèvres : implémentée en J20."""

    @abstractmethod
    async def generate(self, video: MediaRef, audio: MediaRef) -> ProviderJob: ...


# ── Texte ────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class LLMMessage:
    role: Literal["system", "user", "assistant"]
    content: str
    # Images à regarder, en WebP : envoyées avec la demande, sans adresse à ouvrir.
    images: tuple[bytes, ...] = ()


@dataclass(frozen=True, slots=True)
class LLMResult[T]:
    output: T
    model: str
    real_cost: Decimal | None


class LLMProvider(ABC):
    name: str

    @overload
    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: None = None,
        *,
        temperature: float | None = None,
        max_tokens: int = 16_000,
    ) -> LLMResult[str]: ...

    @overload
    async def complete[M: BaseModel](
        self,
        messages: Sequence[LLMMessage],
        schema: type[M],
        *,
        temperature: float | None = None,
        max_tokens: int = 16_000,
    ) -> LLMResult[M]: ...

    @abstractmethod
    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: type[BaseModel] | None = None,
        *,
        temperature: float | None = None,
        max_tokens: int = 16_000,
    ) -> LLMResult[str] | LLMResult[BaseModel]:
        """Texte, ou objet validé par `schema`. `temperature` est une indication : un modèle qui
        ne la gère pas l'ignore."""
