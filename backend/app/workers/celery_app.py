"""Application Celery (broker et backend : Redis).

Lancer : celery -A app.workers.celery_app worker --loglevel=info
Chaque module déclare ses tâches dans app/modules/<module>/tasks.py et l'ajoute à TASK_MODULES.
"""

from celery import Celery

from app.core.config import get_settings

TASK_MODULES: list[str] = ["app.modules.media.tasks"]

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
    # Sans Redis (développement) : la tâche s'exécute sur place, dans le processus appelant.
    task_always_eager=settings.CELERY_TASK_ALWAYS_EAGER,
    task_eager_propagates=True,
)
