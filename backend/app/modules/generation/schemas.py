"""Échanges de l'étape Génération avec l'écran. Jamais nos prompts ni nos coûts en dollars."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel

from app.modules.catalog.rules import VideoQuality
from app.modules.creative.rules import ScriptPart
from app.modules.jobs.schemas import JobOut


class ShotState(StrEnum):
    """Où en est la vidéo d'un plan."""

    READY = "ready"  # jamais lancée
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    # Le plan, sa voix ou ses fiches ont changé depuis la vidéo retenue.
    OUTDATED = "outdated"
    FAILED = "failed"


class TakeModel(BaseModel):
    id: uuid.UUID
    name: str


class AttemptOut(BaseModel):
    """Une vidéo déjà faite pour ce plan."""

    id: uuid.UUID
    attempt: int
    model: TakeModel
    duration_s: int
    credits: int
    # Fichier à lire avec GET /api/media?ids=
    media_id: uuid.UUID
    is_selected: bool
    # Vrai : faite avant une modification du plan ; ne peut plus être retenue.
    outdated: bool
    created_at: datetime


class TakeOut(BaseModel):
    """Un plan du storyboard et ses vidéos."""

    id: uuid.UUID
    position: int
    title: str
    part: ScriptPart
    duration_s: int
    # Modèle du dernier essai, sinon celui choisi au Storyboard.
    model: TakeModel
    state: ShotState
    # Prix d'une nouvelle vidéo avec le modèle du Storyboard, voix comprise.
    credits: int
    # Part de la voix dans ce prix ; 0 : rien à dire, ou déjà enregistrée.
    voice_credits: int
    # Vrai : personne ne parle à l'image, la voix sera posée au montage.
    voice_over: bool
    # Ce qui empêche de lancer ce plan ; null : rien.
    problem: str | None
    # Durée à donner au plan pour que sa voix, déjà enregistrée, y tienne ; null : rien à changer.
    needed_s: int | None
    # Fiche à montrer en attendant la vidéo.
    poster_url: str | None
    # Dernier essai, en cours ou non.
    job: JobOut | None
    # Du plus récent au plus ancien.
    attempts: list[AttemptOut]


class GenerationOut(BaseModel):
    """Tout ce qu'affiche l'étape Génération."""

    quality: VideoQuality
    ratio: str
    shots: list[TakeOut]
    done: int
    # Ce que « Lancer » enverra : plans sans vidéo à jour, et leur prix total.
    to_launch: int
    budget: int
    spent: int


class RegenerateIn(BaseModel):
    # Absent : le modèle choisi au Storyboard.
    model_id: uuid.UUID | None = None
    # Seulement pour allonger le plan à `needed_s`.
    duration_s: int | None = None
