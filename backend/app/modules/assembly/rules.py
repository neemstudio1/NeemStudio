"""Règles du montage : réglages, taille de la vidéo, place des textes. Sans accès à la base."""

import json
import re
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.modules.catalog.rules import VideoQuality
from app.modules.creative.rules import TEXT_MAX
from app.modules.projects.rules import ProjectRatio

RENDER_JOB = "render.assemble"
TIMEOUT_S = 15 * 60
CTA_MAX = 40

# Gros avec le mot en cours surligné, petit en bas, ou un mot à la fois. Valeur : épaisseur du
# contour, en part de la hauteur des lettres.
SubtitleStyle = Literal["big_center", "discreet_bottom", "word_by_word"]
CAPTION_STYLES: dict[SubtitleStyle, float] = {
    "big_center": 0.11,
    "discreet_bottom": 0.08,
    "word_by_word": 0.11,
}

# Polices au choix, préparées par scripts/make_fonts.py : leur nom dans le fichier de la police.
# None partout : Geist, celle de NEEM.
FONTS = Path(__file__).parent / "fonts"
FONT_FAMILIES: dict[str, str] = {
    font["id"]: font["family"]
    for font in json.loads((FONTS / "choices" / "fonts.json").read_text("utf-8"))
}


def _known_font(name: str) -> str:
    if name not in FONT_FAMILIES:
        raise ValueError("police inconnue")
    return name


FontName = Annotated[str, AfterValidator(_known_font)]


def font_file(font: FontName | None) -> Path:
    return FONTS / "choices" / f"{font}.ttf" if font else FONTS / "Geist-Bold.ttf"


# Une voix se monte jusqu'à deux fois son volume, en pour cent.
VOICE_VOLUME_MAX = 200

ExportQuality = Literal["480p", "720p", "1080p"]
# Chemin choisi : une musique et c'est prêt, ou l'éditeur.
MontagePath = Literal["quick", "editor"]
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
    """Texte affiché à la place du texte dit. Il ne vaut que pour le texte corrigé."""

    said: str = Field(max_length=TEXT_MAX)
    shown: str = Field(max_length=TEXT_MAX)


class Spot(BaseModel):
    """Place d'un texte déplacé par le client, en parts de l'image : son milieu, et son bas."""

    model_config = ConfigDict(frozen=True)

    # Pas plus près des bords : il resterait trop peu de largeur pour écrire.
    x: float = Field(ge=0.25, le=0.75)
    bottom: float = Field(ge=0.02, le=0.9)


class Period(BaseModel):
    """Quand un texte est affiché, en millisecondes depuis le début de la vidéo."""

    model_config = ConfigDict(frozen=True)

    start_ms: int = Field(ge=0)
    # None : jusqu'à la fin, même si la durée de la vidéo change.
    end_ms: int | None = Field(default=None, ge=0)


Color = Annotated[str, Field(pattern=r"^#[0-9a-f]{6}$")]
BannerShape = Literal["pill", "rounded", "square", "none"]
# Arrondi des coins, en hauteurs de lettres ; « none » : le texte seul, sans fond.
CORNERS: dict[BannerShape, float] = {"pill": 1.09, "rounded": 0.545, "square": 0, "none": 0}


class BannerLook(BaseModel):
    """Forme et couleurs du bandeau final."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    shape: BannerShape = "pill"
    background: Color = "#ffffff"
    # None : noir ou blanc, le plus lisible sur ce fond.
    color: Color | None = None
    font: FontName | None = None
    # En pour cent de la taille habituelle.
    size: int = Field(default=100, ge=70, le=160)

    @property
    def text_color(self) -> str:
        if self.color:
            return self.color
        return "#ffffff" if self.shape == "none" else readable_on(self.background)


USUAL_LOOK = BannerLook()


def readable_on(color: str) -> str:
    """Noir ou blanc : ce qui se lit le mieux sur cette couleur."""
    red, green, blue = (int(color[n : n + 2], 16) for n in (1, 3, 5))
    return "#121216" if 0.299 * red + 0.587 * green + 0.114 * blue > 150 else "#ffffff"


class ShotSettings(BaseModel):
    """Réglages d'un seul plan."""

    model_config = ConfigDict(extra="ignore")

    # Volume de sa voix, en pour cent ; 0 : retirée ; None : celui des autres (video_volume).
    volume: int | None = Field(default=None, ge=0, le=VOICE_VOLUME_MAX)
    # Faux : ses sous-titres sont supprimés.
    subtitles: bool = True
    # None : la place du style.
    place: Spot | None = None
    # Taille de ses sous-titres, en pour cent de celle du style.
    text_size: int = Field(default=100, ge=50, le=200)


class Settings(BaseModel):
    """Saisie de l'étape (project_steps.data). Ce qui manque prend sa valeur par défaut."""

    model_config = ConfigDict(extra="ignore")

    # None : pas encore choisi.
    path: MontagePath | None = None
    subtitles: bool = True
    subtitle_style: SubtitleStyle = "big_center"
    subtitle_font: FontName | None = None
    # Par plan.
    captions: dict[uuid.UUID, Caption] = Field(default_factory=dict, max_length=50)
    shots: dict[uuid.UUID, ShotSettings] = Field(default_factory=dict, max_length=50)
    cta: bool = True
    # None : proposé d'après l'offre du projet.
    cta_text: str | None = Field(default=None, max_length=CTA_MAX)
    cta_place: Spot | None = None
    # None : pendant la partie CTA.
    cta_time: Period | None = None
    cta_look: BannerLook = USUAL_LOOK
    music_id: uuid.UUID | None = None
    # En pour cent : musique, et vidéos avec leur voix.
    # Musique à None : volume automatique.
    music_volume: int | None = Field(default=None, ge=0, le=100)
    # La musique baisse pendant que le talent parle.
    music_ducking: bool = True
    video_volume: int = Field(default=100, ge=0, le=VOICE_VOLUME_MAX)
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


def width_at(layout: Layout, spot: Spot | None) -> float:
    """Largeur libre pour un texte, en part de l'image : près d'un bord, il passe à la ligne."""
    usual = 1 - 2 * layout.side
    return min(usual, 2 * min(spot.x, 1 - spot.x) - 0.06) if spot else usual


def parts_of(period: Period, lengths: list[int]) -> list[tuple[int, int] | None]:
    """Cette période dans chaque plan, en millisecondes depuis son début ; None : pas dans ce plan.
    Même calcul dans span.ts."""
    parts: list[tuple[int, int] | None] = []
    offset, end = 0, sum(lengths) if period.end_ms is None else period.end_ms
    for length in lengths:
        part = max(period.start_ms - offset, 0), min(end - offset, length)
        parts.append(part if part[0] < part[1] else None)
        offset += length
    return parts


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
