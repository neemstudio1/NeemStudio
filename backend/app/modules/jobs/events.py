"""Événements en direct : le worker et l'API publient dans Redis, le navigateur lit par SSE."""

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator

import structlog
from pydantic import BaseModel
from redis.asyncio import Redis
from redis.asyncio.client import PubSub
from redis.exceptions import RedisError

from app.core.errors import AppError
from app.core.redis import connect
from app.modules.jobs.rules import EventType
from app.modules.jobs.schemas import JobOut

logger = structlog.get_logger("app.jobs")

PING_S = 15.0
# Le navigateur se reconnecte ensuite : son jeton et son accès à l'espace sont revérifiés.
MAX_STREAM_S = 300.0
# Solde changé hors d'un job (crédits offerts…). Après un job.*, le navigateur relit le solde.
CREDITS_UPDATED = "credits.updated"


def channel(workspace_id: uuid.UUID) -> str:
    return f"ws:{workspace_id}"


async def publish(event: EventType, job: JobOut, redis: Redis | None = None) -> None:
    """À appeler après le commit. Sans Redis, l'écran se met à jour en relisant l'API."""
    await send(job.workspace_id, event.value, job, redis)


async def send(
    workspace_id: uuid.UUID, event: str, data: BaseModel, redis: Redis | None = None
) -> None:
    """Envoie un événement aux écrans ouverts sur cet espace. À appeler après le commit."""
    message = json.dumps({"type": event, "data": data.model_dump(mode="json")})
    try:
        if redis is not None:
            await redis.publish(channel(workspace_id), message)
        else:
            async with connect() as client:
                await client.publish(channel(workspace_id), message)
    except RedisError as exc:
        logger.warning("event_not_published", type=event, error=type(exc).__name__)


async def subscribe(workspace_id: uuid.UUID) -> AsyncIterator[str]:
    """Flux SSE d'un espace, et de lui seul."""
    redis = connect()
    pubsub = redis.pubsub(ignore_subscribe_messages=True)
    try:
        await pubsub.subscribe(channel(workspace_id))
    except RedisError as exc:
        await redis.aclose()
        raise AppError("events_unavailable", "Le suivi en direct est indisponible.", 503) from exc
    return _stream(redis, pubsub)


async def _stream(redis: Redis, pubsub: PubSub) -> AsyncIterator[str]:
    try:
        # Abonnement actif : le navigateur relit les jobs, rien ne peut lui échapper ensuite.
        yield _sse("ready", "{}")
        end = time.monotonic() + MAX_STREAM_S
        while time.monotonic() < end:
            message = await pubsub.get_message(timeout=PING_S)
            if message is None:
                yield ": ping\n\n"  # garde la connexion ouverte à travers les proxys
                continue
            event = json.loads(message["data"])
            yield _sse(event["type"], json.dumps(event["data"]))
    except RedisError as exc:
        logger.warning("event_stream_lost", error=type(exc).__name__)
    finally:
        # La connexion peut être annulée à tout moment : la fermeture doit aller au bout.
        await asyncio.shield(_close(redis, pubsub))


async def _close(redis: Redis, pubsub: PubSub) -> None:
    await pubsub.aclose()
    await redis.aclose()


def _sse(event: str, data: str) -> str:
    return f"event: {event}\ndata: {data}\n\n"
