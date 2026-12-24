"""Scripts : vocabulaire, limites et calcul de durée. Seul endroit où on les décide."""

import math
import re
from collections.abc import Sequence
from enum import StrEnum

from app.modules.catalog.rules import ScriptKind


class ScriptSource(StrEnum):
    GENERATED = "generated"  # écrite par l'IA
    REWRITE = "rewrite"  # réécriture d'une version (tâche suivante)
    MANUAL = "manual"  # écrite à la main


GENERATE = "script.generate"

# Rythme de lecture moyen d'une voix publicitaire.
WORDS_PER_SECOND = 2.6
# Le hook se dit en moins de 3 s.
HOOK_MAX_S = 3
# Durée estimée au-delà de la cible + 20 % : on prévient.
OVER_TARGET = 1.2
DEFAULT_DURATION_S = 30

HOOK_COUNT = 4
MIN_VERSIONS, MAX_VERSIONS = 2, 3
MIN_BEATS, MAX_BEATS = 2, 20

NAME_MAX = 80
SUMMARY_MAX = 300
BEAT_KEY_MAX = 40
ROLE_MAX = 20
TEXT_MAX = 600
DIRECTION_MAX = 300

# Conversation WhatsApp : le Studio n'a pas de casting, mais deux interlocuteurs.
VOICE_PARTIES: dict[str, str] = {"contact": "Contact", "moi": "Moi"}

_WORD = re.compile(r"[\w’']+", re.UNICODE)


def words(text: str) -> int:
    return len(_WORD.findall(text))


def duration_s(texts: Sequence[str]) -> float:
    return sum(words(t) for t in texts) / WORDS_PER_SECOND


def starts(texts: Sequence[str]) -> list[float]:
    """Début de chaque réplique, en secondes : calculé, jamais stocké."""
    result, elapsed = [], 0.0
    for text in texts:
        result.append(round(elapsed, 1))
        elapsed += words(text) / WORDS_PER_SECOND
    return result


def max_words(target_s: int) -> int:
    return math.floor(target_s * WORDS_PER_SECOND)


def is_too_long(texts: Sequence[str], target_s: int) -> bool:
    return duration_s(texts) > target_s * OVER_TARGET


def hook_too_long(text: str) -> bool:
    return words(text) / WORDS_PER_SECOND > HOOK_MAX_S


def allowed_roles(kind: ScriptKind, role_keys: Sequence[str]) -> tuple[str, ...]:
    """Valeurs permises pour speaker_role, en plus de NULL (voix off)."""
    if kind is ScriptKind.VOICEOVER:
        return ()
    if kind is ScriptKind.VOICE and not role_keys:
        return tuple(VOICE_PARTIES)
    return tuple(role_keys)
