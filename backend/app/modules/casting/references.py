"""Prompts des images de référence : règles communes (prompts/_references.md) + la demande de
l'image + les consignes du Studio (studios.references_prompt). Sans accès à la base."""

import re
from functools import cache
from pathlib import Path

from app.modules.casting.rules import PACKSHOT, SET_IMAGE, TALENT_PRODUCT

RULES_FILE = Path(__file__).parent / "prompts" / "_references.md"
# Le packshot est carré-vertical ; le reste suit le ratio du projet.
PACKSHOT_RATIO = "4:5"


@cache
def rules() -> tuple[str, str]:
    """Règles communes (sans la ligne de version) et leur version. Lu une fois par processus."""
    lines = RULES_FILE.read_text(encoding="utf-8").splitlines()
    found = re.search(r"version:\s*(\w+)", lines[0])
    return "\n".join(lines[1:]).strip(), found.group(1) if found else "?"


def ask(
    kind: str,
    *,
    product: str | None = None,
    setting: str | None = None,
    city: str | None = None,
    identity: str | None = None,
) -> str:
    """Ce que doit montrer l'image, selon le type de génération."""
    if kind == PACKSHOT:
        return (
            f"Packshot propre du produit « {product} » : le produit seul, centré, sur un fond uni "
            "clair, lumière douce de studio, ombre légère. Reproduis exactement le produit des "
            "images de référence."
        )
    if kind == TALENT_PRODUCT:
        return (
            f"La personne de la première image de référence ({identity}) tient le produit "
            f"« {product} » des images suivantes, étiquette tournée vers l'objectif. Plan taille, "
            "face caméra, sourire naturel, décor simple et flou."
        )
    if kind == SET_IMAGE:
        where = f", à {city}" if city else ""
        return (
            f"Décor vide, sans aucune personne : « {setting} »{where}. Plan large, cadrage "
            "vertical, prêt à accueillir un personnage au premier plan."
        )
    raise ValueError(f"génération inconnue : {kind}")


def prompt(request: str, studio: str | None, studio_prompt: str | None) -> str:
    """Le prompt complet envoyé au modèle d'images."""
    common, _ = rules()
    text = f"{common}\n\n{request}"
    extra = (studio_prompt or "").strip()
    if extra:
        text += f"\n\nConsignes du Studio « {studio} » :\n{extra}"
    return text
