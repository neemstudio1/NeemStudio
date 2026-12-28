"""Échanges de la bibliothèque de voix avec l'écran."""

import uuid

from pydantic import BaseModel

from app.modules.talents.rules import Gender
from app.modules.voices.rules import VoiceAge, VoiceUse


class VoiceOut(BaseModel):
    """Une voix de la liste. L'identifiant du fournisseur et l'adresse de son extrait ne sont
    jamais envoyés à l'écran : l'écoute passe par /voices/{id}/sample."""

    id: uuid.UUID
    name: str
    description: str
    gender: Gender | None
    age: VoiceAge | None
    languages: list[str]
    accent: str | None
    use: VoiceUse | None
    # Faux : retirée par le fournisseur, encore montrée dans les projets qui l'utilisent.
    is_active: bool


class VoicePage(BaseModel):
    items: list[VoiceOut]
    total: int


class FilterValue(BaseModel):
    value: str
    count: int


class VoiceFilters(BaseModel):
    """Langues et accents réellement présents, du plus fourni au moins fourni."""

    languages: list[FilterValue]
    accents: list[FilterValue]


class VoiceSampleOut(BaseModel):
    url: str
    mime_type: str
    duration_ms: int | None
