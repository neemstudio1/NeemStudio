"""Échanges de la bibliothèque de talents avec l'écran."""

import uuid
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.modules.talents.rules import (
    AGE_MAX,
    AGE_MIN,
    DESCRIPTION_MAX,
    Gender,
    TalentSlot,
    TalentTag,
)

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
    # Nombre de projets (non supprimés) où le talent joue un rôle (project_talents).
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


class TalentCreate(BaseModel):
    """Demande de création d'un talent : une description libre, ou des champs, ou les deux."""

    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=DESCRIPTION_MAX)] | None
    ) = None
    gender: Gender | None = None
    age: int | None = Field(default=None, ge=AGE_MIN, le=AGE_MAX)
    city: Short | None = None
    style: Line | None = None
    personality: Line | None = None
    # Projet d'où vient la demande : ses consignes de Studio guident l'IA (casting_prompt).
    project_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _something_asked(self) -> "TalentCreate":
        given = self.model_dump(exclude={"project_id"}, exclude_none=True)
        if not any(str(value).strip() for value in given.values()):
            raise ValueError("Décrivez le talent ou remplissez au moins un champ.")
        return self


class VoiceOption(BaseModel):
    """Une voix proposée pour un talent créé."""

    id: str
    name: str
    label: str
    is_current: bool


class VoiceChoice(BaseModel):
    voice_id: str = Field(min_length=1, max_length=80)
