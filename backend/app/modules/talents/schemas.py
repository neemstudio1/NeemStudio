"""Échanges de la bibliothèque de talents avec l'écran."""

import uuid
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.modules.talents.rules import TalentSlot, TalentTag

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class TalentSummary(BaseModel):
    """Une carte de la grille : portrait, nom, rôle, ville."""

    id: uuid.UUID
    name: str
    age: int
    city: str
    country: str
    role_label: str
    tags: list[TalentTag]
    portrait_url: str | None
    # Talent public NEEM (visible par tous, non modifiable) ou talent de l'espace.
    is_public: bool


class SheetImage(BaseModel):
    """Une image de la fiche personnage."""

    slot: TalentSlot
    label: str
    url: str | None


class TalentOut(TalentSummary):
    """La fiche complète (tiroir)."""

    style: str
    personality: str
    languages: list[str]
    voice_label: str | None
    has_voice: bool
    # Vues de référence (face, trois-quarts, profil, en pied), puis les 6 expressions.
    views: list[SheetImage]
    expressions: list[SheetImage]
    # Nombre de projets où le talent est casté (casting : J16 ; 0 d'ici là).
    usage_count: int
    can_edit: bool


class VoiceSampleOut(BaseModel):
    url: str
    mime_type: str
    duration_ms: int | None


class TalentUpdate(BaseModel):
    """Modification d'un talent de l'espace (jamais d'un talent public)."""

    name: Short | None = None
    role_label: Short | None = None
    style: Line | None = None
    personality: Line | None = None
    languages: list[Short] | None = Field(default=None, min_length=1)
    tags: list[TalentTag] | None = Field(default=None, min_length=1)
