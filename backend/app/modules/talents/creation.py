"""Création d'un talent (étape Casting) : la fiche écrite par l'IA, les prompts des images et
les voix proposées. Sans accès à la base ni au stockage : le job talent.create (handlers.py)
appelle ces fonctions, puis enregistre.

Parcours du job :

    1. write()          l'IA écrit la fiche (nom, ville, style, identity_prompt…) à partir de
                        la demande, avec les règles communes (prompts/_creation.md) et les
                        consignes du Studio (studios.casting_prompt) ;
    2. portrait_prompt() puis view_prompt() : le portrait, puis les 4 vues de la fiche
                        personnage, chacune avec le portrait comme image de référence ;
    3. propose_voices() les 3 voix du catalogue (data/voices.yaml) les plus proches.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Annotated, Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.ai_gateway.interfaces import LLMMessage, LLMProvider
from app.modules.talents.rules import (
    AGE_MAX,
    AGE_MIN,
    LANGUAGES_MAX,
    TAGS_MAX,
    VIEWS,
    VOICE_PROPOSALS,
    Gender,
    TalentSlot,
    TalentTag,
)
from app.modules.talents.schemas import TalentCreate

RULES_FILE = Path(__file__).parent / "prompts" / "_creation.md"
VOICES_FILE = Path(__file__).parent / "data" / "voices.yaml"

Language = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]


# ── Fiche écrite par l'IA ───────────────────────────────────────────────────


class TalentDraft(BaseModel):
    """Ce que l'IA doit renvoyer : la fiche complète du talent."""

    name: str = Field(min_length=1, max_length=80)
    gender: Gender
    age: int = Field(ge=AGE_MIN, le=AGE_MAX)
    city: str = Field(min_length=1, max_length=80)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    role_label: str = Field(min_length=1, max_length=80)
    style: str = Field(min_length=1, max_length=200)
    personality: str = Field(min_length=1, max_length=200)
    languages: list[Language] = Field(min_length=1, max_length=LANGUAGES_MAX)
    tags: list[TalentTag] = Field(min_length=1, max_length=TAGS_MAX)
    identity_prompt: str = Field(min_length=40, max_length=1200)


def example(request: TalentCreate) -> dict[str, Any]:
    """Fiche d'exemple fidèle à la demande : seulement pour le faux modèle des tests (jamais
    envoyée à une vraie IA, http_llm.strict_schema la retire)."""
    gender = request.gender or Gender.FEMALE
    woman = gender is Gender.FEMALE
    return {
        "name": "Rachida M." if woman else "Koffi M.",
        "gender": gender.value,
        "age": request.age or 28,
        "city": request.city or "Cotonou",
        "country": "BJ",
        "role_label": "Coiffeuse" if woman else "Commerçant",
        "style": request.style or "Pagne wax coloré, foulard assorti",
        "personality": request.personality or "Joyeuse, rit facilement",
        "languages": ["FR", "Fon"],
        "tags": ["ugc"],
        "identity_prompt": (
            f"West African {'woman' if woman else 'man'} in late twenties, deep brown skin, "
            "round face, warm dark eyes, short neat braids. Default outfit: colorful wax print "
            "top, small gold earrings."
        ),
    }


def draft_model(request: TalentCreate) -> type[TalentDraft]:
    """Le schéma TalentDraft, avec l'exemple de cette demande (pour le faux modèle)."""
    config = ConfigDict(json_schema_extra={"examples": [example(request)]})
    named: type[TalentDraft] = type(
        "TalentDraft", (TalentDraft,), {"model_config": config, "__doc__": TalentDraft.__doc__}
    )
    return named


@cache
def rules() -> tuple[str, str]:
    """Règles communes et leur version (1re ligne : « <!-- version: 1 … -->»). Lu une fois par
    processus : après une modification, redémarrer l'API et le worker."""
    text = RULES_FILE.read_text(encoding="utf-8")
    found = re.search(r"version:\s*(\w+)", text.splitlines()[0])
    return text, found.group(1) if found else "?"


def instructions(studio: str | None, studio_prompt: str | None) -> tuple[str, str]:
    """Règles communes + consignes du Studio du projet (studios.casting_prompt), et leur
    version : « c1-1a2b3c4d », ou « c1-aucun » sans consignes de Studio."""
    common, version = rules()
    extra = (studio_prompt or "").strip()
    if not extra:
        return common, f"c{version}-aucun"
    digest = hashlib.sha256(extra.encode()).hexdigest()[:8]
    return f"{common}\n\nConsignes du Studio « {studio} » :\n\n{extra}", f"c{version}-{digest}"


def messages(
    request: TalentCreate, studio: str | None, studio_prompt: str | None
) -> list[LLMMessage]:
    """Consignes (« system ») puis la demande du client en JSON entre <demande> (« user »)."""
    asked = request.model_dump(mode="json", exclude={"project_id"}, exclude_none=True)
    data = json.dumps(asked, ensure_ascii=False, indent=1).replace("</demande>", "")
    return [
        LLMMessage("system", instructions(studio, studio_prompt)[0]),
        LLMMessage("user", f"<demande>\n{data}\n</demande>\n\nCrée la fiche de ce talent."),
    ]


@dataclass(frozen=True, slots=True)
class Written:
    draft: TalentDraft
    model: str
    cost_usd: Decimal | None
    prompt_version: str


async def write(
    llm: LLMProvider, request: TalentCreate, studio: str | None, studio_prompt: str | None
) -> Written:
    """Fait écrire la fiche par l'IA. Ce que le client a précisé (genre, âge, ville, style,
    personnalité) l'emporte toujours sur ce que l'IA aurait changé."""
    result = await llm.complete(
        messages(request, studio, studio_prompt), draft_model(request), temperature=0.9
    )
    fixed = {
        name: value
        for name, value in request.model_dump(
            include={"gender", "age", "city", "style", "personality"}
        ).items()
        if value is not None
    }
    draft = result.output.model_copy(update=fixed)
    return Written(
        draft=draft,
        model=result.model,
        cost_usd=result.real_cost,
        prompt_version=instructions(studio, studio_prompt)[1],
    )


# ── Images ──────────────────────────────────────────────────────────────────

# Ratio de chaque image : vertical comme les pubs, en pied plus haut encore.
RATIO = {TalentSlot.PORTRAIT: "4:5", TalentSlot.FULL_BODY: "9:16"}
DEFAULT_RATIO = "4:5"
_FRAMING = {
    TalentSlot.FACE: "Close-up of the face, looking straight at the camera, neutral expression.",
    TalentSlot.THREE_QUARTER: "Head and shoulders, body turned 45 degrees, three-quarter view.",
    TalentSlot.PROFILE: "Head and shoulders, strict side profile facing left.",
    TalentSlot.FULL_BODY: "Full body standing, facing the camera, whole outfit and shoes visible.",
}
_LOOK = (
    "Photorealistic photo, natural skin texture, soft daylight, plain light grey background. "
    "No text, no logo, no watermark."
)


def ratio_of(slot: TalentSlot) -> str:
    return RATIO.get(slot, DEFAULT_RATIO)


def portrait_prompt(draft: TalentDraft) -> str:
    """Le portrait affiché partout : il fixe le visage pour toutes les images suivantes."""
    return (
        f"{draft.identity_prompt} Head and shoulders portrait, facing the camera, gentle "
        f"natural smile. {_LOOK}"
    )


def view_prompt(draft: TalentDraft, slot: TalentSlot) -> str:
    """Une vue de la fiche personnage, avec le portrait en image de référence."""
    if slot not in VIEWS:
        raise ValueError(f"pas une vue de la fiche : {slot}")
    return (
        "The same person as in the reference image: identical face, skin tone, hairstyle and "
        f"outfit. {draft.identity_prompt} {_FRAMING[slot]} {_LOOK}"
    )


# ── Voix proposées ──────────────────────────────────────────────────────────


class Voice(BaseModel):
    """Une voix du catalogue data/voices.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=80)
    name: str = Field(max_length=60)
    label: str = Field(max_length=60)
    gender: Gender
    age: int = Field(ge=AGE_MIN, le=AGE_MAX)
    language: str = Field(pattern=r"^(fr|en)$")


@cache
def load_voices() -> tuple[Voice, ...]:
    raw = yaml.safe_load(VOICES_FILE.read_text(encoding="utf-8"))
    voices = tuple(Voice.model_validate(row) for row in raw["voices"])
    if len({v.id for v in voices}) != len(voices):
        raise ValueError("voices.yaml : deux voix ont le même id")
    return voices


def find_voice(voice_id: str) -> Voice | None:
    return next((v for v in load_voices() if v.id == voice_id), None)


def language_of(languages: list[str]) -> str:
    """Langue de la voix : anglais si la 1re langue du talent est l'anglais."""
    return "en" if languages and languages[0].strip().upper() == "EN" else "fr"


def propose_voices(gender: Gender, age: int, language: str) -> list[Voice]:
    """Les voix les plus proches : même genre d'abord, puis même langue, puis l'âge le plus
    proche."""
    ranked = sorted(
        load_voices(),
        key=lambda v: (v.gender is not gender, v.language != language, abs(v.age - age), v.name),
    )
    return ranked[:VOICE_PROPOSALS]
