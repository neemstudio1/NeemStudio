"""Échanges de l'étape Aperçu & Export avec l'écran."""

import uuid
from datetime import datetime
from typing import TypedDict

from pydantic import BaseModel

from app.modules.assembly.captions import Cue
from app.modules.assembly.rules import ExportQuality, SubtitleStyle
from app.modules.catalog.rules import VideoQuality
from app.modules.creative.rules import ScriptPart
from app.modules.jobs.schemas import JobOut


class Line(TypedDict):
    """Une ligne de sous-titre : ce qui est dit, et ce qui est affiché (vide : masquée)."""

    said: str
    cue: Cue


class PlaceOut(BaseModel):
    size: float
    bottom: float
    over_cta: float


class LayoutOut(BaseModel):
    """Place des textes sur l'image (voir rules.Layout), pour que l'aperçu ressemble au fichier."""

    styles: dict[SubtitleStyle, PlaceOut]
    cta_bottom: float
    cta_size: float
    side: float
    covered_bottom: float
    covered_right: float


class ClipOut(BaseModel):
    """La vidéo retenue pour un plan."""

    shot_id: uuid.UUID
    title: str
    part: ScriptPart
    duration_ms: int
    # Fichiers à lire avec GET /api/media?ids=
    media_id: uuid.UUID
    # Voix à poser par-dessus ; null : elle est déjà dans la vidéo, ou personne ne parle.
    voice_media_id: uuid.UUID | None
    text: str
    lines: list[Line]
    # Bandeau affiché sur ce plan, s'il est activé.
    shows_cta: bool


class MusicOut(BaseModel):
    """Musique du montage ; son fichier est dans GET /api/music."""

    id: uuid.UUID
    title: str


class QuickRender(BaseModel):
    # null : sans musique.
    music_id: uuid.UUID | None


class SettingsOut(BaseModel):
    """Réglages appliqués, valeurs par défaut comprises."""

    subtitles: bool
    subtitle_style: SubtitleStyle
    cta: bool
    cta_text: str
    default_cta: str
    # null : aucune, ou retirée de la bibliothèque.
    music: MusicOut | None
    music_volume: int
    # Celui du réglage automatique.
    default_music_volume: int
    music_ducking: bool
    video_volume: int
    quality: ExportQuality


class RenderOut(BaseModel):
    id: uuid.UUID
    job: JobOut
    # null tant que le MP4 n'est pas prêt, ou s'il a été supprimé.
    media_id: uuid.UUID | None
    # Vrai : le montage n'a pas changé depuis.
    current: bool
    has_subtitles: bool
    # Sans extension, avec son numéro : « LUMISKIN_SERUM-ECLAT_UGC_9x16_v3 ». null : pas de vidéo.
    file_name: str | None
    version: int | None
    created_at: datetime


class MontageOut(BaseModel):
    """Tout ce qu'affiche l'étape Aperçu & Export."""

    # Qualité des vidéos du projet ; celle du fichier est dans les réglages.
    quality: VideoQuality
    ratio: str
    duration_ms: int
    layout: LayoutOut
    clips: list[ClipOut]
    settings: SettingsOut
    # Ce qui empêche d'exporter ; null : rien.
    problem: str | None
    # Du plus récent au plus ancien.
    renders: list[RenderOut]
