"""Comptes côté Supabase Auth, avec la clé secrète (serveur uniquement)."""

import uuid

import httpx
import structlog

from app.core.config import get_settings
from app.core.errors import AppError

logger = structlog.get_logger("app.supabase_auth")


async def _call(method: str, user_id: uuid.UUID) -> httpx.Response:
    settings = get_settings()
    key = settings.SUPABASE_SECRET_KEY.get_secret_value()
    async with httpx.AsyncClient(timeout=10) as client:
        return await client.request(
            method,
            f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users/{user_id}",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
        )


def _configured() -> bool:
    settings = get_settings()
    return bool(settings.SUPABASE_URL and settings.SUPABASE_SECRET_KEY.get_secret_value())


async def auth_user_exists(user_id: uuid.UUID) -> bool:
    """False seulement si Supabase affirme que le compte n'existe pas.

    En cas de panne, on répond True : une inscription ne doit pas échouer pour cela.
    """
    if not _configured():
        return True
    try:
        response = await _call("GET", user_id)
    except httpx.HTTPError as exc:
        logger.warning("auth_user_check_failed", error=repr(exc))
        return True
    return response.status_code != 404


async def delete_auth_user(user_id: uuid.UUID) -> None:
    """Supprime le compte de connexion ; sans effet s'il n'existe déjà plus."""
    failed = AppError("account_not_deleted", "Le compte n'a pas pu être supprimé. Réessayez.", 502)
    if not _configured():
        logger.error("supabase_auth_not_configured")
        raise failed
    try:
        response = await _call("DELETE", user_id)
    except httpx.HTTPError as exc:
        logger.error("auth_user_not_deleted", error=repr(exc))
        raise failed from exc
    if response.is_error and response.status_code != 404:
        logger.error("auth_user_not_deleted", status=response.status_code)
        raise failed
