"""Échanges des étapes Casting et Références avec l'écran."""

import uuid
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.modules.casting.rules import OUTFIT_MAX, PLACES, ROLE_KEY_MAX, RefKind
from app.modules.jobs.schemas import JobOut
from app.modules.talents.schemas import TalentSummary
from app.modules.voices.schemas import VoiceOut

RoleKey = Annotated[str, StringConstraints(min_length=1, max_length=ROLE_KEY_MAX)]

# ── Casting ──────────────────────────────────────────────────────────────────


class CastRole(BaseModel):
    """Un rôle du Studio, le talent qui le joue et sa voix. Les deux se choisissent à part."""

    key: str
    label: str
    description: str
    # Faux : une voix seule (voix off, conversation WhatsApp), sans personnage à choisir.
    has_character: bool
    talent: TalentSummary | None
    # Le rôle parle dans le script choisi : sa voix est obligatoire.
    speaks: bool
    voice: VoiceOut | None
    # Talent proposé par le Studio pour ce rôle (catalogue), à attribuer d'un clic.
    suggested_talent_id: uuid.UUID | None


class CastStepOut(BaseModel):
    roles: list[CastRole]


class CastIn(BaseModel):
    """Attributions à enregistrer : {clé du rôle: id du talent}, null retire le talent."""

    roles: dict[RoleKey, uuid.UUID | None] = Field(max_length=8)


class VoicesIn(BaseModel):
    """Voix à enregistrer : {clé du rôle: id de la voix}, null retire la voix."""

    roles: dict[RoleKey, uuid.UUID | None] = Field(max_length=8)


# ── Références ───────────────────────────────────────────────────────────────


class RefSheet(BaseModel):
    """Une fiche 16:9, montrée en grand."""

    media_id: uuid.UUID
    url: str | None
    approved: bool


class CharacterRef(BaseModel):
    """La fiche d'un personnage du casting, telle qu'elle servira dans les plans."""

    position: int
    role_key: str
    role_label: str
    talent: TalentSummary
    # Tenue portée sur la fiche ; None : fiche refaite avant que sa tenue soit notée.
    outfit: str | None
    # Tenue proposée par l'IA d'après le décor choisi et le produit ; None : pas encore demandée, ou
    # le décor ou le produit a changé depuis.
    suggested_outfit: str | None
    seed: int
    sheet: RefSheet | None
    # Fiche propre à ce projet (autre tenue), pas celle du talent.
    is_custom: bool


class ProductRef(BaseModel):
    id: uuid.UUID
    name: str
    photos: list[str]
    sheet: RefSheet | None


class ScaleRef(BaseModel):
    sheet: RefSheet | None
    # Ce qui manque pour créer la fiche (approbations) ; None : on peut la créer.
    blocker: str | None
    # La taille du produit a changé depuis cette fiche : elle est à régénérer.
    outdated: bool
    # Phrase de taille, reprise mot pour mot dans les plans.
    sentence: str | None


class PlaceOut(BaseModel):
    title: str
    description: str


class SetRef(BaseModel):
    """Le décor de la vidéo : les lieux proposés, puis la fiche de celui que le client a choisi."""

    position: int
    label: str
    sheet: RefSheet | None
    places: list[PlaceOut]
    chosen: int | None


class RefJob(BaseModel):
    """Dernière génération d'une cible."""

    kind: str
    # Rang du rôle (refs.character) ou du décor (refs.set) ; None pour les autres.
    position: int | None
    job: JobOut


class RefBlockOut(BaseModel):
    block: RefKind
    label: str
    # Le bloc concerne-t-il ce projet ? (pas de personnage dans un Studio sans casting…)
    required: bool
    approved: bool
    can_approve: bool


class RefsStepOut(BaseModel):
    blocks: list[RefBlockOut]
    characters: list[CharacterRef]
    product: ProductRef | None
    scale: ScaleRef
    sets: list[SetRef]
    jobs: list[RefJob]


class GenerateIn(BaseModel):
    """Modèle d'images choisi ; sinon celui proposé d'office par le catalogue."""

    model_id: uuid.UUID | None = None


class CharacterIn(GenerateIn):
    # Autre tenue, pour ce projet seulement ; sinon celle du talent.
    outfit: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=OUTFIT_MAX)
        ]
        | None
    ) = None


class SetIn(GenerateIn):
    # Rang du lieu choisi parmi ceux proposés.
    place: int = Field(ge=0, lt=PLACES)
