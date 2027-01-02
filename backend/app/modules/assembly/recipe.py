"""Recette d'une vidéo finale : tout ce qu'il faut pour la refaire à l'identique."""

import hashlib
import json
import uuid

from pydantic import BaseModel

from app.modules.assembly.captions import Cue
from app.modules.assembly.rules import BannerLook, ExportQuality, FontName, Spot, SubtitleStyle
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
    shows_cta: bool
    # Quand le bandeau est affiché, en millisecondes depuis le début du plan ; null : tout du long.
    cta_part: tuple[int, int] | None = None
    # Place des sous-titres ; null : celle du style.
    place: Spot | None = None
    # Leur taille, en pour cent de celle du style ; null : la même.
    text_size: int | None = None
    # Volume de la voix, en pour cent ; null : video_volume.
    volume: int | None = None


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
    subtitle_font: FontName | None = None
    # Texte du bandeau.
    cta: str | None
    cta_place: Spot | None = None
    # null : blanc et arrondi.
    cta_look: BannerLook | None = None

    @property
    def hash(self) -> str:
        """Deux recettes identiques ont la même empreinte."""
        data = self.model_dump(mode="json")
        # Ajoutés après les premiers exports : absents, ceux-ci restent à jour.
        for part, added in (
            *((s, ("cta_part", "place", "text_size", "volume")) for s in data["segments"]),
            (data["cta_look"] or {}, ("font",)),
            (data, ("subtitle_font", "cta_place", "cta_look")),
        ):
            for name in added:
                if part.get(name) is None:
                    part.pop(name, None)
        content = json.dumps(data, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(content.encode()).hexdigest()
