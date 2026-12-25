import json
import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.modules.catalog.rules import ProjectStep
from app.modules.products.rules import Goal
from app.modules.projects.rules import ProjectRatio, ProjectStatus, StepStatus

MAX_STEP_DATA = 500_000  # caractères de JSON par étape

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


def _check_data(data: dict[str, Any]) -> dict[str, Any]:
    try:
        encoded = json.dumps(data, allow_nan=False, ensure_ascii=False)
        encoded.encode("utf-8")
    except ValueError:
        raise ValueError("données illisibles") from None
    if len(encoded) > MAX_STEP_DATA:
        raise ValueError("données trop volumineuses")
    # PostgreSQL refuse le caractère nul dans un jsonb.
    if "\\u0000" in encoded:
        raise ValueError("caractère interdit")
    return data


class ProjectCreate(BaseModel):
    studio_id: uuid.UUID
    # Absent : « Nouveau projet · <Studio> ».
    name: Name | None = None


Setting = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]

# Cible & format, rangés dans projects.settings (étape Produit).
SETTINGS = ("market", "language", "audience", "offer", "goal")


class ProjectUpdate(BaseModel):
    """Seuls les champs envoyés sont modifiés ; null vide un champ facultatif."""

    name: Name | None = None
    ratio: ProjectRatio | None = None
    target_duration_s: int | None = Field(default=None, gt=0, le=3600)
    # Produit présenté (étape Produit) ; null : aucun.
    product_id: uuid.UUID | None = None
    market: Setting | None = None
    language: Setting | None = None
    audience: Setting | None = None
    offer: Setting | None = None
    goal: Goal | None = None


class StepDataIn(BaseModel):
    data: Annotated[dict[str, Any], AfterValidator(_check_data)]


class StudioRef(BaseModel):
    id: uuid.UUID
    name: str
    image_url: str | None


class ProjectSummary(BaseModel):
    id: uuid.UUID
    name: str
    status: ProjectStatus
    studio: StudioRef
    current_step: ProjectStep
    current_step_label: str
    progress: int
    version: int
    cover_url: str | None
    created_at: datetime
    updated_at: datetime


class WorkspaceRef(BaseModel):
    id: uuid.UUID
    name: str
    kind: str


class RecentProject(ProjectSummary):
    """Un projet en cours, avec l'espace où il se trouve (section « Reprendre »)."""

    workspace: WorkspaceRef


class ProjectPage(BaseModel):
    items: list[ProjectSummary]
    total: int


class ProjectStepOut(BaseModel):
    key: ProjectStep
    label: str
    description: str
    status: StepStatus
    # Vrai si toutes les étapes précédentes sont validées.
    is_open: bool
    data: dict[str, Any]
    validated_at: datetime | None
    updated_at: datetime


class ProjectOut(ProjectSummary):
    ratio: ProjectRatio
    target_duration_s: int | None
    product_id: uuid.UUID | None
    # Cible & format : market, language, audience, offer, goal.
    settings: dict[str, Any]
    steps: list[ProjectStepOut]


class StepSaved(BaseModel):
    updated_at: datetime
