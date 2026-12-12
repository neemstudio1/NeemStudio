"""Tâches de fond du module media (Celery)."""

import asyncio
import uuid
from collections.abc import Callable

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.modules.media.service import generate_thumbnail
from app.modules.media.storage import get_storage
from app.workers.celery_app import celery_app


async def _run(media_id: uuid.UUID) -> str | None:
    # Moteur propre à la tâche : elle tourne dans sa propre boucle asyncio (worker ou thread).
    engine = create_async_engine(get_settings().DATABASE_URL, poolclass=NullPool)
    try:
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        return await generate_thumbnail(sessions, get_storage(), media_id)
    finally:
        await engine.dispose()


@celery_app.task(  # type: ignore[untyped-decorator]
    name="media.make_thumbnail",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def make_thumbnail(media_id: str) -> str | None:
    """Miniature WebP 480 px : image réduite, ou image de la vidéo à 1 s."""
    return asyncio.run(_run(uuid.UUID(media_id)))


def enqueue_thumbnail(media_id: uuid.UUID) -> None:
    """Planifie la miniature (à appeler après le commit du média)."""
    make_thumbnail.delay(str(media_id))


ThumbnailQueue = Callable[[uuid.UUID], None]


def get_thumbnail_queue() -> ThumbnailQueue:
    """Dépendance FastAPI : remplaçable dans les tests."""
    return enqueue_thumbnail
