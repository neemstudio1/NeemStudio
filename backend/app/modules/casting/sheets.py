"""Fiches de référence : les petits textes demandés à l'IA et les prompts des images. Sans accès à
la base ni au stockage : les jobs refs.* (handlers.py) appellent ces fonctions.

Chaque prompt est un gabarit de app/prompts/references/ dont les accolades sont remplies ici :

- produit : le modèle de texte décrit l'objet d'après sa fiche ; la photo dit le reste ;
- décor : un seul lieu par vidéo, choisi par le client parmi trois. Ils viennent du produit et du
  script ; le Studio ne donne que le style des images ;
- taille : le modèle de texte regarde la photo et estime les mesures, que le client n'a jamais à
  donner, puis les compare au corps. La même phrase resservira mot pour mot dans les plans.
"""

import json
import re
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.modules.ai_gateway.interfaces import LLMMessage
from app.modules.casting.rules import OUTFIT_MAX, PLACES
from app.modules.products.rules import SIZE_MAX_CM
from app.prompts import fill

FOLDER = Path(__file__).parent / "prompts"


def _no_digit(text: str) -> str:
    if any(c.isdigit() for c in text):
        raise ValueError("aucun chiffre attendu")
    return text


# Un morceau de phrase, posé dans un gabarit qui met la ponctuation.
Piece = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=400),
    AfterValidator(lambda text: text.rstrip(". ")),
]


def _example(text: str) -> Any:
    """Exemple d'un champ, pour le faux modèle des tests (jamais envoyé à une vraie IA)."""
    return Field(examples=[text])


# ── Ce que l'IA renvoie ─────────────────────────────────────────────────────


class ProductLook(BaseModel):
    """Ce que la photo montre, dit en mots."""

    product_description: Piece = _example("a face serum in its bottle")
    key_detail: Piece = _example("the front label")
    material_or_closure: Piece = _example("the cap and neck")


class Place(BaseModel):
    """Un lieu proposé pour le décor : tout ce qui doit rester fixe sous les six angles."""

    titre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = (
        _example("Salle de bain claire, Cocody")
    )
    lieu: Piece = _example("petite salle de bain d'un appartement d'Abidjan, 2 m sur 3 m")
    cote_a: Piece = _example("carrelage blanc et lavabo")
    cote_b: Piece = _example("fenêtre à persiennes")
    cote_c: Piece = _example("douche et rideau uni")
    cote_d: Piece = _example("porte en bois clair")
    objets_locaux: Piece = _example("seau bleu sous le lavabo, filet de lavage à la douche")
    zone_action: Piece = _example("le lavabo")
    deuxieme_zone: Piece = _example("le rebord de la fenêtre")
    lumiere: Piece = _example("matin, soleil doux par la fenêtre")


class ProposedPlaces(BaseModel):
    """Trois lieux où l'on se sert vraiment du produit."""

    # Demandé en premier : l'IA dit où le produit s'utilise avant de proposer un lieu.
    usage: Piece = _example("le matin et le soir, devant le lavabo, pour prendre soin de sa peau")
    lieux: list[Place] = Field(min_length=PLACES, max_length=PLACES)


class Outfit(BaseModel):
    """La tenue d'un personnage, du début à la fin de la vidéo."""

    role: str = _example("host")
    tenue: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=OUTFIT_MAX),
        AfterValidator(lambda text: text.rstrip(". ")),
    ] = _example("débardeur en coton blanc, short de maison bleu, pieds nus")


class ProposedOutfits(BaseModel):
    tenues: list[Outfit] = Field(min_length=1)


def _cm(example: float) -> Any:
    return Field(ge=0.1, le=SIZE_MAX_CM, examples=[example])


class SizeLook(BaseModel):
    """La taille du produit, lue sur sa photo, comparée au corps, et comment on le tient."""

    # Demandé en premier : l'IA dit ce qui la guide avant de donner les mesures.
    indices: Piece = _example("flacon de 30 ml avec pipette, taille habituelle de ce format")
    hauteur_cm: float = _cm(15)
    largeur_cm: float = _cm(5)
    reperes: Annotated[Piece, AfterValidator(_no_digit)] = _example(
        "de la base de la paume au bout du majeur, plus étroit que la paume"
    )
    position: Annotated[Piece, AfterValidator(_no_digit)] = _example(
        "d'une main à hauteur du nombril"
    )
    geste_exact: Annotated[Piece, AfterValidator(_no_digit)] = _example(
        "dépose une goutte sur sa joue du bout des doigts"
    )


# ── Demandes à l'IA qui écrit ───────────────────────────────────────────────


@cache
def _rules(name: str) -> str:
    """Consignes, sans la ligne de version. Lu une fois par processus."""
    return (FOLDER / f"{name}.md").read_text(encoding="utf-8").split("\n", 1)[1].strip()


def messages(name: str, tag: str, data: dict[str, Any], *images: bytes) -> list[LLMMessage]:
    """Consignes (« system ») puis les données en JSON entre balises (« user »), et les images."""
    kept = {key: value for key, value in data.items() if value not in (None, "", [], {})}
    text = json.dumps(kept, ensure_ascii=False, indent=1).replace(f"</{tag}>", "")
    return [
        LLMMessage("system", _rules(name)),
        LLMMessage("user", f"<{tag}>\n{text}\n</{tag}>", images),
    ]


_MEASURE = re.compile(
    r"\d\s?(?:cm|mm|m|ml|cl|l|g|kg|oz|inch(?:es)?|in|pouces?|litres?|grammes?)\b", re.IGNORECASE
)


def size_hints(page: str | None) -> list[str]:
    """Les lignes de la page du produit qui donnent une mesure ou une contenance."""
    lines = (line.strip() for line in (page or "").splitlines())
    return list(dict.fromkeys(line[:200] for line in lines if _MEASURE.search(line)))[:15]


# ── Prompts des images ──────────────────────────────────────────────────────


def number(value: Decimal | float, *, comma: bool = True) -> str:
    """15.0 → « 15 » ; 6.5 → « 6,5 » (ou « 6.5 » en anglais)."""
    text = f"{Decimal(str(value)):.1f}".removesuffix(".0")
    return text.replace(".", ",") if comma else text


def rounded(value: float) -> Decimal:
    """En cm, avec une décimale au plus."""
    return Decimal(str(round(value, 1)))


def size_label(height: Decimal | None, width: Decimal | None) -> str | None:
    """Nom de la fiche de taille. Il porte la taille du produit : si elle change, la fiche n'est
    plus à jour."""
    if height is None or width is None:
        return None
    return f"Taille estimée : {number(height)} cm de haut, {number(width)} cm de large"


def size_sentence(height: Decimal, width: Decimal, words: SizeLook) -> str:
    """La phrase de taille, reprise mot pour mot dans tous les plans."""
    return (
        f"Le produit mesure environ {number(height)} cm de haut et {number(width)} cm de large, "
        f"{words.reperes}."
    )


def product_prompt(look: ProductLook, height: Decimal | None, width: Decimal | None) -> str:
    size = ""
    if height is not None and width is not None:
        size = (
            f"Real size: {number(height, comma=False)} cm high, "
            f"{number(width, comma=False)} cm wide."
        )
    return fill("product_sheet", **look.model_dump(), real_size=size).replace("  ", " ")


def studio_style(studio_prompt: str | None) -> str | None:
    """Le style des images du Studio : la première ligne de ses consignes. Les suivantes parlent du
    produit et des décors habituels du format, qui feraient oublier le produit de cette vidéo."""
    return next((line.strip() for line in (studio_prompt or "").splitlines() if line.strip()), None)


def set_prompt(place: Place, studio_prompt: str | None) -> str:
    """Le lieu choisi, puis le style du Studio."""
    text = fill("set_sheet", **place.model_dump(exclude={"titre"}))
    style = studio_style(studio_prompt)
    if style is None:
        return text
    return f"{text}\n\nStyle des images, sans changer le lieu ni la lumière décrits : {style}"


def scale_prompt(sentence: str, position: str, gesture: str) -> str:
    return fill("scale_sheet", phrase_de_taille=sentence, position=position, geste_exact=gesture)
