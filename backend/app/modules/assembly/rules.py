"""Règles du montage : réglages, taille de la vidéo, place des textes. Sans accès à la base."""

import re
import unicodedata
import uuid
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.catalog.rules import VideoQuality
from app.modules.projects.rules import ProjectRatio

RENDER_JOB = "render.assemble"
TIMEOUT_S = 15 * 60
CTA_MAX = 40
CAPTION_MAX = 200

# Gros avec le mot en cours surligné, petit en bas, ou un mot à la fois. Valeur : épaisseur du
# contour, en part de la hauteur des lettres.
SubtitleStyle = Literal["big_center", "discreet_bottom", "word_by_word"]
CAPTION_STYLES: dict[SubtitleStyle, float] = {
    "big_center": 0.11,
    "discreet_bottom": 0.08,
    "word_by_word": 0.11,
}

ExportQuality = Literal["480p", "720p", "1080p"]
# Chemin choisi : une musique et c'est prêt, ou l'éditeur.
Path = Literal["quick", "editor"]
# En pour cent : sous une voix, assez forte pour se sentir, assez basse pour comprendre.
MUSIC_VOLUME = 30

# Largeur et hauteur du MP4, en pixels pairs (exigé par H.264).
_SIZES: dict[ExportQuality, dict[ProjectRatio, tuple[int, int]]] = {
    "480p": {
        ProjectRatio.VERTICAL: (480, 854),
        ProjectRatio.PORTRAIT: (480, 600),
        ProjectRatio.SQUARE: (480, 480),
        ProjectRatio.LANDSCAPE: (854, 480),
    },
    "720p": {
        ProjectRatio.VERTICAL: (720, 1280),
        ProjectRatio.PORTRAIT: (720, 900),
        ProjectRatio.SQUARE: (720, 720),
        ProjectRatio.LANDSCAPE: (1280, 720),
    },
    "1080p": {
        ProjectRatio.VERTICAL: (1080, 1920),
        ProjectRatio.PORTRAIT: (1080, 1350),
        ProjectRatio.SQUARE: (1080, 1080),
        ProjectRatio.LANDSCAPE: (1920, 1080),
    },
}


def output_size(quality: ExportQuality, ratio: str) -> tuple[int, int]:
    return _SIZES[quality][ProjectRatio(ratio)]


def export_quality(generated: VideoQuality) -> ExportQuality:
    """Qualité proposée : celle des vidéos du projet, entre 480p et 1080p."""
    match generated:
        case VideoQuality.Q360 | VideoQuality.Q480:
            return "480p"
        case VideoQuality.Q720:
            return "720p"
        case VideoQuality.Q1080 | VideoQuality.Q4K:
            return "1080p"


class Caption(BaseModel):
    """Ligne corrigée par le client ; vide : masquée. Elle ne vaut que pour le texte corrigé."""

    said: str = Field(max_length=CAPTION_MAX)
    shown: str = Field(max_length=CAPTION_MAX)


class Settings(BaseModel):
    """Saisie de l'étape (project_steps.data). Ce qui manque prend sa valeur par défaut."""

    model_config = ConfigDict(extra="ignore")

    # None : pas encore choisi.
    path: Path | None = None
    subtitles: bool = True
    subtitle_style: SubtitleStyle = "big_center"
    # Par plan, puis par numéro de ligne.
    captions: dict[uuid.UUID, dict[int, Caption]] = Field(default_factory=dict, max_length=50)
    cta: bool = True
    # None : proposé d'après l'offre du projet.
    cta_text: str | None = Field(default=None, max_length=CTA_MAX)
    music_id: uuid.UUID | None = None
    # En pour cent : musique, et vidéos avec leur voix.
    # Musique à None : volume automatique.
    music_volume: int | None = Field(default=None, ge=0, le=100)
    # La musique baisse pendant que le talent parle.
    music_ducking: bool = True
    video_volume: int = Field(default=100, ge=0, le=100)
    # None : celle du projet (export_quality).
    quality: ExportQuality | None = None


@dataclass(frozen=True, slots=True)
class Place:
    """Un style de sous-titres, en parts de l'image."""

    # Hauteur des lettres, en part du plus petit côté.
    size: float
    # Distance au bas de l'image ; et quand le bandeau est affiché.
    bottom: float
    over_cta: float


@dataclass(frozen=True, slots=True)
class Layout:
    """Place des textes, en parts de l'image ; la même à l'écran et dans le fichier."""

    styles: dict[SubtitleStyle, Place]
    cta_bottom: float
    cta_size: float
    # Marge de chaque côté.
    side: float
    # Bas et droite de l'image, couverts par l'interface de TikTok ou de Reels ; 0 : rien.
    covered_bottom: float
    covered_right: float


_VERTICAL = Layout(
    {
        "big_center": Place(0.08, 0.31, 0.31),
        "discreet_bottom": Place(0.048, 0.235, 0.31),
        "word_by_word": Place(0.1, 0.32, 0.32),
    },
    cta_bottom=0.235,
    cta_size=0.047,
    side=0.14,
    covered_bottom=0.22,
    covered_right=0.14,
)
_OTHER = Layout(
    {
        "big_center": Place(0.07, 0.16, 0.16),
        "discreet_bottom": Place(0.042, 0.06, 0.16),
        "word_by_word": Place(0.085, 0.17, 0.17),
    },
    cta_bottom=0.06,
    cta_size=0.039,
    side=0.1,
    covered_bottom=0,
    covered_right=0,
)


def layout_of(ratio: str) -> Layout:
    return _VERTICAL if ratio == ProjectRatio.VERTICAL else _OTHER


def default_cta(offer: str | None) -> str:
    """« Commander — livraison gratuite »."""
    offer = " ".join((offer or "").split()).rstrip(".")
    text = f"Commander — {offer}" if offer else "Commander"
    return text if len(text) <= CTA_MAX else "Commander"


def file_name(brand: str | None, product: str, studio: str, ratio: str, version: int) -> str:
    """« LUMISKIN_SERUM-ECLAT_UGC_9x16_v3 » : sans accents ni espaces, accepté partout."""
    words = [w for w in studio.split() if w.lower() != "studio"]
    parts = [_plain(brand or ""), _plain(product), _plain(" ".join(words) or studio)]
    return "_".join([*filter(None, parts), ratio.replace(":", "x"), f"v{version}"])


def _plain(text: str) -> str:
    ascii_only = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", "-", ascii_only.upper())[:40].strip("-")
