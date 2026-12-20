"""Adaptateur fal.ai (agrégateur retenu : docs/decisions/001-agregateur-ia.md).

File d'attente de fal : dépôt (POST), état (GET …/status), résultat (GET). Le résultat n'est gardé
qu'une heure au plus : récupérer les fichiers dès la fin.
"""

import base64
import hashlib
import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from app.core.errors import AppError
from app.modules.ai_gateway.errors import (
    ProviderError,
    ProviderFailed,
    ProviderInvalidInput,
    ProviderRateLimited,
    ProviderTimeout,
)
from app.modules.ai_gateway.fal_models import IMAGE_MODELS, VIDEO_MODELS
from app.modules.ai_gateway.interfaces import (
    Download,
    ImageProvider,
    JobProvider,
    JobStatus,
    MediaRef,
    ProviderJob,
    VideoProvider,
    failed,
    logger,
)
from app.modules.media.rules import MediaKind
from app.modules.media.service import download_file

QUEUE_URL = "https://queue.fal.run"
PRICING_URL = "https://api.fal.ai/v1/models/pricing"
JWKS_URL = "https://rest.fal.ai/.well-known/jwks.json"

# Les fichiers restent 7 jours chez fal, le temps de les reprendre en cas de panne chez nous.
OUTPUT_LIFETIME_S = 7 * 24 * 3600
PRICE_TTL_S = 3600
WEBHOOK_TOLERANCE_S = 300
WEBHOOK_KEYS_TTL_S = 3600

_TIMEOUT_TYPES = {"generation_timeout", "request_timeout", "startup_timeout"}


# ── Erreurs ──────────────────────────────────────────────────────────────────


def _error_types(response: httpx.Response) -> list[str]:
    """Types d'erreur annoncés par fal. Jamais les messages : ils peuvent reprendre le prompt."""
    types = [response.headers.get("x-fal-error-type")]
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        types.append(body.get("error_type"))
        if isinstance(body.get("detail"), list):
            types += [item.get("type") for item in body["detail"] if isinstance(item, dict)]
    return list(dict.fromkeys(kind for kind in types if isinstance(kind, str) and kind))


def translate(status: int, types: Sequence[str], needs_retry: str | None = None) -> ProviderError:
    """Réponse d'erreur de fal → erreur interne."""
    detail = f"HTTP {status} {' '.join(types)}".strip()
    retryable = {"1": True, "true": True, "0": False, "false": False}.get(
        (needs_retry or "").lower()
    )
    if status == 429:
        return ProviderRateLimited(detail=detail)
    if "content_policy_violation" in types:
        return ProviderInvalidInput(
            "Le contenu demandé a été refusé par le modèle d’IA. Modifiez le texte ou l’image.",
            code="provider_content_refused",
            detail=detail,
        )
    if status in (408, 504) or _TIMEOUT_TYPES.intersection(types):
        return ProviderTimeout(retryable=retryable, detail=detail)
    if status in (401, 402, 403):  # clé refusée ou solde épuisé : à corriger par nous
        return ProviderFailed(
            "Le service d’IA est momentanément indisponible.",
            code="provider_unavailable",
            retryable=False,
            detail=detail,
        )
    if status in (400, 404, 405, 413, 422):
        return ProviderInvalidInput(detail=detail)
    return ProviderFailed(retryable=retryable, detail=detail)


def _from_response(response: httpx.Response) -> ProviderError:
    return translate(
        response.status_code, _error_types(response), response.headers.get("x-fal-needs-retry")
    )


# ── Client HTTP ──────────────────────────────────────────────────────────────


class FalClient:
    def __init__(self, api_key: str) -> None:
        self._headers = {"Authorization": f"Key {api_key}"}
        self._prices: dict[str, tuple[float, Decimal]] = {}

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            async with httpx.AsyncClient(headers=self._headers, timeout=30) as client:
                return await client.request(method, url, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ProviderFailed(detail=type(exc).__name__) from exc
        except httpx.TransportError as exc:
            # Dépôt sans réponse : fal l'a peut-être accepté. Le refaire pourrait payer deux fois.
            error = ProviderTimeout if isinstance(exc, httpx.TimeoutException) else ProviderFailed
            raise error(retryable=method != "POST", detail=type(exc).__name__) from exc

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise ProviderFailed(detail="réponse illisible")
        return body

    async def submit(
        self, endpoint: str, payload: dict[str, Any], webhook_url: str | None = None
    ) -> str:
        response = await self._send(
            "POST",
            f"{QUEUE_URL}/{endpoint}",
            json=payload,
            params={"fal_webhook": webhook_url} if webhook_url else None,
            headers={
                "X-Fal-Object-Lifecycle-Preference": json.dumps(
                    {"expiration_duration_seconds": OUTPUT_LIFETIME_S}
                )
            },
        )
        if response.is_error:
            raise _from_response(response)
        try:
            return str(self._json(response)["request_id"])
        except (KeyError, ProviderFailed):  # acceptée, mais insuivable : ne pas la refaire
            raise ProviderFailed(retryable=False, detail="request_id absent") from None

    async def refresh(self, job: ProviderJob) -> ProviderJob:
        # Le suivi s'adresse à l'application (deux premiers segments), pas au modèle complet.
        app = "/".join(job.endpoint.split("/")[:2])
        url = f"{QUEUE_URL}/{app}/requests/{job.provider_job_id}"
        response = await self._send("GET", f"{url}/status")
        if response.status_code == 404:
            return failed(job, ProviderFailed(retryable=False, detail="demande inconnue"))
        if response.is_error:
            raise _from_response(response)
        status = self._json(response).get("status")
        if status == "IN_QUEUE":
            return replace(job, status=JobStatus.QUEUED)
        if status == "IN_PROGRESS":
            return replace(job, status=JobStatus.RUNNING)
        if status != "COMPLETED":
            raise ProviderFailed(detail="état inconnu")

        result = await self._send("GET", url)
        if result.is_error:
            error = _from_response(result)
            # Sans type d'erreur, c'est la file qui répond mal, pas le modèle : à relire plus tard.
            if result.status_code in (401, 403, 429) or (
                result.status_code >= 500 and not _error_types(result)
            ):
                raise error
            return failed(job, error)
        urls = _output_urls(self._json(result))
        if not urls:
            return failed(job, ProviderFailed(detail="aucun fichier produit"))
        return replace(
            job,
            status=JobStatus.SUCCEEDED,
            output_urls=urls,
            real_cost=await self._cost(job.endpoint, result.headers.get("x-fal-billable-units")),
        )

    async def _cost(self, endpoint: str, units: str | None) -> Decimal | None:
        """Unités facturées x prix unitaire de notre compte. Une génération réussie n'échoue
        jamais parce que son coût est introuvable."""
        if not units:
            logger.warning("ai_cost_unknown", model=endpoint, reason="unités absentes")
            return None
        try:
            return Decimal(units) * await self._unit_price(endpoint)
        except (ProviderError, ArithmeticError, KeyError, TypeError) as exc:
            logger.warning("ai_cost_unknown", model=endpoint, reason=type(exc).__name__)
            return None

    async def _unit_price(self, endpoint: str) -> Decimal:
        cached = self._prices.get(endpoint)
        if cached and time.monotonic() - cached[0] < PRICE_TTL_S:
            return cached[1]
        response = await self._send("GET", PRICING_URL, params={"endpoint_id": endpoint})
        if response.is_error:
            raise _from_response(response)
        prices = {
            item["endpoint_id"]: Decimal(str(item["unit_price"]))
            for item in self._json(response)["prices"]
            if item["currency"] == "USD"
        }
        self._prices[endpoint] = (time.monotonic(), prices[endpoint])
        return prices[endpoint]


def _output_urls(result: dict[str, Any]) -> tuple[str, ...]:
    files = result.get("images") or [result.get("video") or result.get("audio")]
    return tuple(file["url"] for file in files if isinstance(file, dict) and file.get("url"))


# ── Fournisseurs ─────────────────────────────────────────────────────────────


class FalProvider(JobProvider):
    name = "fal"

    def __init__(self, client: FalClient, endpoint: str, webhook_url: str | None = None) -> None:
        self.client = client
        self.endpoint = endpoint
        self.webhook_url = webhook_url

    async def _refresh(self, job: ProviderJob) -> ProviderJob:
        return await self.client.refresh(job)

    async def _send(self, endpoint: str, payload: dict[str, Any]) -> ProviderJob:
        return await self._submit(
            endpoint, lambda: self.client.submit(endpoint, payload, self.webhook_url)
        )

    async def download(self, url: str, kind: MediaKind) -> Download:
        try:
            content, mime = await download_file(url)
        except (httpx.HTTPError, AppError) as exc:
            raise ProviderFailed(detail=f"téléchargement : {type(exc).__name__}") from exc
        return Download(content, mime)


class FalImageProvider(FalProvider, ImageProvider):
    async def generate(
        self,
        prompt: str,
        refs: Sequence[MediaRef] = (),
        *,
        ratio: str,
        n: int = 1,
        seed: int | None = None,
    ) -> ProviderJob:
        urls = [ref.url for ref in refs]
        model = IMAGE_MODELS[self.endpoint]
        return await self._send(*model.build(self.endpoint, prompt, urls, ratio, n, seed))


class FalVideoProvider(FalProvider, VideoProvider):
    async def generate(
        self,
        prompt: str,
        start_image: MediaRef,
        end_image: MediaRef | None = None,
        *,
        duration_s: int,
        ratio: str,
        resolution: str | None = None,
        audio: bool = False,
    ) -> ProviderJob:
        model = VIDEO_MODELS[self.endpoint]
        endpoint, payload = model.build(
            self.endpoint,
            prompt,
            start_image.url,
            end_image.url if end_image else None,
            duration_s,
            ratio,
            resolution,
            audio,
        )
        return await self._send(endpoint, payload)


# ── Webhook ──────────────────────────────────────────────────────────────────


class FalWebhook:
    """Vérifie qu'une notification vient bien de fal (signature ED25519).

    La route qui la reçoit arrive avec la table des tâches (J10) : elle relira l'état avec
    `refresh`, sans se fier au contenu reçu.
    """

    def __init__(self) -> None:
        self._keys: list[Ed25519PublicKey] = []
        self._fetched_at = 0.0

    async def _public_keys(self) -> list[Ed25519PublicKey]:
        if not self._keys or time.monotonic() - self._fetched_at > WEBHOOK_KEYS_TTL_S:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.get(JWKS_URL)
            response.raise_for_status()
            self._keys = [
                Ed25519PublicKey.from_public_bytes(base64.urlsafe_b64decode(key["x"] + "=="))
                for key in response.json()["keys"]
            ]
            self._fetched_at = time.monotonic()
        return self._keys

    async def verify(self, headers: Mapping[str, str], body: bytes) -> str:
        """Renvoie l'identifiant de la demande ; lève une AppError 401 si la signature est fausse.
        `headers` : insensible à la casse (Request.headers)."""
        invalid = AppError("invalid_signature", "Signature invalide.", 401)
        try:
            request_id = headers["x-fal-webhook-request-id"]
            user_id = headers["x-fal-webhook-user-id"]
            timestamp = headers["x-fal-webhook-timestamp"]
            signature = bytes.fromhex(headers["x-fal-webhook-signature"])
            age = abs(time.time() - int(timestamp))
        except (KeyError, ValueError):
            raise invalid from None
        if age > WEBHOOK_TOLERANCE_S:
            raise invalid
        digest = hashlib.sha256(body).hexdigest()
        message = "\n".join((request_id, user_id, timestamp, digest)).encode()
        for key in await self._public_keys():
            try:
                key.verify(signature, message)
            except InvalidSignature:
                continue
            return request_id
        raise invalid
