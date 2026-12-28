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


class ScriptPart(StrEnum):
    """Les 3 parties d'un script, dans l'ordre (script_beats.beat_key)."""

    HOOK = "Hook"  # la phrase d'ouverture
    BODY = "Body"  # tout le récit
    CTA = "CTA"  # l'appel à l'action


GENERATE = "script.generate"

# Rythme de lecture moyen d'une voix publicitaire.
WORDS_PER_SECOND = 2.6
# Le hook se dit en moins de 3 s.
HOOK_MAX_S = 3
# Durée estimée au-delà de la cible + 20 % : on prévient.
OVER_TARGET = 1.2
DEFAULT_DURATION_S = 30

HOOK_COUNT = 4
VERSION_COUNT = 3
MIN_BEATS, MAX_BEATS = len(ScriptPart), 20

NAME_MAX = 80
SUMMARY_MAX = 300
BEAT_KEY_MAX = 40
ROLE_MAX = 20
# Le Body d'une vidéo longue (VSL) tient en une seule réplique.
TEXT_MAX = 4000
DIRECTION_MAX = 300

# Conversation WhatsApp : le Studio n'a pas de casting, mais deux interlocuteurs.
VOICE_PARTIES: dict[str, str] = {"contact": "Contact", "moi": "Moi"}

# Une seule voix du début à la fin : une réplique par partie.
SOLO = (ScriptKind.MONOLOGUE, ScriptKind.VOICEOVER)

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


def part_of(key: str, index: int, count: int) -> ScriptPart:
    """Partie d'une réplique. Les scripts écrits avant les 3 parties (Problème, Preuve…) se
    rangent par leur place : la première ouvre, la dernière conclut."""
    if key in tuple(ScriptPart):
        return ScriptPart(key)
    if index == 0:
        return ScriptPart.HOOK
    return ScriptPart.CTA if index == count - 1 else ScriptPart.BODY


def in_order(parts: Sequence[ScriptPart]) -> bool:
    """Hook, puis Body, puis CTA."""
    order = [list(ScriptPart).index(part) for part in parts]
    return order == sorted(order)


def structure_problem(kind: ScriptKind, parts: Sequence[ScriptPart]) -> str | None:
    """Ce qui ne va pas dans le découpage d'une version écrite par l'IA."""
    hook, body, cta = ScriptPart
    if len(parts) < MIN_BEATS or [*parts] != [hook, *[body] * (len(parts) - 2), cta]:
        return "il faut un Hook, puis le Body, puis un CTA"
    if kind in SOLO and len(parts) != len(ScriptPart):
        return "une seule voix parle : 3 répliques exactement (Hook, Body, CTA)"
    return None


def allowed_roles(kind: ScriptKind, role_keys: Sequence[str]) -> tuple[str, ...]:
    """Valeurs permises pour speaker_role, en plus de NULL (voix off)."""
    if kind is ScriptKind.VOICEOVER:
        return ()
    if kind is ScriptKind.VOICE and not role_keys:
        return tuple(VOICE_PARTIES)
    return tuple(role_keys)
