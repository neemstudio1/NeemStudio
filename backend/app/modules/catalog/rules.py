"""Vocabulaire du catalogue et étapes effectives d'un Studio : seul endroit où on les décide."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


class StudioCategory(StrEnum):
    PAID = "paid"
    ORGANIC = "organic"
    UGC = "ugc"
    PRODUCT = "product"
    STORY = "story"
    ANIM = "anim"


class StudioStep(StrEnum):
    """Étapes brutes d'un Studio (comme dans le prototype)."""

    PRODUCT = "product"
    STRATEGY = "strategy"
    SCRIPT = "script"
    CAST = "cast"
    REFS = "refs"
    BOARD = "board"
    GEN = "gen"
    EDIT = "edit"


class ProjectStep(StrEnum):
    """Étapes réellement parcourues par un projet : voir effective_steps()."""

    PRODUCT = "product"
    SCRIPT = "script"
    CAST = "cast"
    REFS = "refs"
    BOARD = "board"
    GEN = "gen"
    PREVIEW = "preview"


class Casting(StrEnum):
    NONE = "none"
    SINGLE = "single"
    DUO = "duo"
    ENSEMBLE = "ensemble"


class ScriptKind(StrEnum):
    MONOLOGUE = "monologue"
    DIALOGUE = "dialogue"
    INTERVIEW = "interview"
    SCENES = "scenes"
    VOICE = "voice"
    VOICEOVER = "voiceover"


class ModelKind(StrEnum):
    """Ce que fait un modèle. Un modèle qui a deux usages a deux lignes, avec le même nom."""

    LLM = "llm"  # textes : fiche produit, script
    IMAGE = "image"  # image créée à partir d'un texte seul
    IMAGE_EDIT = "image_edit"  # image créée à partir d'images de référence
    VIDEO_REF = "video_ref"  # plans vidéo, avec des images de référence
    TTS = "tts"
    LIPSYNC = "lipsync"


class PricingUnit(StrEnum):
    PER_IMAGE = "per_image"
    PER_SECOND = "per_second"
    PER_CALL = "per_call"
    PER_1000_CHARS = "per_1000_chars"
    PER_1000_TOKENS = "per_1000_tokens"


class VideoQuality(StrEnum):
    Q360 = "360p"
    Q480 = "480p"
    Q720 = "720p"
    Q1080 = "1080p"
    Q4K = "4k"


class ModelEnvironment(StrEnum):
    """Où un modèle est proposé : voir Settings.model_environment."""

    DEVELOPMENT = "development"
    PRODUCTION = "production"


# Le modèle qui porte ce badge est proposé d'office ; sinon, le moins cher.
RECOMMENDED = "Recommandé"


class FormatChannel(StrEnum):
    META = "meta"
    SOCIAL = "social"


class FormatMediaKind(StrEnum):
    IMAGE = "image"
    VIDEO = "video"
    CAROUSEL = "carousel"


# Catégories de formats, par canal (affichées comme filtres).
FORMAT_CATEGORIES: dict[FormatChannel, tuple[str, ...]] = {
    FormatChannel.META: ("static", "carousel", "short", "story", "remix"),
    FormatChannel.SOCIAL: ("trend", "story", "product", "format"),
}


@dataclass(frozen=True, slots=True)
class StepInfo:
    label: str
    description: str


PROJECT_STEPS: dict[ProjectStep, StepInfo] = {
    ProjectStep.PRODUCT: StepInfo("Produit", "Photos, fiche et objectif"),
    ProjectStep.SCRIPT: StepInfo("Script", "Hook et script"),
    ProjectStep.CAST: StepInfo("Casting", "Talents et voix"),
    ProjectStep.REFS: StepInfo("Références", "Personnage, produit, décors"),
    ProjectStep.BOARD: StepInfo("Storyboard", "Plans et caméra"),
    ProjectStep.GEN: StepInfo("Génération", "Vidéos par l'IA"),
    ProjectStep.PREVIEW: StepInfo("Aperçu & Export", "Montage, aperçu, export"),
}

SCRIPT_KIND_LABEL: dict[ScriptKind, str] = {
    ScriptKind.MONOLOGUE: "Monologue face caméra",
    ScriptKind.DIALOGUE: "Dialogue à deux voix",
    ScriptKind.INTERVIEW: "Questions / réponses",
    ScriptKind.SCENES: "Scènes & dialogues",
    ScriptKind.VOICE: "Conversation WhatsApp",
    ScriptKind.VOICEOVER: "Voix off + textes à l'écran",
}

# Studio (UGC Studio, id fixe de data/studios.yaml) dont le profil sert aux Studios sans profil.
DEFAULT_PROFILE_STUDIO_ID = uuid.UUID("7488fd1e-ede7-4405-956d-76c5a7c8529f")


def effective_steps(steps: list[str]) -> list[ProjectStep]:
    """Étapes parcourues par un projet de ce Studio (règle stepsOf() du prototype).

    - strategy disparaît : le hook se choisit dans le Script ;
    - edit devient preview (« Aperçu & Export »).
    """
    result: list[ProjectStep] = []
    for raw in steps:
        step = StudioStep(raw)
        if step is StudioStep.STRATEGY:
            continue
        result.append(ProjectStep.PREVIEW if step is StudioStep.EDIT else ProjectStep(step.value))
    return result


def nearest(durations: Sequence[int] | None, wanted: int) -> int:
    """La durée acceptée par un modèle vidéo la plus proche de celle voulue ; à égalité, la plus
    longue (le texte a le temps d'être dit). Sans liste, le modèle les accepte toutes."""
    if not durations:
        return wanted
    return min(durations, key=lambda d: (abs(d - wanted), -d))


def array_check_sql(column: str, enum: type[StrEnum]) -> str:
    """Contrainte CHECK : chaque élément du tableau appartient à l'énumération."""
    values = ", ".join(f"'{member.value}'" for member in enum)
    return f"{column} <@ ARRAY[{values}]::text[]"
