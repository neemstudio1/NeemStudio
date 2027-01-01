"""Moteur de workflow : règles d'ouverture, de validation et de retour en arrière.

Fonctions sans accès à la base : le service charge les étapes (triées par position), les passe
ici, puis enregistre.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from app.core.errors import AppError
from app.modules.catalog.models import AiModel
from app.modules.catalog.rules import PROJECT_STEPS, ProjectStep
from app.modules.projects.models import Project, ProjectStepRow
from app.modules.projects.rules import ProjectStatus, StepStatus

Steps = Sequence[ProjectStepRow]
# Clés de project_steps.data écrites par le serveur seulement : derniers modèles choisis, lieux
# proposés pour les décors, phrase de taille du produit.
SERVER_DATA = ("models", "places", "size", "outfits", "worn")


def find(steps: Steps, step: ProjectStep) -> ProjectStepRow:
    for row in steps:
        if row.step == step:
            return row
    raise AppError("step_not_found", "Cette étape n’existe pas dans ce projet.", 404)


def is_open(steps: Steps, row: ProjectStepRow) -> bool:
    """Une étape s'ouvre quand toutes les précédentes sont validées."""
    return all(s.status == StepStatus.DONE for s in steps if s.position < row.position)


def ensure_open(steps: Steps, row: ProjectStepRow) -> None:
    if not is_open(steps, row):
        blocking = next(s for s in steps if s.status != StepStatus.DONE)
        label = PROJECT_STEPS[ProjectStep(blocking.step)].label
        raise AppError("step_locked", f"Validez d’abord l’étape « {label} ».", 409)


def can_validate(step: ProjectStep, project: Project, data: dict[str, Any]) -> bool:
    """Les conditions de l'étape sont-elles remplies ? Chaque étape ajoutera sa règle (J12+)."""
    return True


def validate(
    project: Project, steps: Steps, step: ProjectStep, by: uuid.UUID | None, at: datetime
) -> bool:
    """Valide l'étape et avance à la suivante. Renvoie False si elle l'était déjà. `by` None :
    validée par l'application (Génération)."""
    row = find(steps, step)
    if row.status == StepStatus.DONE:
        return False
    ensure_open(steps, row)
    if not can_validate(step, project, row.data):
        raise AppError("step_incomplete", "Complétez cette étape avant de la valider.", 422)
    row.status, row.validated_at, row.validated_by = StepStatus.DONE, at, by
    following = next((s for s in steps if s.position > row.position), None)
    project.current_step = ProjectStep((following or row).step)
    project.status = status_of(steps)
    return True


def reopen(project: Project, steps: Steps, step: ProjectStep) -> bool:
    """Rouvre une étape validée : elle et toutes les suivantes repassent en « todo ».

    Les saisies sont gardées. Renvoie False si l'étape n'était pas validée (rien à faire).
    """
    row = find(steps, step)
    if row.status != StepStatus.DONE:
        return False
    if project.status == ProjectStatus.GENERATING:
        raise AppError(
            "generation_running", "Des vidéos sont en cours : attendez qu’elles soient prêtes.", 409
        )
    for other in steps:
        if other.position >= row.position and other.status == StepStatus.DONE:
            other.status, other.validated_at, other.validated_by = StepStatus.TODO, None, None
    project.current_step = step
    project.status = ProjectStatus.IN_PROGRESS
    return True


def can_change_quality(project: Project, steps: Steps) -> bool:
    """La qualité se choisit jusqu'au lancement de la génération des plans."""
    generated = any(s.step == ProjectStep.GEN and s.status == StepStatus.DONE for s in steps)
    return project.status != ProjectStatus.GENERATING and not generated


def remember_model(row: ProjectStepRow, model: AiModel) -> None:
    """L'étape retient le dernier modèle choisi pour chaque usage : data["models"][<usage>]."""
    row.data = {**row.data, "models": {**row.data.get("models", {}), model.kind: str(model.id)}}


def status_of(steps: Steps) -> ProjectStatus:
    """Statut déduit des étapes (hors génération, export et archivage)."""
    if all(s.status == StepStatus.DONE for s in steps):
        return ProjectStatus.READY
    if any(s.status == StepStatus.DONE or s.data for s in steps):
        return ProjectStatus.IN_PROGRESS
    return ProjectStatus.DRAFT


def progress(done: int, total: int) -> int:
    return round(100 * done / total) if total else 0
