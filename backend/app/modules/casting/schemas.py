"""Échanges des étapes Casting et Références avec l'écran."""

import uuid
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.modules.casting.rules import ROLE_KEY_MAX, RefBlock, RefKind
from app.modules.jobs.schemas import JobOut
from app.modules.talents.schemas import SheetImage, TalentSummary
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
    # Prix de la création d'un talent (crédits).
    create_cost: int


class CastIn(BaseModel):
    """Attributions à enregistrer : {clé du rôle: id du talent}, null retire le talent."""

    roles: dict[RoleKey, uuid.UUID | None] = Field(max_length=8)


class VoicesIn(BaseModel):
    """Voix à enregistrer : {clé du rôle: id de la voix}, null retire la voix."""

    roles: dict[RoleKey, uuid.UUID | None] = Field(max_length=8)


# ── Références ───────────────────────────────────────────────────────────────


class RefImage(BaseModel):
    """Une image d'un bloc. id : la ligne media_references (None pour une photo du produit pas
    encore reprise comme référence)."""

    id: uuid.UUID | None
    kind: RefKind
    label: str
    position: int
    media_id: uuid.UUID
    url: str | None


class CharacterRef(BaseModel):
    """La fiche d'un talent du casting, telle qu'elle servira dans les plans."""

    role_key: str
    role_label: str
    talent: TalentSummary
    seed: int
    views: list[SheetImage]
    expressions: list[SheetImage]


class SetRef(BaseModel):
    """Un décor du Studio : son image générée, ou le visuel du catalogue en attendant."""

    position: int
    label: str
    image: RefImage | None
    placeholder_url: str | None


class RefJob(BaseModel):
    """Dernière génération d'une cible : packshot, talent avec le produit, ou un décor."""

    kind: str
    # Place du décor (refs.set) ; None pour les autres.
    position: int | None
    job: JobOut


class RefBlockOut(BaseModel):
    block: RefBlock
    label: str
    # Le bloc concerne-t-il ce projet ? (pas de personnage dans un Studio sans casting…)
    required: bool
    approved: bool
    # L'approbation est possible (images présentes).
    can_approve: bool


class RefsStepOut(BaseModel):
    blocks: list[RefBlockOut]
    characters: list[CharacterRef]
    talent_product: list[RefImage]
    product: list[RefImage]
    sets: list[SetRef]
    # Dernière génération de chaque cible, pour les barres de progression.
    jobs: list[RefJob]
    costs: dict[str, int]
