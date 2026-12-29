"""Gabarits des images de référence (references/*.md), relus en revue de code.

La 1re ligne porte la version ; les accolades sont remplies par le code.
"""

import re
from functools import cache
from pathlib import Path

FOLDER = Path(__file__).parent / "references"


@cache
def _template(name: str) -> str:
    """Texte du gabarit, sans sa ligne de version. Lu une fois par processus."""
    return (FOLDER / f"{name}.md").read_text(encoding="utf-8").split("\n", 1)[1].strip()


def fill(name: str, **values: str) -> str:
    """Le gabarit rempli. Une accolade sans valeur est une erreur (KeyError)."""
    return re.sub(r"\{(\w+)\}", lambda found: values[found[1]].strip(), _template(name))
