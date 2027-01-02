"""Sous-titres : le texte d'un plan en lignes de 2 à 4 mots, calées sur la voix. Sans accès à la
base."""

import math
import re
from collections.abc import Iterable
from difflib import SequenceMatcher
from itertools import accumulate, pairwise
from typing import TypedDict

from app.modules.generation.rules import VOICE_MIN_S, Word

LINE_MAX, WORDS_MAX = 24, 4
_END = (".", "!", "?", "…")
_OPEN = ("«", "“")
_BREATH = (",", ";", ":")
# Mots qu'on ne sépare pas du suivant ; ceux de trois lettres ou moins non plus.
# fmt: off
_LINKS = frozenset({
    "avec", "chez", "comme", "dans", "donc", "elle", "elles", "ils", "leur", "leurs", "mais",
    "nous", "plus", "pour", "quand", "sans", "sous", "très", "vers", "vous", "votre", "notre",
    "cette",
})
# fmt: on
# Lettres que dure une pause, à l'oral.
_PAUSE = {".": 6, "!": 6, "?": 6, "…": 6, ",": 3, ";": 3, ":": 3}
# Débit d'une voix : sert à deviner où s'arrête une voix complétée par du silence.
_LETTERS_PER_S = 14
# Entre deux lignes, un silence plus court ne se voit pas : la première reste jusqu'à la suivante.
_GAP_MS = 200
# Une ligne suivie d'un silence reste un instant après son dernier mot.
_STAY_MS = 100


class Cue(TypedDict):
    """Une ligne, en millisecondes depuis le début de son plan."""

    start_ms: int
    end_ms: int
    text: str
    words: list[Word]


def _joined(tokens: list[Word]) -> list[Word]:
    """Les mots, chacun avec la ponctuation isolée qui le suit (« tibias ? »)."""
    words: list[Word] = []
    for token in tokens:
        text = token["text"]
        alone = not any(c.isalnum() for c in text) and text not in _OPEN
        if words and (alone or words[-1]["text"].split("\u00a0")[-1] in _OPEN):
            last = words[-1]
            # La ponctuation ne se dit pas : le mot finit quand on a fini de le dire.
            end = last["end_ms"] if alone else token["end_ms"]
            words[-1] = Word(
                text=f"{last['text']}\u00a0{text}", start_ms=last["start_ms"], end_ms=end
            )
        else:
            words.append(token)
    return words


def _spread(texts: list[str], start_ms: int, end_ms: int) -> list[Word]:
    """Des mots qui durent chacun selon leur longueur, à la suite."""
    weights = [len(t) + _PAUSE.get(t.rstrip("»”")[-1:], 0) for t in texts]
    length = end_ms - start_ms
    ends = [start_ms + round(length * done / sum(weights)) for done in accumulate(weights)]
    return [
        Word(text=text, start_ms=start, end_ms=end)
        for text, (start, end) in zip(texts, pairwise([start_ms, *ends]), strict=True)
    ]


def _timed(text: str, spoken: list[Word], voice_ms: int, clip_ms: int) -> list[Word]:
    """Chaque mot et son moment : ceux de la voix, sinon estimés d'après leur longueur."""
    texts = text.split()
    if texts and [word["text"] for word in spoken] == texts:
        return [
            Word(text=w["text"], start_ms=w["start_ms"], end_ms=min(w["end_ms"], clip_ms))
            for w in spoken
            if w["start_ms"] < clip_ms
        ]
    if not texts:
        return []
    length = min(voice_ms or clip_ms, clip_ms)
    if length <= VOICE_MIN_S * 1000 + 50:  # voix courte, complétée par du silence
        letters = sum(len(t) + _PAUSE.get(t.rstrip("»”")[-1:], 0) for t in texts)
        length = min(length, max(1000, round(letters / _LETTERS_PER_S * 1000)))
    return _spread(texts, 0, length)


def _sentences(words: list[Word]) -> list[list[Word]]:
    """Les mots, regroupés par phrase."""
    groups: list[list[Word]] = [[]]
    for word in words:
        groups[-1].append(word)
        if word["text"].rstrip("\u00a0»”")[-1:] in _END:
            groups.append([])
    return [group for group in groups if group]


def _cost(words: list[str], target: float, last: bool) -> float:
    """Gêne à la lecture : trop long ou trop court, ou coupé au mauvais endroit."""
    text = " ".join(words)
    cost = (len(text) - target) ** 2 + 20 * max(0, len(text) - LINE_MAX)
    if len(words) == 1:
        cost += 80
    if not last:
        if text[-1] in _BREATH:
            cost -= 60
        elif len(words[-1]) <= 3:  # « pour la », « mal et »
            cost += 250
        elif words[-1].lower() in _LINKS:  # « commandez avec »
            cost += 150
    return cost


def _lines(words: list[Word]) -> list[list[Word]]:
    """Des lignes de longueur proche, coupées là où la phrase respire."""
    lines: list[list[Word]] = []
    for sentence in _sentences(words):
        texts = [word["text"] for word in sentence]
        length, count = len(" ".join(texts)), len(texts)
        target = length / max(math.ceil(length / LINE_MAX), math.ceil(count / WORDS_MAX))
        # best[n] : meilleure coupe des n premiers mots (gêne totale, début de la dernière ligne).
        best: list[tuple[float, int]] = [(0, 0)]
        for end in range(1, count + 1):
            best.append(
                min(
                    (best[start][0] + _cost(texts[start:end], target, end == count), start)
                    for start in range(max(0, end - WORDS_MAX), end)
                )
            )
        cuts, end = [], count
        while end:
            start = best[end][1]
            cuts.append(sentence[start:end])
            end = start
        lines += reversed(cuts)
    return lines


def _rewritten(words: list[Word], text: str, clip_ms: int) -> list[Word]:
    """Le texte corrigé par le client, calé sur les mots dits : les mots gardés ne bougent pas."""
    new = [w["text"] for w in _joined([Word(text=t, start_ms=0, end_ms=0) for t in text.split()])]
    if not words or not new:
        return []
    said = [w["text"] for w in words]
    result: list[Word] = []
    moved = 0  # 1 : le premier mot dit est déjà placé, avec ceux ajoutés devant lui
    # « protège. » et « Protège » : le même mot.
    old, now = ([re.sub(r"\W", "", word).lower() for word in texts] for texts in (said, new))
    for change, start, end, first, last in SequenceMatcher(None, old, now, False).get_opcodes():
        fresh, before = new[first:last], words[start:end]
        if len(fresh) == len(before):
            result += [
                Word(text=text, start_ms=word["start_ms"], end_ms=word["end_ms"])
                for text, word in list(zip(fresh, before, strict=True))[0 if start else moved :]
            ]
        elif change == "replace":
            result += _spread(fresh, before[0]["start_ms"], before[-1]["end_ms"])
        elif change == "insert" and result:
            # Avec le mot d'avant, en débordant sur le silence qui le suit.
            near = result.pop()
            limit = words[start]["start_ms"] if start < len(words) else clip_ms
            needed = round(sum(map(len, fresh)) / _LETTERS_PER_S * 1000)
            until = max(near["end_ms"], min(near["end_ms"] + needed, limit))
            result += _spread([near["text"], *fresh], near["start_ms"], until)
        elif change == "insert":
            result += _spread([*fresh, new[last]], 0, words[0]["end_ms"])
            moved = 1
    return result


def cues(
    text: str, spoken: list[Word], voice_ms: int, clip_ms: int, shown: str | None = None
) -> list[Cue]:
    """Les lignes d'un plan. `spoken` : mots horodatés de la voix ; sans eux, le moment de chaque
    mot est estimé d'après la durée de la voix. `shown` : texte affiché à la place du texte dit."""
    words = _joined(_timed(text, spoken, voice_ms, clip_ms))
    if shown is not None:
        words = _rewritten(words, shown, clip_ms)
    lines = _lines(words)
    result = []
    for number, line in enumerate(lines):
        said = line[-1]["end_ms"]
        following = lines[number + 1][0]["start_ms"] if number + 1 < len(lines) else None
        if following is not None and following - said <= _GAP_MS:
            end = following
        else:
            end = min(said + _STAY_MS, clip_ms)
        result.append(
            Cue(
                start_ms=line[0]["start_ms"],
                end_ms=end,
                text=" ".join(word["text"] for word in line),
                words=line,
            )
        )
    return result


def _clock(ms: int) -> str:
    seconds, ms = divmod(ms, 1000)
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02},{ms:03}"


def srt(clips: Iterable[tuple[int, list[Cue]]]) -> str:
    """Fichier .srt de la vidéo entière : (durée du plan, ses sous-titres)."""
    blocks: list[str] = []
    offset = 0
    for clip_ms, lines in clips:
        for cue in lines:
            times = f"{_clock(offset + cue['start_ms'])} --> {_clock(offset + cue['end_ms'])}"
            blocks.append(f"{len(blocks) + 1}\n{times}\n{cue['text']}\n")
        offset += clip_ms
    return "\n".join(blocks)
