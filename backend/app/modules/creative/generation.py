"""Étape Script : l'IA écrit les versions du script et les 4 hooks.

Parcours (appelé par handlers.generate) :

    1. template()  lit les consignes : prompts/_regles.md (communes) + prompts/<type>.md
                   (monologue, dialogue…), deux fichiers versionnés ;
    2. messages()  construit ce qu'on envoie : consignes (message « system ») + brief du projet
                   (message « user ») préparé par context.build ;
    3. write()     envoie à l'IA choisie dans .env (AI_LLM), contrôle la réponse avec check()
                   et redemande une fois si elle enfreint les règles ;
    4. le service enregistre ensuite les versions (tables scripts et script_beats).

Ce fichier ne sait pas quelle IA répond : il passe par ai_gateway (get_llm).
"""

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

# Dossier des consignes. Des fichiers du dépôt, pas une table : relus en revue de code, et leur
# version est notée sur chaque version de script (scripts.prompt_version).
PROMPTS = Path(__file__).parent / "prompts"


# ── Schéma de sortie ────────────────────────────────────────────────────────
# L'IA doit répondre un JSON de cette forme exacte, quel que soit le type de script. La
# passerelle envoie ce schéma au fournisseur et vérifie la réponse.


class Beat(BaseModel):
    """Une réplique : son rôle dans le récit (key), qui parle, ce qui est dit, ce qu'on voit."""

    key: str = Field(min_length=1, max_length=BEAT_KEY_MAX)
    speaker_role: str | None
    text: str = Field(min_length=1, max_length=TEXT_MAX)
    direction: str | None = Field(max_length=DIRECTION_MAX)


class Version(BaseModel):
    """Une version complète du script, avec un nom court et un résumé d'une phrase."""

    name: str = Field(min_length=1, max_length=NAME_MAX)
    summary: str = Field(max_length=SUMMARY_MAX)
    beats: list[Beat] = Field(min_length=MIN_BEATS, max_length=MAX_BEATS)


class Draft(BaseModel):
    """Sortie commune à tous les gabarits."""

    versions: list[Version] = Field(min_length=MIN_VERSIONS, max_length=MAX_VERSIONS)
    hooks: list[str] = Field(min_length=HOOK_COUNT, max_length=HOOK_COUNT)


def draft_model(brief: Brief) -> type[Draft]:
    """Le schéma Draft, adapté au Studio du projet.

    speaker_role n'y accepte que les clés des rôles du Studio (« host », ou « h1 » et « h2 »…)
    ou null (voix off) : l'IA ne peut pas inventer un personnage. Le schéma porte aussi un
    exemple de réponse, utilisé seulement par le faux modèle des tests ; il n'est jamais
    envoyé à une vraie IA (http_llm.strict_schema le retire).
    """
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
    """Texte d'un fichier de consignes et sa version (1re ligne : « <!-- version: 1 -->»)."""
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    found = re.search(r"version:\s*(\w+)", text.splitlines()[0])
    return text, found.group(1) if found else "?"


@cache
def template(kind: ScriptKind) -> tuple[str, str]:
    """Consignes d'un type de script : règles communes + consignes du type, et leur version.

    La version combine les deux fichiers : « monologue.1+1 » = monologue.md en version 1,
    _regles.md en version 1. Lu une seule fois par processus (@cache) : après une
    modification, redémarrer l'API et le worker.
    """
    rules, rules_version = _read("_regles")
    body, version = _read(kind.value)
    return f"{rules}\n\n{body}", f"{kind.value}.{version}+{rules_version}"


def messages(brief: Brief, feedback: list[str] | None = None) -> list[LLMMessage]:
    """Construit les messages envoyés à l'IA.

    - « system » : les consignes du type de script ;
    - « user »   : le brief du projet en JSON, entre balises <brief> (fiche produit vérifiée,
      marché, langue, offre, durée, rôles), puis la demande ;
    - au 2e essai seulement, un dernier message liste les fautes du 1er (feedback).
    """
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
    """Tous les textes écrits par l'IA : les hooks et chaque réplique de chaque version."""
    return [*draft.hooks, *(b.text for v in draft.versions for b in v.beats)]


def check(brief: Brief, draft: Draft) -> list[str]:
    """Liste les fautes de la réponse ; vide si tout est correct.

    - une allégation exclue ou un prix non confirmé dans un texte (context.problems) ;
    - un rôle qui n'est pas celui du Studio ;
    - pour un dialogue, une réplique sans hôte (chacune doit être dite par h1 ou h2).
    """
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
    """Ce que renvoie write() : les versions, le modèle qui les a écrites, le coût en dollars
    (None si le fournisseur ne le donne pas) et la version des consignes."""

    draft: Draft
    model: str
    cost_usd: Decimal | None
    prompt_version: str


async def write(llm: LLMProvider, brief: Brief) -> Written:
    """Fait écrire le script par l'IA, en deux essais au plus.

    1er essai : la demande normale. Si check() trouve des fautes, 2e essai avec la liste des
    fautes. Toujours en faute : erreur script_rules, le job échoue et rien n'est enregistré.
    temperature=0.8 : des versions variées d'une génération à l'autre.
    """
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
