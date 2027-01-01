"""Recette d'une vidéo finale : tout ce qu'il faut pour la refaire à l'identique."""

import hashlib
import json
import uuid

from pydantic import BaseModel

from app.modules.assembly.captions import Cue
from app.modules.assembly.rules import ExportQuality, SubtitleStyle
from app.modules.creative.rules import ScriptPart


class Segment(BaseModel):
    """Une vidéo gardée. Une partie peut en avoir plusieurs : une par réplique dans un dialogue."""

    key: ScriptPart
    shot_id: uuid.UUID
    video_media_id: uuid.UUID
    # Voix à poser par-dessus ; null : elle est déjà dans la vidéo, ou personne ne parle.
    voice_over_media_id: uuid.UUID | None
    duration_ms: int
    cues: list[Cue]
    # Le bandeau est affiché sur la partie CTA.
    shows_cta: bool


class Music(BaseModel):
    media_id: uuid.UUID
    # En pour cent.
    volume: int
    # Baisse pendant que le talent parle.
    ducks: bool


class Recipe(BaseModel):
    ratio: str
    quality: ExportQuality
    # Dans l'ordre : Hook, Body, CTA.
    segments: list[Segment]
    # Volume des vidéos, voix comprises, en pour cent.
    video_volume: int
    music: Music | None
    # Faux : les sous-titres restent proposés en .srt.
    subtitles: bool
    subtitle_style: SubtitleStyle
    # Texte du bandeau.
    cta: str | None

    @property
    def hash(self) -> str:
        """Deux recettes identiques ont la même empreinte."""
        content = json.dumps(self.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(content.encode()).hexdigest()
