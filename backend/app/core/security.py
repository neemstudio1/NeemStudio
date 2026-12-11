"""Authentification : vérification des jetons Supabase par clés publiques (JWKS)."""

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Annotated, Any

import httpx
import jwt
import structlog
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.core.errors import AppError

logger = structlog.get_logger("app.security")

JWKS_TTL_SECONDS = 3600
# Délai minimal entre deux relectures provoquées par un « kid » inconnu : des jetons
# falsifiés ne doivent pas pouvoir déclencher un appel à Supabase par requête.
JWKS_MIN_REFRESH_SECONDS = 30
CLOCK_LEEWAY_SECONDS = 10


@dataclass(frozen=True, slots=True)
class CurrentUser:
    """Utilisateur authentifié, tel que décrit par son jeton."""

    id: uuid.UUID
    email: str
    # Renseigné par l'utilisateur ou par Google : affichage uniquement, jamais pour des droits.
    metadata: dict[str, Any] = field(default_factory=dict, compare=False)


class JwksCache:
    """Clés publiques Supabase, gardées une heure et relues si une clé inconnue apparaît."""

    def __init__(self) -> None:
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: float | None = None
        self._lock = asyncio.Lock()

    def _age(self) -> float:
        return float("inf") if self._fetched_at is None else time.monotonic() - self._fetched_at

    async def get(self, kid: str) -> jwt.PyJWK | None:
        if kid in self._keys and self._age() < JWKS_TTL_SECONDS:
            return self._keys[kid]
        async with self._lock:
            max_age = JWKS_TTL_SECONDS if kid in self._keys else JWKS_MIN_REFRESH_SECONDS
            if self._age() >= max_age:
                await self._refresh()
        return self._keys.get(kid)

    async def _refresh(self) -> None:
        try:
            document = await fetch_jwks(get_settings().jwks_url)
            keys = jwt.PyJWKSet.from_dict(document).keys
        except (httpx.HTTPError, ValueError, jwt.PyJWTError) as exc:
            logger.error("jwks_unavailable", error=str(exc))
            raise AppError(
                "auth_unavailable", "Authentification momentanément indisponible.", 503
            ) from exc
        self._keys = {key.key_id: key for key in keys if key.key_id}
        self._fetched_at = time.monotonic()


async def fetch_jwks(url: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.get(url)
        response.raise_for_status()
        document: dict[str, Any] = response.json()
        return document


jwks_cache = JwksCache()


def unauthorized(message: str) -> AppError:
    return AppError("unauthorized", message, 401)


async def verify_token(token: str) -> CurrentUser:
    """Vérifie signature, expiration, audience et émetteur ; lève une erreur 401 sinon."""
    settings = get_settings()
    invalid = unauthorized("Session invalide. Reconnectez-vous.")
    try:
        kid = jwt.get_unverified_header(token).get("kid")
    except jwt.PyJWTError as exc:
        raise invalid from exc
    key = await jwks_cache.get(kid) if isinstance(kid, str) else None
    if key is None:
        raise invalid

    try:
        claims = jwt.decode(
            token,
            key,
            algorithms=settings.SUPABASE_JWT_ALGORITHMS,
            audience=settings.SUPABASE_JWT_AUDIENCE,
            issuer=settings.jwt_issuer,
            leeway=CLOCK_LEEWAY_SECONDS,
            options={"require": ["exp", "sub", "aud", "iss"]},
        )
        user_id = uuid.UUID(claims["sub"])
    except jwt.ExpiredSignatureError as exc:
        raise unauthorized("Session expirée. Reconnectez-vous.") from exc
    except (jwt.PyJWTError, ValueError) as exc:
        raise invalid from exc

    email = claims.get("email")
    if not isinstance(email, str) or not email:
        raise invalid
    metadata = claims.get("user_metadata")
    return CurrentUser(
        id=user_id,
        email=email.lower(),
        metadata=metadata if isinstance(metadata, dict) else {},
    )


_bearer = HTTPBearer(auto_error=False, description="Jeton d'accès Supabase")


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    if credentials is None:
        raise unauthorized("Connexion requise.")
    return await verify_token(credentials.credentials)


AuthenticatedUser = Annotated[CurrentUser, Depends(get_current_user)]
