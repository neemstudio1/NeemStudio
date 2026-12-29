"""Échanges de la bibliothèque de talents avec l'écran."""

import uuid
from typing import Annotated, Any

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
    gender: Gender
    age: int
    city: str
    country: str
    role_label: str
    tags: list[TalentTag]
    portrait_url: str | None
    # Talent public NEEM (visible par tous, non modifiable) ou talent de l'espace.
    is_public: bool
    # False : personnage en cours de création (portrait à garder ou à régénérer), pas encore
    # attribuable à un rôle.
    is_ready: bool


class SheetImage(BaseModel):
    """Une image de la fiche personnage."""

    slot: TalentSlot
    label: str
    url: str | None


class TalentOut(TalentSummary):
    """La fiche complète (tiroir)."""

    style: str
    personality: str
    # Fiche complète (face, profil, dos et gros plans sur une seule image).
    sheet_url: str | None
    # Créé depuis la photo d'une vraie personne, avec son accord.
    from_photo: bool
    # Vues de référence (face, trois-quarts, profil, en pied), puis les 6 expressions.
    views: list[SheetImage]
    expressions: list[SheetImage]
    # Nombre de projets (non supprimés) où le talent joue un rôle (project_talents).
    usage_count: int
    can_edit: bool


class TalentUpdate(BaseModel):
    """Modification d'un talent de l'espace (jamais d'un talent public)."""

    name: Short | None = None
    role_label: Short | None = None
    style: Line | None = None
    personality: Line | None = None
    tags: list[TalentTag] | None = Field(default=None, min_length=1)


class TalentCreate(BaseModel):
    """Demande de création d'un talent : une description libre, ou des champs, ou les deux."""

    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=DESCRIPTION_MAX)] | None
    ) = None
    name: Short | None = None
    gender: Gender | None = None
    age: int | None = Field(default=None, ge=AGE_MIN, le=AGE_MAX)
    city: Short | None = None
    style: Line | None = None
    personality: Line | None = None
    # Projet d'où vient la demande : ses consignes de Studio guident l'IA (casting_prompt).
    project_id: uuid.UUID | None = None
    # Vraie photo (média de l'espace) à la place du portrait : la fiche est faite directement.
    photo_id: uuid.UUID | None = None
    # « J'ai l'accord de cette personne », obligatoire avec une photo.
    consent: bool = False
    # Modèle d'images choisi : `image` pour un portrait, `image_edit` avec une photo.
    model_id: uuid.UUID | None = None

    def asked(self) -> dict[str, Any]:
        """Ce que le client dit du personnage, sans les réglages de la génération."""
        return self.model_dump(
            mode="json",
            exclude={"project_id", "photo_id", "consent", "model_id"},
            exclude_none=True,
        )

    @model_validator(mode="after")
    def _something_asked(self) -> "TalentCreate":
        if not any(str(value).strip() for value in self.asked().values()):
            raise ValueError("Décrivez le talent ou remplissez au moins un champ.")
        return self


class PortraitRedraw(BaseModel):
    """« Régénérer » : un autre visage. Avec une description, la fiche est aussi réécrite."""

    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=DESCRIPTION_MAX)] | None
    ) = None
    project_id: uuid.UUID | None = None
    model_id: uuid.UUID | None = None


class PortraitApprove(BaseModel):
    """« Garder » : lance la fiche complète avec ce modèle."""

    model_id: uuid.UUID | None = None
