"""Textes gravés dans la vidéo (sous-titres et bandeau), au format ASS que lit FFmpeg (libass)."""

from collections.abc import Iterator
from functools import cache

from PIL import ImageFont

from app.modules.assembly.captions import Cue
from app.modules.assembly.rules import (
    CAPTION_STYLES,
    CORNERS,
    FONT_FAMILIES,
    USUAL_LOOK,
    BannerLook,
    FontName,
    Layout,
    Spot,
    SubtitleStyle,
    font_file,
    readable_on,
    width_at,
)

# libass compte la taille d'une police de son plus haut à son plus bas trait ; nous, en cadratins.
# La même pour toutes : voir scripts/make_fonts.py.
_LIBASS = 1.35
# Couleurs ASS : bleu, vert, rouge.
_WHITE, _MARK = "&HFFFFFF&", "&H33C6FF&"
_FADE_MS = 400
# Marge de chaque côté du bandeau, en hauteurs de lettres.
_PAD = 1.03

_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, \
Outline, Shadow, Alignment, MarginL, MarginR, MarginV
Style: text,{family},{size:.1f},&H00FFFFFF,&H00161212,&H80000000,{bold},1,{outline:.1f},0,2,\
{side},{side},{bottom}

[Events]
Format: Layer, Start, End, Style, Text
"""


@cache
def _font(font: FontName | None) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(font_file(font), 100)


def _length(text: str, font: FontName | None) -> float:
    """Largeur d'un texte, en hauteurs de lettres."""
    return _font(font).getlength(text) / 100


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


def _spoken(cue: Cue, style: SubtitleStyle, move: str) -> Iterator[str]:
    """Les lignes ASS d'un sous-titre. `move` : commande qui le place ailleurs."""
    words = cue["words"]
    if style == "discreet_bottom":
        yield _line(cue["start_ms"], cue["end_ms"], move + _safe(cue["text"]))
        return
    for number, word in enumerate(words):
        start = word["start_ms"] if number else cue["start_ms"]
        end = words[number + 1]["start_ms"] if number + 1 < len(words) else cue["end_ms"]
        if style == "word_by_word":
            grow = "{\\fscx85\\fscy85\\t(0,120,\\fscx100\\fscy100)}"
            yield _line(start, end, move + grow + _safe(word["text"]))
        else:
            texts = [_safe(w["text"]) for w in words]
            texts[number] = f"{{\\c{_MARK}}}{texts[number]}{{\\c{_WHITE}}}"
            yield _line(start, end, move + " ".join(texts))


def _longest(cues: list[Cue], font: FontName | None) -> float:
    """Largeur du plus long mot, en hauteurs de lettres."""
    words = (word["text"] for cue in cues for word in cue["words"])
    return max((_length(word, font) for word in words), default=0)


def _family(font: FontName | None) -> str:
    return FONT_FAMILIES[font] if font else "Geist"


def _ass(color: str) -> str:
    """« #rrggbb » en couleur ASS."""
    return f"&H{color[5:7]}{color[3:5]}{color[1:3]}&".upper()


def banner_lines(
    text: str, wanted: float, room: float, font: FontName | None = None
) -> tuple[list[str], float]:
    """Les lignes du bandeau et la hauteur de ses lettres. Un texte long est écrit plus petit ; s'il
    devient bien plus petit que voulu, il passe sur deux lignes. Même calcul dans Banner.tsx."""

    def fit(lines: list[str]) -> float:
        long = max(_length(line, font) for line in lines)
        return min(wanted, room / (long + 2 * _PAD))

    words = text.split()
    one = [text]
    if fit(one) >= 0.75 * wanted or len(words) < 2:
        return one, fit(one)
    folds = [[" ".join(words[:n]), " ".join(words[n:])] for n in range(1, len(words))]
    two = min(folds, key=lambda lines: max(_length(line, font) for line in lines))
    return two, fit(two)


def _banner(
    size: tuple[int, int],
    layout: Layout,
    text: str,
    seconds: float,
    fade: bool,
    part: tuple[int, int] | None,
    spot: Spot | None,
    look: BannerLook,
) -> str:
    """Bandeau, sur une ou deux lignes. `part` : quand il est affiché ; None : tout du long."""
    width, height = size
    lines, letters = banner_lines(
        text,
        min(size) * layout.cta_size * look.size / 100,
        width * width_at(layout, spot),
        look.font,
    )
    long = max(_length(line, look.font) for line in lines)
    tall, half = letters * (0.83 + _LIBASS * len(lines)), letters * (long / 2 + _PAD)
    center = width * (spot.x if spot else 0.5)
    left, right = center - half, center + half
    bottom = height * (1 - (spot.bottom if spot else layout.cta_bottom))
    top, middle = bottom - tall, bottom - tall / 2
    r = letters * CORNERS[look.shape]
    k = r * 0.5523  # courbe de Bézier qui dessine un quart de cercle
    shape = (
        f"m {left + r:.1f} {top:.1f} l {right - r:.1f} {top:.1f} "
        f"b {right - r + k:.1f} {top:.1f} {right:.1f} {top + r - k:.1f} {right:.1f} {top + r:.1f} "
        f"l {right:.1f} {bottom - r:.1f} "
        f"b {right:.1f} {bottom - r + k:.1f} {right - r + k:.1f} {bottom:.1f} "
        f"{right - r:.1f} {bottom:.1f} l {left + r:.1f} {bottom:.1f} "
        f"b {left + r - k:.1f} {bottom:.1f} {left:.1f} {bottom - r + k:.1f} "
        f"{left:.1f} {bottom - r:.1f} l {left:.1f} {top + r:.1f} "
        f"b {left:.1f} {top + r - k:.1f} {left + r - k:.1f} {top:.1f} {left + r:.1f} {top:.1f}"
    )
    start, end = part or (0, round(seconds * 1000))
    shown = f"\\fad({_FADE_MS if fade or start else 0},0)"
    if end >= seconds * 1000 - 50:
        end += 1000  # un peu après la fin : la dernière image l'a encore
    color = look.text_color
    # Sans fond, un contour garde le texte lisible sur n'importe quelle image.
    around = letters * 0.08 if look.shape == "none" else 0
    written = _line(
        start,
        end,
        f"{{\\an5\\pos({center:.1f},{middle:.1f}){shown}\\fn{_family(look.font)}"
        f"\\b{0 if look.font else 1}\\fs{letters * _LIBASS:.1f}"
        f"\\bord{around:.1f}\\3c{_ass(readable_on(color))}\\c{_ass(color)}\\q2}}"
        + "\\N".join(map(_safe, lines)),
        layer=2,
    )
    if look.shape == "none":
        return written
    fill = f"{{\\an7\\pos(0,0)\\bord0{shown}\\c{_ass(look.background)}\\p1}}{shape}{{\\p0}}"
    return _line(start, end, fill, layer=1) + written


def script(
    size: tuple[int, int],
    layout: Layout,
    style: SubtitleStyle,
    cues: list[Cue],
    cta: str | None,
    seconds: float,
    fade: bool = True,
    cta_part: tuple[int, int] | None = None,
    spot: Spot | None = None,
    cta_spot: Spot | None = None,
    look: BannerLook = USUAL_LOOK,
    font: FontName | None = None,
    text_size: float = 1,
) -> str | None:
    """Les textes d'un plan, ou None s'il n'y en a pas. `fade` : le bandeau arrive en fondu.
    `cta_part` : quand il est affiché, en millisecondes ; None : tout du long.
    `spot` et `cta_spot` : places choisies par le client. `text_size` : taille des sous-titres, 1 :
    celle du style."""
    if not cues and not cta:
        return None
    width, height = size
    place = layout.styles[style]
    free = width_at(layout, spot)
    # Un mot plus large que la place libre est écrit plus petit.
    letters = min(min(size) * place.size * text_size, width * free / (_longest(cues, font) or 1))
    # Le bandeau resté à sa place pousse les sous-titres vers le haut.
    usual = place.over_cta if cta and not cta_spot else place.bottom
    move = f"{{\\pos({width * spot.x:.1f},{height * (1 - spot.bottom):.1f})}}" if spot else ""
    header = _HEADER.format(
        width=width,
        height=height,
        family=_family(font),
        bold=0 if font else -1,
        size=letters * _LIBASS,
        outline=letters * CAPTION_STYLES[style],
        side=round(width * (1 - free) / 2),
        bottom=round(height * usual),
    )
    lines = "".join(line for cue in cues for line in _spoken(cue, style, move))
    return (
        header
        + lines
        + (_banner(size, layout, cta, seconds, fade, cta_part, cta_spot, look) if cta else "")
    )
