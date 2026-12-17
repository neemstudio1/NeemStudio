"""Vocabulaire du catalogue et étapes effectives d'un Studio : seul endroit où on les décide."""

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
    LLM = "llm"
    IMAGE = "image"
    VIDEO = "video"
    TTS = "tts"
    LIPSYNC = "lipsync"


class PricingUnit(StrEnum):
    PER_IMAGE = "per_image"
    PER_5S_VIDEO = "per_5s_video"
    PER_1000_CHARS = "per_1000_chars"
    PER_1000_TOKENS = "per_1000_tokens"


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

# Studio dont le profil sert aux Studios sans profil dédié.
DEFAULT_PROFILE_STUDIO = "ugc"
# Studios audio-first : pas de références visuelles de personnage.
NO_REFS_STUDIOS = frozenset({"voice"})


def effective_steps(slug: str, steps: list[str], casting: Casting) -> list[ProjectStep]:
    """Étapes parcourues par un projet de ce Studio (règle stepsOf() du prototype).

    - strategy disparaît : le hook se choisit dans le Script ;
    - cast disparaît si le Studio n'a pas de casting ;
    - refs disparaît pour les Studios audio-first sans casting (Voice / WhatsApp) ;
    - edit devient preview (« Aperçu & Export »).
    """
    result: list[ProjectStep] = []
    for raw in steps:
        step = StudioStep(raw)
        if step is StudioStep.STRATEGY:
            continue
        if step is StudioStep.CAST and casting is Casting.NONE:
            continue
        if step is StudioStep.REFS and casting is Casting.NONE and slug in NO_REFS_STUDIOS:
            continue
        result.append(ProjectStep.PREVIEW if step is StudioStep.EDIT else ProjectStep(step.value))
    return result


def array_check_sql(column: str, enum: type[StrEnum]) -> str:
    """Contrainte CHECK : chaque élément du tableau appartient à l'énumération."""
    values = ", ".join(f"'{member.value}'" for member in enum)
    return f"{column} <@ ARRAY[{values}]::text[]"
