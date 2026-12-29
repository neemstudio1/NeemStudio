"""Création d'un personnage : la fiche écrite par l'IA et les prompts des images. Sans accès à la
base ni au stockage : les jobs talent.portrait et talent.sheet (handlers.py) appellent ces
fonctions, puis enregistrent.

    1. write()            l'IA écrit la fiche (nom, ville, tenue, identity_prompt…) à partir de la
                          demande, avec les règles communes (prompts/_creation.md) et les consignes
                          du Studio (studios.casting_prompt) ;
    2. portrait_prompt()  le portrait, que le client garde ou régénère ;
    3. sheet_prompt()     la fiche complète, avec le portrait comme image de référence.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.modules.ai_gateway.interfaces import LLMMessage, LLMProvider
from app.modules.talents.rules import (
    AGE_MAX,
    AGE_MIN,
    TAGS_MAX,
    Gender,
    TalentTag,
)
from app.modules.talents.schemas import TalentCreate
from app.prompts import fill

RULES_FILE = Path(__file__).parent / "prompts" / "_creation.md"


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
    tags: list[TalentTag] = Field(min_length=1, max_length=TAGS_MAX)
    identity_prompt: str = Field(min_length=40, max_length=1200)


def example(request: TalentCreate) -> dict[str, Any]:
    """Fiche d'exemple fidèle à la demande : seulement pour le faux modèle des tests (jamais
    envoyée à une vraie IA, http_llm.strict_schema la retire)."""
    gender = request.gender or Gender.FEMALE
    woman = gender is Gender.FEMALE
    return {
        "name": request.name or ("Rachida M." if woman else "Koffi M."),
        "gender": gender.value,
        "age": request.age or 28,
        "city": request.city or "Cotonou",
        "country": "BJ",
        "role_label": "Coiffeuse" if woman else "Commerçant",
        "style": request.style or "Chemisier jaune uni, jupe longue marron, sandales",
        "personality": request.personality or "Joyeuse, rit facilement",
        "tags": ["ugc"],
        "identity_prompt": (
            f"a {request.age or 28}-year-old West African {'woman' if woman else 'man'} with deep "
            "brown skin, a round face, warm dark eyes and short neat hair"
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
    data = json.dumps(request.asked(), ensure_ascii=False, indent=1).replace("</demande>", "")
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
    """Fait écrire la fiche par l'IA. Ce que le client a précisé (nom, genre, âge, ville,
    style, personnalité) l'emporte toujours sur ce que l'IA aurait changé."""
    result = await llm.complete(
        messages(request, studio, studio_prompt), draft_model(request), temperature=0.9
    )
    fixed = {
        name: value
        for name, value in request.model_dump(
            include={"name", "gender", "age", "city", "style", "personality"}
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

PORTRAIT_RATIO = "3:4"
SHEET_RATIO = "16:9"
# Le portrait ne sert qu'au visage : la tenue arrive avec la fiche.
SIMPLE_TOP = "a plain white crew-neck t-shirt"


def photo_identity(gender: Gender, age: int) -> str:
    """Personnage venu d'une vraie photo : elle seule dit à quoi il ressemble. L'IA qui écrit la
    fiche ne la voit pas ; sa description contredirait le visage."""
    who = "woman" if gender is Gender.FEMALE else "man"
    return f"the {who} in the reference photo, about {age} years old"


def portrait_prompt(identity: str) -> str:
    """Le portrait affiché partout : il fixe le visage pour toutes les images suivantes."""
    return fill("portrait", identity_prompt=identity.rstrip(". "), simple_top=SIMPLE_TOP)


def sheet_prompt(identity: str, outfit: str) -> str:
    """La fiche complète, avec le portrait en image de référence."""
    return fill("persona_sheet", identity_prompt=identity.rstrip(". "), outfit=outfit.rstrip(". "))
