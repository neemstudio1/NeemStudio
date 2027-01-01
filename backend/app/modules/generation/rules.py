"""Étape Génération : limites. Seul endroit où on les décide."""

import math
from typing import Any, TypedDict

# La voix d'un plan puis sa vidéo, dans un seul job.
VIDEO_JOB = "shot.video"

# Vidéos d'un même projet générées en même temps ; les autres attendent leur tour.
MAX_PARALLEL = 6
# Une vidéo en 1080p peut attendre longtemps dans la file du fournisseur.
TIMEOUT_S = 1800

# Voix refusée car une autre est en cours (les plans partent ensemble) : attentes avant de la
# redemander, en secondes. Ensuite, le job lui-même réessaie plus tard.
VOICE_WAITS_S = (3, 6, 10, 15)
# Plusieurs modèles refusent un son plus court : la voix est complétée par du silence.
VOICE_MIN_S = 3.0
# Une voix un peu trop longue pour son plan est accélérée jusque-là, sans que cela s'entende. Plus
# longue encore, on la garde et on propose d'allonger le plan.
MAX_SPEED = 1.15
# Dépassement toléré, en secondes : le silence à la fin d'une phrase.
TOLERANCE_S = 0.15


class Word(TypedDict):
    """Un mot de la voix, en millisecondes depuis son début."""

    text: str
    start_ms: int
    end_ms: int


def words_of(order: dict[str, Any], output: dict[str, Any] | None) -> list[Word]:
    """Mots horodatés de la voix d'un essai : enregistrée par lui, ou reprise d'un autre. Vide :
    voix d'avant l'horodatage, ou plan sans voix."""
    words: list[Word] = (output or {}).get("words") or (order.get("voice") or {}).get("words") or []
    return words


def moved(words: list[Word], cut_s: float = 0, speed: float = 1) -> list[Word]:
    """Les mêmes mots après une coupe au début du son, ou une fois la voix accélérée."""

    def at(ms: int) -> int:
        return max(0, round((ms - cut_s * 1000) / speed))

    return [Word(text=w["text"], start_ms=at(w["start_ms"]), end_ms=at(w["end_ms"])) for w in words]


def speed_for(seconds: float, room_s: float) -> float | None:
    """Vitesse pour que cette voix tienne dans le plan (1 : elle y tient déjà) ; None : trop
    longue, même accélérée."""
    if seconds <= max(room_s + TOLERANCE_S, VOICE_MIN_S):
        return 1
    # Un peu moins que le plan : la durée obtenue n'est jamais exacte.
    speed = seconds / (room_s - 0.03)
    return speed if seconds / room_s <= MAX_SPEED else None


def seconds_for(voice_s: float) -> int:
    """Durée d'un plan où cette voix tient sans être accélérée."""
    return math.ceil(voice_s - TOLERANCE_S)


def decimal(seconds: float) -> str:
    """12.4 → « 12,4 »."""
    return f"{seconds:.1f}".replace(".", ",")
