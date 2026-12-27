"""Échanges de l'étape Script avec l'écran."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.modules.catalog.rules import ScriptKind
from app.modules.creative.rules import (
    BEAT_KEY_MAX,
    DIRECTION_MAX,
    MAX_BEATS,
    NAME_MAX,
    ROLE_MAX,
    TEXT_MAX,
    ScriptSource,
)
from app.modules.jobs.schemas import JobOut

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX)]
BeatKey = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=BEAT_KEY_MAX)
]
# Une réplique vide est permise pendant l'écriture ; l'étape ne se valide pas tant qu'il en reste.
BeatText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=TEXT_MAX)]
Direction = Annotated[str, StringConstraints(strip_whitespace=True, max_length=DIRECTION_MAX)]


class BeatOut(BaseModel):
    id: uuid.UUID
    position: int
    key: str
    # Clé d'un rôle du Studio ; null : voix off.
    speaker_role: str | None
    text: str
    direction: str | None
    # Début estimé (mots / 2,6), en secondes.
    start_s: float
    words: int


class ScriptOut(BaseModel):
    id: uuid.UUID
    version_no: int
    name: str
    summary: str | None
    kind: ScriptKind
    source: ScriptSource
    is_selected: bool
    prompt_version: str | None
    beats: list[BeatOut]
    # Durée estimée (mots / 2,6), en secondes.
    duration_s: float
    too_long: bool
    hook_too_long: bool
    updated_at: datetime


class RoleOut(BaseModel):
    key: str
    label: str


class ScriptStepOut(BaseModel):
    """Tout ce qu'affiche l'étape Script."""

    kind: ScriptKind
    kind_label: str
    target_duration_s: int
    # Interlocuteurs possibles d'une réplique (hors voix off).
    roles: list[RoleOut]
    versions: list[ScriptOut]
    # Les 4 phrases d'ouverture proposées, communes aux versions (project_steps.data).
    hooks: list[str]
    # Encadré « À savoir » : ce que le script n'utilise pas, et pourquoi.
    notes: list[str]
    # Génération en cours ou dernière génération.
    job: JobOut | None


class BeatIn(BaseModel):
    # Absent : nouvelle réplique.
    id: uuid.UUID | None = None
    key: BeatKey
    speaker_role: Annotated[str, StringConstraints(max_length=ROLE_MAX)] | None = None
    text: BeatText
    direction: Direction | None = None


class ScriptUpdate(BaseModel):
    """Répliques de la version, dans l'ordre : remplace la liste entière."""

    name: Name | None = None
    beats: list[BeatIn] = Field(min_length=1, max_length=MAX_BEATS)


class GenerateIn(BaseModel):
    # Les versions existantes seront remplacées : l'écran demande confirmation.
    replace: bool = False
    # Modèle de texte choisi ; absent : celui proposé d'office.
    model_id: uuid.UUID | None = None
