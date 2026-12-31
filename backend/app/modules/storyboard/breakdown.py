"""Du script aux vidéos : une par réplique, avec son déroulé minuté. Par l'IA, ou par le code si
elle échoue. Sans accès à la base.

L'IA dit ce qu'on voit pendant chaque morceau de la réplique ; cut() vérifie qu'elle n'a changé
aucun mot. Les secondes sont calculées ici, d'après le nombre de mots.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.ai_gateway.errors import ProviderFailed
from app.modules.ai_gateway.interfaces import LLMMessage, LLMProvider
from app.modules.creative.context import normalize
from app.modules.creative.rules import ScriptPart, words
from app.modules.storyboard import timeline
from app.modules.storyboard.rules import (
    CAMERA_MAX,
    DEFAULT_CAMERA,
    TITLE_MAX,
    CameraAngle,
    lasting_s,
)

RULES_FILE = Path(__file__).parent / "prompts" / "_plans.md"
ACTION_MAX = 400
# Déroulé écrit sans l'IA.
SPEAKING = "la personne parle à la caméra, naturellement"
SHOWING = "la personne parle à la caméra et montre le produit"
WITHOUT_ANYONE = "le produit, posé dans le décor"


@dataclass(frozen=True, slots=True)
class Line:
    """Une réplique : une vidéo."""

    beat_id: UUID
    part: ScriptPart
    speaker_role: str | None
    text: str
    direction: str | None


@dataclass(frozen=True, slots=True)
class Plan:
    """Une vidéo proposée, pas encore enregistrée. Son déroulé (`prompt`) dure lasting_s(text)."""

    beat_id: UUID
    title: str
    text: str
    camera: str
    angle: CameraAngle
    characters: list[str]
    shows_product: bool
    prompt: str


@dataclass(frozen=True, slots=True)
class Request:
    """Ce qu'il faut savoir : les répliques, les personnages et leur tenue, le produit, le décor."""

    lines: list[Line]
    # {clé: nom du rôle} ; vide : aucun personnage à l'image.
    roles: dict[str, str]
    product: dict[str, Any]
    studio: str
    # Prompt vidéo du Studio : image, jeu, déroulé, à éviter.
    style: str | None = None
    outfits: dict[str, str] = field(default_factory=dict)
    # {clé: nom, genre et âge du talent}. Le nom du rôle ne dit pas qui le joue : un homme peut
    # tenir celui de « Créatrice UGC ».
    people: dict[str, dict[str, Any]] = field(default_factory=dict)
    place: dict[str, str] = field(default_factory=dict)
    gesture: str | None = None


def cut(original: str, pieces: Sequence[str]) -> list[str] | None:
    """Le texte d'origine, coupé là où l'IA l'a coupé. None si elle a changé, ajouté ou oublié un
    mot. La ponctuation et les majuscules sont toujours celles d'origine."""
    tokens = [(token, len(normalize(token).split())) for token in original.split()]
    if normalize(original).split() != [w for p in pieces for w in normalize(p).split()]:
        return None
    result: list[str] = []
    at = 0
    for piece in pieces:
        wanted, taken = len(normalize(piece).split()), []
        # Un signe seul (« ! », « — ») ne compte aucun mot : il suit le mot qui le précède.
        while at < len(tokens) and (wanted > 0 or tokens[at][1] == 0):
            token, size = tokens[at]
            wanted -= size
            taken.append(token)
            at += 1
        if wanted:
            return None
        result.append(" ".join(taken))
    return result


# ── Sans IA ─────────────────────────────────────────────────────────────────


def simple(request: Request) -> list[Plan]:
    """Une vidéo par réplique, écrite par le code d'après les indications du script."""
    plans = []
    for index, line in enumerate(request.lines):
        shown = [line.speaker_role] if line.speaker_role in request.roles else []
        if not shown and line.speaker_role is None and len(request.roles) == 1:
            shown = list(request.roles)  # sa propre voix off : on continue de le voir
        product = bool(request.product) and index > 0
        generic = WITHOUT_ANYONE if not shown else SHOWING if product else SPEAKING
        action = " ".join((line.direction or generic).split())
        plans.append(
            Plan(
                beat_id=line.beat_id,
                title=str(line.part),
                text=line.text,
                camera=DEFAULT_CAMERA,
                angle=CameraAngle.EYE_LEVEL,
                characters=shown,
                shows_product=product,
                prompt=timeline.write(timeline.timed([action], [1], lasting_s(line.text))),
            )
        )
    return plans


# ── Avec l'IA ───────────────────────────────────────────────────────────────


class MomentOut(BaseModel):
    texte: str
    action: str = Field(min_length=1, max_length=ACTION_MAX)


class PlanOut(BaseModel):
    replique: int
    titre: str = Field(min_length=1, max_length=TITLE_MAX)
    camera: str = Field(min_length=1, max_length=CAMERA_MAX)
    angle: CameraAngle
    personnages: list[str]
    produit_visible: bool
    moments: list[MomentOut] = Field(min_length=1)


class Breakdown(BaseModel):
    """Sortie attendue de l'IA."""

    videos: list[PlanOut] = Field(min_length=1)


def _schema(request: Request) -> type[Breakdown]:
    """Le même schéma, avec un exemple pour le faux modèle des tests (jamais envoyé à l'IA)."""
    example: Any = {
        "videos": [
            {
                "replique": number,
                "titre": plan.title,
                "camera": plan.camera,
                "angle": plan.angle.value,
                "personnages": plan.characters,
                "produit_visible": plan.shows_product,
                "moments": [
                    {"texte": piece, "action": f"Moment {n} de la vidéo."}
                    for n, piece in enumerate(
                        timeline.spread(plan.text, [1.0] * max(1, lasting_s(plan.text) // 4)),
                        start=1,
                    )
                ],
            }
            for number, plan in enumerate(simple(request), start=1)
        ]
    }
    config = ConfigDict(json_schema_extra={"examples": [example]})
    named: type[Breakdown] = type(
        "Breakdown", (Breakdown,), {"model_config": config, "__doc__": Breakdown.__doc__}
    )
    return named


@cache
def rules() -> tuple[str, str]:
    """Les consignes et leur version. Lues une fois par processus."""
    text = RULES_FILE.read_text(encoding="utf-8")
    found = re.search(r"version:\s*(\w+)", text.splitlines()[0])
    return text, found.group(1) if found else "?"


def _speaker(request: Request, role: str | None) -> str:
    """Celui qui parle : le nom de son talent, sinon celui de son rôle."""
    if role is None:
        return "voix off"
    name: str = request.people.get(role, {}).get("nom") or request.roles.get(role, role)
    return name


def messages(request: Request, feedback: Sequence[str] = ()) -> list[LLMMessage]:
    demand = {
        "format": request.studio,
        "consignes_du_format": request.style,
        "produit": request.product or None,
        "geste": request.gesture,
        "decor": request.place or None,
        "personnages": [
            {
                "cle": key,
                "role": label,
                **request.people.get(key, {}),
                "tenue": request.outfits.get(key),
            }
            for key, label in request.roles.items()
        ],
        "repliques": [
            {
                "numero": number,
                "partie": line.part,
                "dite_par": _speaker(request, line.speaker_role),
                "duree_s": lasting_s(line.text),
                "texte": line.text,
                "indications": line.direction,
            }
            for number, line in enumerate(request.lines, start=1)
        ],
    }
    data = json.dumps(demand, ensure_ascii=False, indent=1).replace("</demande>", "")
    result = [
        LLMMessage("system", rules()[0]),
        LLMMessage(
            "user",
            f"<demande>\n{data}\n</demande>\n\nPrépare les {len(request.lines)} vidéos.",
        ),
    ]
    if feedback:
        result.append(
            LLMMessage(
                "user",
                "Ta réponse précédente ne respectait pas les règles :\n- "
                + "\n- ".join(feedback)
                + "\nRefais toutes les vidéos sans ces erreurs.",
            )
        )
    return result


def read(request: Request, answer: Breakdown) -> tuple[list[Plan], list[str]]:
    """Les vidéos de la réponse, et ses fautes (aucune : elle est gardée telle quelle)."""
    if [v.replique for v in answer.videos] != list(range(1, len(request.lines) + 1)):
        return [], [f"il faut une seule vidéo par réplique, de 1 à {len(request.lines)}"]
    plans: list[Plan] = []
    faults: list[str] = []
    for line, video in zip(request.lines, answer.videos, strict=True):
        pieces = cut(line.text, [m.texte for m in video.moments])
        if pieces is None:
            faults.append(
                f"réplique {video.replique} : les textes des moments mis bout à bout ne redonnent "
                "pas exactement son texte"
            )
            continue
        unknown = [key for key in video.personnages if key not in request.roles]
        if unknown:
            faults.append(f"personnage inconnu : {', '.join(unknown)}")
        moments = timeline.timed(
            [" ".join(m.action.split()) for m in video.moments],
            # Un moment sans parole compte pour un ou deux mots : une seconde environ.
            [max(words(piece), 2) for piece in pieces],
            lasting_s(line.text),
        )
        plans.append(
            Plan(
                beat_id=line.beat_id,
                title=video.titre.strip(),
                text=line.text,
                camera=video.camera.strip(),
                angle=video.angle,
                characters=list(dict.fromkeys(video.personnages)),
                shows_product=video.produit_visible and bool(request.product),
                prompt=timeline.write(moments),
            )
        )
    return plans, faults


@dataclass(frozen=True, slots=True)
class Written:
    plans: list[Plan]
    model: str
    cost_usd: Decimal | None
    prompt_version: str


async def write(llm: LLMProvider, request: Request) -> Written:
    """Fait écrire les vidéos par l'IA, en deux essais au plus."""
    schema = _schema(request)
    feedback: list[str] = []
    cost: Decimal | None = None
    for _ in range(2):
        result = await llm.complete(messages(request, feedback), schema, temperature=0.4)
        if result.real_cost is not None:
            cost = (cost or Decimal(0)) + result.real_cost
        plans, feedback = read(request, result.output)
        if not feedback:
            return Written(plans, result.model, cost, f"p{rules()[1]}")
    raise ProviderFailed(code="breakdown_rules", retryable=False, detail="; ".join(feedback)[:500])
