"""Écriture des versions par l'IA : un gabarit par type de script, un schéma de sortie commun."""

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from app.modules.ai_gateway.errors import ProviderFailed
from app.modules.ai_gateway.interfaces import LLMMessage, LLMProvider
from app.modules.catalog.rules import ScriptKind
from app.modules.creative.context import Brief, problems
from app.modules.creative.examples import example
from app.modules.creative.rules import (
    BEAT_KEY_MAX,
    DIRECTION_MAX,
    HOOK_COUNT,
    MAX_BEATS,
    MAX_VERSIONS,
    MIN_BEATS,
    MIN_VERSIONS,
    NAME_MAX,
    SUMMARY_MAX,
    TEXT_MAX,
)

PROMPTS = Path(__file__).parent / "prompts"
HOOK_MAX = 120


# ── Schéma de sortie ────────────────────────────────────────────────────────


class Beat(BaseModel):
    key: str = Field(min_length=1, max_length=BEAT_KEY_MAX)
    speaker_role: str | None
    text: str = Field(min_length=1, max_length=TEXT_MAX)
    direction: str | None = Field(max_length=DIRECTION_MAX)


class Version(BaseModel):
    name: str = Field(min_length=1, max_length=NAME_MAX)
    summary: str = Field(max_length=SUMMARY_MAX)
    beats: list[Beat] = Field(min_length=MIN_BEATS, max_length=MAX_BEATS)


class Draft(BaseModel):
    """Sortie commune à tous les gabarits."""

    versions: list[Version] = Field(min_length=MIN_VERSIONS, max_length=MAX_VERSIONS)
    hooks: list[str] = Field(min_length=HOOK_COUNT, max_length=HOOK_COUNT)


def draft_model(brief: Brief) -> type[Draft]:
    """Le schéma Draft, où speaker_role n'accepte que les rôles du Studio (ou null).

    L'exemple qu'il porte sert au mode factice (FakeLLM) ; il n'est jamais envoyé à l'IA."""
    role: Any = Literal[brief.allowed] | None if brief.allowed else None
    beat: Any = create_model("Beat", __base__=Beat, speaker_role=(role, ...))
    version: Any = create_model(
        "Version",
        __base__=Version,
        beats=(list[beat], Field(min_length=MIN_BEATS, max_length=MAX_BEATS)),
    )
    draft = create_model(
        "Draft",
        __base__=Draft,
        versions=(list[version], Field(min_length=MIN_VERSIONS, max_length=MAX_VERSIONS)),
    )
    config = ConfigDict(json_schema_extra={"examples": [example(brief)]})
    named: type[Draft] = type("Draft", (draft,), {"model_config": config, "__doc__": Draft.__doc__})
    return named


# ── Gabarits ────────────────────────────────────────────────────────────────


def _read(name: str) -> tuple[str, str]:
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    found = re.search(r"version:\s*(\w+)", text.splitlines()[0])
    return text, found.group(1) if found else "?"


@cache
def template(kind: ScriptKind) -> tuple[str, str]:
    """Texte du gabarit (règles communes + type de script) et sa version : « monologue.1+1 »."""
    rules, rules_version = _read("_regles")
    body, version = _read(kind.value)
    return f"{rules}\n\n{body}", f"{kind.value}.{version}+{rules_version}"


def messages(brief: Brief, feedback: list[str] | None = None) -> list[LLMMessage]:
    data = json.dumps(brief.to_prompt(), ensure_ascii=False, indent=1).replace("</brief>", "")
    ask = "Écris les versions du script et les 4 hooks de ce projet."
    result = [
        LLMMessage("system", template(brief.kind)[0]),
        LLMMessage("user", f"<brief>\n{data}\n</brief>\n\n{ask}"),
    ]
    if feedback:
        result.append(
            LLMMessage(
                "user",
                "Ta réponse précédente ne respectait pas les règles :\n- "
                + "\n- ".join(feedback)
                + "\nRécris toutes les versions et les hooks sans ces erreurs.",
            )
        )
    return result


# ── Contrôles ───────────────────────────────────────────────────────────────


def texts(draft: Draft) -> list[str]:
    return [*draft.hooks, *(b.text for v in draft.versions for b in v.beats)]


def check(brief: Brief, draft: Draft) -> list[str]:
    """Ce que le script ne doit jamais contenir : relancer l'IA si la liste n'est pas vide."""
    found = problems(brief, texts(draft))
    for version in draft.versions:
        for beat in version.beats:
            if beat.speaker_role is not None and beat.speaker_role not in brief.allowed:
                found.append(f"rôle inconnu « {beat.speaker_role} »")
    if brief.kind is ScriptKind.DIALOGUE:
        for version in draft.versions:
            if any(beat.speaker_role is None for beat in version.beats):
                found.append(f"{version.name} : chaque réplique doit être dite par un des hôtes")
    return found


@dataclass(frozen=True, slots=True)
class Written:
    draft: Draft
    model: str
    cost_usd: Decimal | None
    prompt_version: str


async def write(llm: LLMProvider, brief: Brief) -> Written:
    """Un appel, et un second si le premier enfreint les règles. Toujours en faute : échec."""
    schema = draft_model(brief)
    feedback: list[str] | None = None
    cost: Decimal | None = None
    for _ in range(2):
        result = await llm.complete(messages(brief, feedback), schema, temperature=0.8)
        if result.real_cost is not None:
            cost = (cost or Decimal(0)) + result.real_cost
        feedback = check(brief, result.output)
        if not feedback:
            return Written(
                draft=result.output,
                model=result.model,
                cost_usd=cost,
                prompt_version=template(brief.kind)[1],
            )
    raise ProviderFailed(
        code="script_rules", retryable=False, detail="; ".join(feedback or [])[:500]
    )
