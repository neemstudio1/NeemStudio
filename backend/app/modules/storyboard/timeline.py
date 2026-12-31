"""Déroulé d'une vidéo : ce qu'on voit, seconde par seconde. Sans accès à la base.

Il s'écrit une ligne par moment : « 0 à 4 s : elle montre le produit à la caméra ». Les paroles n'y
sont pas : elles viennent du texte du plan, réparti sur les moments par speech(). Changer le texte
ou la durée ne laisse donc jamais une ancienne phrase dans le prompt.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import accumulate, pairwise

_LINE = re.compile(r"^(\d+)\s*(?:à|-|\u2013)\s*(\d+)\s*s\s*:\s*(.+)$")


@dataclass(frozen=True, slots=True)
class Moment:
    start: int
    end: int
    action: str


def read(text: str) -> list[Moment]:
    """Les moments d'un déroulé ; vide s'il est écrit autrement (texte libre du client)."""
    moments = []
    for line in filter(None, (raw.strip() for raw in text.splitlines())):
        found = _LINE.match(line)
        if found is None:
            return []
        moments.append(Moment(int(found[1]), int(found[2]), found[3].strip()))
    ordered = all(m.start < m.end for m in moments) and all(
        a.end <= b.start for a, b in pairwise(moments)
    )
    return moments if ordered else []


def write(moments: Sequence[Moment]) -> str:
    return "\n".join(f"{m.start} à {m.end} s : {m.action}" for m in moments)


def timed(actions: Sequence[str], weights: Sequence[float], duration: int) -> list[Moment]:
    """Ces actions sur toute la durée, chacune selon son poids et une seconde au moins. Plus
    d'actions que de secondes : les dernières se rejoignent."""
    if len(actions) > duration:
        kept = duration - 1
        actions = [*actions[:kept], " ; ".join(actions[kept:])]
        weights = [*weights[:kept], sum(weights[kept:])]
    total = sum(weights) or 1
    ends: list[int] = []
    for number, reached in enumerate(accumulate(weights), start=1):
        lowest = (ends[-1] if ends else 0) + 1
        highest = duration - (len(actions) - number)
        ends.append(min(max(round(duration * reached / total), lowest), highest))
    ends[-1] = duration
    return [
        Moment(start, end, action)
        for (start, end), action in zip(pairwise([0, *ends]), actions, strict=True)
    ]


def rescale(text: str, duration: int) -> str:
    """Le même déroulé sur une autre durée. Un texte libre ne change pas."""
    moments = read(text)
    if not moments or moments[-1].end == duration:
        return text
    return write(
        timed([m.action for m in moments], [float(m.end - m.start) for m in moments], duration)
    )


def spread(text: str, weights: Sequence[float]) -> list[str]:
    """Le texte en autant de morceaux que de poids, coupés de préférence en fin de phrase, sinon à
    une virgule. Moins de mots que de morceaux : les derniers sont vides."""
    tokens, count = text.split(), len(weights)
    total = sum(weights) or 1
    cuts = [0]
    for number, reached in enumerate(list(accumulate(weights))[:-1], start=1):
        low, high = cuts[-1] + 1, len(tokens) - (count - number)
        if low > high:
            cuts.append(min(cuts[-1] + 1, len(tokens)))
            continue
        target = len(tokens) * reached / total
        size = len(tokens) / count

        def distance(at: int, target: float = target, size: float = size) -> float:
            end = tokens[at - 1].rstrip("»\"') ")
            bonus = 0.6 if end.endswith((".", "!", "?", "…")) else 0.3 if end[-1:] in ",;:" else 0
            return abs(at - target) - bonus * size

        cuts.append(min(range(low, high + 1), key=distance))
    cuts.append(len(tokens))
    return [" ".join(tokens[a:b]) for a, b in pairwise(cuts)]


def speech(moments: Sequence[Moment], text: str) -> list[str]:
    """Ce qui est dit pendant chaque moment."""
    return spread(text, [float(m.end - m.start) for m in moments])
