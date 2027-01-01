"""Textes gravés dans la vidéo (sous-titres et bandeau), au format ASS que lit FFmpeg (libass)."""

from collections.abc import Iterator
from functools import cache
from pathlib import Path

from PIL import ImageFont

from app.modules.assembly.captions import Cue
from app.modules.assembly.rules import CAPTION_STYLES, Layout, SubtitleStyle

FONTS = Path(__file__).parent / "fonts"
_FILE = FONTS / "Geist-Bold.ttf"
# libass compte la taille d'une police de son plus haut à son plus bas trait ; nous, en cadratins.
_LIBASS = 1.35
# Couleurs ASS : bleu, vert, rouge.
_WHITE, _DARK, _MARK = "&HFFFFFF&", "&H161212&", "&H33C6FF&"
_FADE_MS = 400

_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, \
Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: text,Geist,{size:.1f},&H00FFFFFF,&H00161212,&H80000000,-1,1,{outline:.1f},0,2,{side},{side},\
{bottom}

[Events]
Format: Layer, Start, End, Style, Text
"""


@cache
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(_FILE, size)


def _time(ms: float) -> str:
    hundredths = round(ms / 10)
    return (
        f"{hundredths // 360_000}:{hundredths // 6000 % 60:02}:"
        f"{hundredths // 100 % 60:02}.{hundredths % 100:02}"
    )


def _safe(text: str) -> str:
    """Un texte saisi ne doit pas être lu comme une commande ASS."""
    return text.translate({ord("{"): "(", ord("}"): ")", ord("\\"): "/", ord("\n"): " "})


def _line(start_ms: float, end_ms: float, text: str, layer: int = 0) -> str:
    return f"Dialogue: {layer},{_time(start_ms)},{_time(end_ms)},text,{text}\n"


def _spoken(cue: Cue, style: SubtitleStyle) -> Iterator[str]:
    """Les lignes ASS d'un sous-titre."""
    words = cue["words"]
    if style == "discreet_bottom":
        yield _line(cue["start_ms"], cue["end_ms"], _safe(cue["text"]))
        return
    for number, word in enumerate(words):
        start = word["start_ms"] if number else cue["start_ms"]
        end = words[number + 1]["start_ms"] if number + 1 < len(words) else cue["end_ms"]
        if style == "word_by_word":
            grow = "{\\fscx85\\fscy85\\t(0,120,\\fscx100\\fscy100)}"
            yield _line(start, end, grow + _safe(word["text"]))
        else:
            texts = [_safe(w["text"]) for w in words]
            texts[number] = f"{{\\c{_MARK}}}{texts[number]}{{\\c{_WHITE}}}"
            yield _line(start, end, " ".join(texts))


def _banner(size: tuple[int, int], layout: Layout, text: str, seconds: float, fade: bool) -> str:
    """Bandeau blanc arrondi. Une seule ligne : un texte long est écrit plus petit."""
    width, height = size
    letters = min(size) * layout.cta_size
    tall, pad = letters * 2.18, letters * 1.03
    room = width * (1 - 2 * layout.side) - 2 * pad
    long = _font(100).getlength(text) / 100
    letters = min(letters, room / long)
    half = long * letters / 2 + pad
    left, right = width / 2 - half, width / 2 + half
    bottom = height * (1 - layout.cta_bottom)
    top, r = bottom - tall, tall / 2
    k = r * 0.5523  # courbe de Bézier qui dessine un quart de cercle
    middle = top + r
    shape = (
        f"m {left + r:.1f} {top:.1f} l {right - r:.1f} {top:.1f} "
        f"b {right - r + k:.1f} {top:.1f} {right:.1f} {middle - k:.1f} {right:.1f} {middle:.1f} "
        f"b {right:.1f} {middle + k:.1f} {right - r + k:.1f} {bottom:.1f} "
        f"{right - r:.1f} {bottom:.1f} l {left + r:.1f} {bottom:.1f} "
        f"b {left + r - k:.1f} {bottom:.1f} {left:.1f} {middle + k:.1f} {left:.1f} {middle:.1f} "
        f"b {left:.1f} {middle - k:.1f} {left + r - k:.1f} {top:.1f} {left + r:.1f} {top:.1f}"
    )
    shown = f"\\bord0\\fad({_FADE_MS if fade else 0},0)"
    # Un peu après la fin : la dernière image l'a encore.
    end = seconds * 1000 + 1000
    return _line(
        0, end, f"{{\\an7\\pos(0,0){shown}\\c{_WHITE}\\p1}}{shape}{{\\p0}}", layer=1
    ) + _line(
        0,
        end,
        f"{{\\an5\\pos({width / 2:.1f},{middle:.1f}){shown}\\fs{letters * _LIBASS:.1f}"
        f"\\c{_DARK}\\q2}}{_safe(text)}",
        layer=2,
    )


def script(
    size: tuple[int, int],
    layout: Layout,
    style: SubtitleStyle,
    cues: list[Cue],
    cta: str | None,
    seconds: float,
    fade: bool = True,
) -> str | None:
    """Les textes d'un plan, ou None s'il n'y en a pas. `fade` : le bandeau arrive en fondu."""
    if not cues and not cta:
        return None
    width, height = size
    place = layout.styles[style]
    header = _HEADER.format(
        width=width,
        height=height,
        size=min(size) * place.size * _LIBASS,
        outline=min(size) * place.size * CAPTION_STYLES[style],
        side=round(width * layout.side),
        bottom=round(height * (place.over_cta if cta else place.bottom)),
    )
    lines = "".join(line for cue in cues for line in _spoken(cue, style))
    return header + lines + (_banner(size, layout, cta, seconds, fade) if cta else "")
