"""États d'un job et transitions permises entre eux."""

from datetime import timedelta
from enum import StrEnum


class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE = (JobStatus.PENDING, JobStatus.RUNNING)

TRANSITIONS: dict[JobStatus, frozenset[JobStatus]] = {
    JobStatus.PENDING: frozenset({JobStatus.RUNNING, JobStatus.CANCELLED}),
    JobStatus.RUNNING: frozenset({JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED}),
    JobStatus.SUCCEEDED: frozenset(),
    JobStatus.FAILED: frozenset({JobStatus.PENDING}),  # bouton Relancer
    JobStatus.CANCELLED: frozenset(),
}

# Attentes avant chaque relance automatique : 1 essai + 3 relances.
RETRY_DELAYS = (timedelta(seconds=30), timedelta(minutes=2), timedelta(minutes=5))
MAX_ATTEMPTS = len(RETRY_DELAYS) + 1
# Résultat prêt et payé, mais pas encore livré par l'agrégateur : le worker retourne le chercher
# seul, d'abord souvent puis toutes les 10 minutes. Le client n'a rien à faire.
SAVE_DELAYS = (
    *(timedelta(seconds=10), timedelta(seconds=30), timedelta(minutes=1)),
    *(timedelta(minutes=2), timedelta(minutes=5), timedelta(minutes=10)),
)
SAVE_MAX = timedelta(hours=24)
# Barre de progression quand il ne reste qu'à recevoir le résultat.
READY_PROGRESS = 90


class EventType(StrEnum):
    """Événements envoyés au navigateur."""

    CREATED = "job.created"
    PROGRESS = "job.progress"
    SUCCEEDED = "job.succeeded"
    FAILED = "job.failed"
    CANCELLED = "job.cancelled"
    RETRIED = "job.retried"
