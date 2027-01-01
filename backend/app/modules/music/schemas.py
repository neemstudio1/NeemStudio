"""Échanges de la bibliothèque de musiques avec l'écran."""

import uuid

from pydantic import BaseModel, Field

from app.modules.music.rules import TITLE_MAX, Mood


class TrackOut(BaseModel):
    id: uuid.UUID
    title: str
    # null : musique importée.
    mood: Mood | None
    duration_ms: int
    # Adresse d'écoute, valable 1 h.
    url: str | None
    # Importée par cet espace.
    is_imported: bool


class TrackImport(BaseModel):
    # Son déjà envoyé (POST /api/media/uploads).
    media_id: uuid.UUID
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    # « J'ai le droit d'utiliser cette musique dans une publicité. »
    rights_confirmed: bool
