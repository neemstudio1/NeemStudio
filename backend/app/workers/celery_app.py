"""Application Celery (broker et backend : Redis).

Lancer : celery -A app.workers.celery_app worker --loglevel=info
Chaque module déclare ses tâches dans app/modules/<module>/tasks.py et l'ajoute à TASK_MODULES.
"""

from typing import Any

from celery import Celery
from celery.signals import setup_logging

from app.core.config import get_settings
from app.core.logging import configure_logging

TASK_MODULES: list[str] = ["app.modules.media.tasks", "app.modules.jobs.tasks"]

settings = get_settings()

celery_app = Celery(
    "neem",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=TASK_MODULES,
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    worker_concurrency=settings.WORKER_CONCURRENCY,
    # Une tâche n'est retirée de Redis qu'une fois finie, et un worker n'en réserve qu'une à la
    # fois : un redémarrage n'en perd pas.
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    # Sans Redis (développement) : la tâche s'exécute sur place, dans le processus appelant.
    task_always_eager=settings.CELERY_TASK_ALWAYS_EAGER,
    task_eager_propagates=True,
)


@setup_logging.connect  # type: ignore[untyped-decorator]
def _logging(**_: Any) -> None:
    """Mêmes logs structurés que l'API, à la place de ceux de Celery."""
    configure_logging(settings.LOG_LEVEL, json_logs=settings.ENV != "local")
