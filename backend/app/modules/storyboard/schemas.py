"""Échanges de l'étape Storyboard avec l'écran."""

import uuid
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.modules.casting.rules import ROLE_KEY_MAX, RefKind
from app.modules.catalog.rules import VideoQuality
from app.modules.creative.rules import TEXT_MAX, ScriptPart
from app.modules.jobs.schemas import JobOut
from app.modules.storyboard.rules import (
    CAMERA_MAX,
    MAX_DURATION_S,
    MAX_SHOTS,
    MIN_DURATION_S,
    PROMPT_MAX,
    TITLE_MAX,
    CameraAngle,
)

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TITLE_MAX)]
Camera = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CAMERA_MAX)
]
ShotText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=TEXT_MAX)]
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, max_length=PROMPT_MAX)]
RoleKey = Annotated[str, StringConstraints(max_length=ROLE_KEY_MAX)]


class ShotModel(BaseModel):
    id: uuid.UUID
    name: str
    # Faux : retiré du catalogue depuis, à remplacer avant de valider.
    is_available: bool


class ShotOut(BaseModel):
    id: uuid.UUID
    position: int
    title: str
    # Partie du script à laquelle le plan appartient.
    part: ScriptPart
    # Qui parle : nom du rôle ; null : voix off.
    speaker: str | None
    text: str
    duration_s: int
    # Secondes nécessaires pour dire le texte ; au-delà de duration_s, il est trop long.
    needed_s: int
    camera: str
    angle: CameraAngle
    characters: list[str]
    shows_product: bool
    # Déroulé de la vidéo, seconde par seconde (« 0 à 4 s : … »), sans les paroles.
    prompt: str
    # Faux : écrit par l'application d'après les autres champs.
    is_custom_prompt: bool
    # Tout ce que recevra le modèle vidéo : références, décor, tenue, déroulé avec les paroles…
    full_prompt: str
    # Voix choisie au Casting pour ce plan ; null : aucune.
    voice: str | None
    # Vrai : plus long que ce que son modèle fait en une fois ; à changer avant d'approuver.
    too_long: bool
    model: ShotModel
    credits: int
    approved: bool


class RoleOut(BaseModel):
    key: str
    label: str


class SheetOut(BaseModel):
    """Une fiche approuvée à l'étape Références (moodboard)."""

    kind: RefKind
    label: str
    # Fiche d'un personnage : la clé de son rôle.
    role: str | None
    url: str | None
    thumbnail_url: str | None


class EstimateOut(BaseModel):
    """Prix de la vidéo entière, en crédits. L'assemblage et l'export sont gratuits."""

    video: int
    voice: int
    # 0 tant qu'aucun modèle de synchronisation des lèvres n'est proposé.
    lipsync: int
    total: int


class BreakdownOut(BaseModel):
    """Préparation des vidéos par l'IA."""

    # Vrai : la version choisie du script n'a pas encore de plans.
    needed: bool
    # Vrai : valider l'étape juste avant le storyboard lance (et débite) la préparation : aucun
    # plan, ou des plans dépassés dont aucun n'est approuvé.
    on_validate: bool
    # Nombre de vidéos que donnera la préparation : une par réplique.
    videos: int
    # Vrai : personnage, produit ou décor changés depuis ; les déroulés sont peut-être à refaire.
    outdated: bool
    # Son prix, avec le modèle de texte de l'étape Script.
    credits: int
    model: str
    job: JobOut | None


class StoryboardOut(BaseModel):
    """Tout ce qu'affiche l'étape Storyboard."""

    shots: list[ShotOut]
    duration_s: int
    approved: int
    quality: VideoQuality
    roles: list[RoleOut]
    has_product: bool
    # Le décor de la vidéo, le même pour tous les plans ; null : aucun.
    setting: str | None
    sheets: list[SheetOut]
    estimate: EstimateOut
    breakdown: BreakdownOut
    # Ce que la dernière demande a ajusté : modèle remplacé, durée arrondie…
    notices: list[str] = []


class ShotUpdate(BaseModel):
    """Seuls les champs envoyés sont modifiés."""

    title: Title | None = None
    text: ShotText | None = None
    duration_s: int | None = Field(default=None, ge=MIN_DURATION_S, le=MAX_DURATION_S)
    camera: Camera | None = None
    angle: CameraAngle | None = None
    characters: list[RoleKey] | None = Field(default=None, max_length=8)
    shows_product: bool | None = None
    model_id: uuid.UUID | None = None
    # Le déroulé. null ou vide : revient à celui écrit par l'application.
    prompt: Prompt | None = None


class ShotInsert(BaseModel):
    # Le nouveau plan se place juste après cette position (celle de ShotOut).
    after_position: int = Field(ge=0, lt=MAX_SHOTS)


class ReorderIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_SHOTS)


class ModelIn(BaseModel):
    model_id: uuid.UUID


class BreakdownIn(BaseModel):
    # Les plans existants seront remplacés : l'écran demande confirmation.
    replace: bool = False
