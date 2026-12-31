"""Storyboard : vocabulaire, limites et durées des plans. Seul endroit où on les décide."""

import math
from collections.abc import Sequence
from enum import StrEnum

from app.modules.creative.rules import WORDS_PER_SECOND, words


class CameraAngle(StrEnum):
    """Angle de caméra d'un plan (colonne shots.angle)."""

    HIGH = "high"
    LOW = "low"
    TRAVELLING = "travelling"
    EYE_LEVEL = "eye_level"


ANGLE_LABEL = {
    CameraAngle.HIGH: "Plongée",
    CameraAngle.LOW: "Contre-plongée",
    CameraAngle.TRAVELLING: "Travelling",
    CameraAngle.EYE_LEVEL: "Hauteur d’yeux",
}

# Préparation des vidéos (une par réplique du script), écrite par l'IA.
BREAKDOWN = "storyboard.breakdown"

TITLE_MAX = 80
CAMERA_MAX = 120
PROMPT_MAX = 6000
# Trois plans d'habitude ; un par réplique dans un dialogue, plus ceux que le client ajoute.
MAX_SHOTS = 40
# La plus longue : le Body d'une VSL.
MIN_DURATION_S, MAX_DURATION_S = 1, 300
# En dessous, un plan ne se lit pas.
SHORT_SHOT_S = 3
DEFAULT_CAMERA = "Plan moyen"

# Montage de la vidéo : forfait, en crédits.
ASSEMBLY_CREDITS = 2


def needed_s(text: str) -> int:
    """Secondes qu'il faut pour dire ce texte, arrondies à la seconde supérieure."""
    return math.ceil(round(words(text) / WORDS_PER_SECOND, 2))


def lasting_s(text: str) -> int:
    """Durée d'une vidéo qui dit ce texte."""
    return max(needed_s(text), SHORT_SHOT_S)


def fits(durations: Sequence[int] | None, wanted: int) -> bool:
    """Le modèle peut faire cette durée en une seule fois."""
    return not durations or max(durations) >= wanted


def fitting(durations: Sequence[int] | None, wanted: int) -> int:
    """La plus courte durée acceptée où un texte de `wanted` secondes tient. Texte plus long que ce
    que le modèle fait en une fois : la durée reste celle du texte, et la génération enchaînera
    plusieurs morceaux de la même vidéo."""
    return min((d for d in durations or () if d >= wanted), default=wanted)
