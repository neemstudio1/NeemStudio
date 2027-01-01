"""Ce que sait faire le worker : un « handler » par type de job.

Un module déclare les siens dans app/modules/<module>/handlers.py, chargé automatiquement :

    async def draw(run: JobRun) -> Submission:
        return Submission(provider, lambda: provider.generate(...))

    register("shot.image", JobHandler("Image du plan", draw, finish=save_as(MediaKind.IMAGE)))
"""

import importlib
import pkgutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.ai_gateway.interfaces import JobProvider, ProviderJob
from app.modules.jobs.models import Job

if TYPE_CHECKING:
    from app.modules.jobs.runner import JobRun

Output = dict[str, Any]


type Changed = Callable[[AsyncSession, Job], Awaitable[None]]
type Finish = Callable[[JobRun, AsyncSession, JobProvider, ProviderJob], Awaitable[Output]]


@dataclass(frozen=True, slots=True)
class Submission:
    """Demande à déposer chez un agrégateur. Le moteur la dépose puis la suit sans occuper le
    worker. Le job doit avoir un `model_id`."""

    provider: JobProvider
    generate: Callable[[], Awaitable[ProviderJob]]


@dataclass(frozen=True, slots=True)
class JobHandler:
    # Titre par défaut à l'écran ; un job peut en donner un autre dans input["title"].
    label: str
    # Fait le travail et renvoie `output`, ou renvoie une demande à suivre. Peut être relancé
    # depuis le début (panne passagère, redémarrage du worker).
    run: "Callable[[JobRun], Awaitable[Output | Submission]]"
    # Après une Submission réussie : enregistre le résultat, dans la transaction qui termine le
    # job, et renvoie `output`.
    finish: "Finish | None" = None
    # Délai maximal d'un essai ; dépassé, le job échoue.
    timeout_s: float = 900
    # Utilise FFmpeg : FFMPEG_CONCURRENCY à la fois, tous workers confondus.
    ffmpeg: bool = False
    # Nombre de jobs de ce type en cours à la fois dans un même projet ; les autres attendent.
    per_project: int | None = None
    # Appelé à chaque changement d'état du job, dans la même transaction : ce qui dépend de lui
    # (statut du projet…) suit toujours.
    changed: "Changed | None" = None


JOB_HANDLERS: dict[str, JobHandler] = {}


def register(kind: str, handler: JobHandler) -> None:
    if kind in JOB_HANDLERS:
        raise ValueError(f"type de job déjà déclaré : {kind}")
    JOB_HANDLERS[kind] = handler


def load_handlers() -> None:
    """Importe app/modules/*/handlers.py. Appelé au démarrage de l'API et du worker."""
    import app.modules

    for module in pkgutil.iter_modules(app.modules.__path__):
        name = f"app.modules.{module.name}.handlers"
        try:
            importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name != name:
                raise
