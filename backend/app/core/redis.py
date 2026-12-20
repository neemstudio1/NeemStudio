"""Accès à Redis (événements en direct, verrous). Celery a sa propre connexion."""

from redis.asyncio import Redis

from app.core.config import get_settings


def connect() -> "Redis":
    """Client neuf, à utiliser avec `async with` : il appartient à la boucle asyncio courante."""
    return Redis.from_url(get_settings().REDIS_URL, decode_responses=True, socket_connect_timeout=3)
