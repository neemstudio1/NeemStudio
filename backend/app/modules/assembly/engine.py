"""Assemble la vidéo finale avec FFmpeg (PyAV, sans binaire à installer). Sans accès à la base.

Chaque plan est mis à la même taille et à la même cadence, ses textes sont gravés dessus. Le son de
tous les plans passe ensuite d'un seul tenant : voix off, musique baissée sous la voix, puis le même
gain du début à la fin, jusqu'au volume attendu par les réseaux sociaux. Les volumes choisis pour
chaque plan s'entendent ainsi comme dans l'aperçu.
"""

import io
import shutil
import tempfile
from array import array
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from threading import Event
from typing import Any

import av
from av.filter import Graph
from av.filter.context import FilterContext

from app.modules.assembly.captions import Cue
from app.modules.assembly.rules import (
    USUAL_LOOK,
    BannerLook,
    FontName,
    Layout,
    Spot,
    SubtitleStyle,
    font_file,
)
from app.modules.assembly.subtitles import script
from app.modules.media.probe import UnreadableMediaError
from app.modules.media.sound import decode

AUDIO_RATE = 48_000
_CHUNK = 1024  # échantillons envoyés à la fois
# Le bruit du lieu, sous une voix off.
_UNDER_VOICE = 0.35
_FADE_S = 1.5
# Volume des réseaux sociaux (LUFS), et ce qu'on ajoute au plus (dB) : un souffle reste un souffle.
_LOUDNESS, _GAIN_MAX = -14, 20


class StoppedError(Exception):
    """L'export a été annulé."""


@dataclass(frozen=True, slots=True)
class Clip:
    video: bytes
    # Voix off à poser ; None : la voix est déjà dans la vidéo.
    voice: bytes | None
    cues: list[Cue]
    shows_cta: bool = False
    # Place des sous-titres ; None : celle du style.
    place: Spot | None = None
    # Volume de sa voix, 1 : normal ; None : Film.video_volume.
    volume: float | None = None
    # Quand le bandeau est affiché, en millisecondes ; None : tout du long.
    cta_part: tuple[int, int] | None = None
    # Taille des sous-titres, 1 : celle du style.
    text_size: float = 1


@dataclass(frozen=True, slots=True)
class Film:
    clips: list[Clip]
    # Largeur et hauteur, en pixels pairs (rules.output_size).
    size: tuple[int, int]
    layout: Layout
    style: SubtitleStyle
    # Bandeau des plans shows_cta.
    cta: str | None
    music: bytes | None
    # De 0 à 1.
    music_volume: float
    video_volume: float
    # La musique baisse quand on parle.
    ducks: bool = True
    cta_place: Spot | None = None
    cta_look: BannerLook = USUAL_LOOK
    # Celle des sous-titres ; None : Geist.
    font: FontName | None = None


def render(film: Film, progress: Callable[[float], None], stop: Event) -> bytes:
    """La vidéo finale, en MP4 (H.264 et AAC). `progress` reçoit l'avancement, de 0 à 1."""
    try:
        rates, lengths = zip(*(_measure(clip.video) for clip in film.clips), strict=True)
        rate = min(max(round(max(rates)), 24), 30)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "export.mp4"
            with av.open(str(path), "w", options={"movflags": "+faststart"}) as out:
                picture = out.add_stream("libx264", rate=rate, options={"crf": "18"})
                picture.width, picture.height = film.size
                picture.pix_fmt = "yuv420p"
                sound = out.add_stream("aac", rate=AUDIO_RATE, layout="stereo")
                sound.bit_rate = 192_000
                packets: list[av.Packet[Any]] = []
                counts: list[int] = []
                shown = 0
                expected = max(sum(lengths) * rate, 1)
                texts = Path(folder) / "textes.ass"
                # Seulement les polices utiles : libass lit tout le dossier à chaque plan.
                fonts = Path(folder) / "polices"
                fonts.mkdir()
                for font in {None, film.font, film.cta_look.font}:
                    shutil.copy(font_file(font), fonts)
                banner = False  # déjà affiché : pas de nouveau fondu au plan suivant
                for clip, seconds in zip(film.clips, lengths, strict=True):
                    first = shown
                    cta = film.cta if clip.shows_cta else None
                    written = script(
                        film.size,
                        film.layout,
                        film.style,
                        clip.cues,
                        cta,
                        seconds,
                        not banner,
                        clip.cta_part,
                        clip.place,
                        film.cta_place,
                        film.cta_look,
                        film.font,
                        clip.text_size,
                    )
                    # Resté jusqu'au bout de ce plan, il continue sur le suivant.
                    to_end = clip.cta_part is None or clip.cta_part[1] >= seconds * 1000 - 50
                    banner = cta is not None and to_end
                    if written:
                        texts.write_text(written, "utf-8")
                    for frame in _pictures(
                        clip.video, film.size, rate, (texts, fonts) if written else None
                    ):
                        if stop.is_set():
                            raise StoppedError
                        frame.pts, frame.time_base = shown, Fraction(1, rate)
                        packets += picture.encode(frame)
                        shown += 1
                        progress(min(0.9 * shown / expected, 0.9))
                    counts.append(shown - first)
                packets += picture.encode(None)
                heard = 0
                for part in _mix(film, [n / rate for n in counts]):
                    part.pts, part.time_base = heard, Fraction(1, AUDIO_RATE)
                    heard += part.samples
                    packets += sound.encode(part)
                packets += sound.encode(None)
                # Image et son entrelacés : la lecture commence sans tout télécharger.
                packets.sort(key=_when)
                for packet in packets:
                    out.mux(packet)
            progress(1)
            return path.read_bytes()
    except av.FFmpegError as exc:
        raise UnreadableMediaError(str(exc)) from exc


def _when(packet: av.Packet[Any]) -> float:
    assert packet.dts is not None
    return float(packet.dts * packet.time_base)


def _measure(data: bytes) -> tuple[float, float]:
    """Cadence et durée d'une vidéo."""
    with av.open(io.BytesIO(data), mode="r") as source:
        if not source.streams.video:
            raise UnreadableMediaError("aucune image")
        stream = source.streams.video[0]
        return (
            float(stream.average_rate or 24),
            (source.duration or 0) / av.time_base,
        )


# ── Image ───────────────────────────────────────────────────────────────────


def _pull(graph: Graph) -> Iterator[av.VideoFrame]:
    while True:
        try:
            frame = graph.pull()
        except (av.BlockingIOError, av.EOFError):
            return
        assert isinstance(frame, av.VideoFrame)
        yield frame


def _pictures(
    data: bytes, size: tuple[int, int], rate: int, texts: tuple[Path, Path] | None
) -> Iterator[av.VideoFrame]:
    """Les images d'un plan, à la bonne taille, avec leurs textes (fichier ASS, et ses polices)."""
    width, height = size
    with av.open(io.BytesIO(data), mode="r") as source:
        stream = source.streams.video[0]
        stream.thread_type = "AUTO"
        graph = Graph()
        steps = [
            graph.add_buffer(template=stream),
            graph.add("fps", str(rate)),
            # La première image est à 0 : les textes comptent depuis le début du plan.
            graph.add("setpts", "N"),
            graph.add("scale", f"{width}:{height}:force_original_aspect_ratio=increase"),
            graph.add("crop", f"{width}:{height}"),
            graph.add("setsar", "1"),
            graph.add("format", "yuv420p"),
        ]
        if texts:
            written, fonts = (path.as_posix() for path in texts)
            steps.append(graph.add("ass", filename=written, fontsdir=fonts))
        graph.link_nodes(*steps, graph.add("buffersink")).configure()
        for frame in source.decode(stream):
            graph.push(frame)
            yield from _pull(graph)
        graph.push(None)
        yield from _pull(graph)


# ── Son ─────────────────────────────────────────────────────────────────────


def _fit(samples: array[int], length: int) -> array[int]:
    """Exactement cette durée : coupé, ou complété par du silence."""
    samples = samples[:length]
    samples.frombytes(bytes(2 * (length - len(samples))))
    return samples


def _mix(film: Film, seconds: list[float]) -> Iterator[av.AudioFrame]:
    """La bande-son entière : sons des plans, voix off et musique."""
    place, over = array("h"), array("h")
    # Volume de chaque plan : le son de la vidéo, puis la voix off.
    levels: tuple[list[float], list[float]] = ([], [])
    for clip, duration in zip(film.clips, seconds, strict=True):
        length = round(duration * AUDIO_RATE) * 2
        lower = [("volume", str(_UNDER_VOICE))] if clip.voice else []
        place += _fit(decode(clip.video, *lower, rate=AUDIO_RATE, layout="stereo"), length)
        voice = decode(clip.voice, rate=AUDIO_RATE, layout="stereo") if clip.voice else array("h")
        over += _fit(voice, length)
        chosen = film.video_volume if clip.volume is None else clip.volume
        levels[0].append(film.video_volume if clip.voice else chosen)
        levels[1].append(chosen)
    tracks = [place, over] if any(clip.voice for clip in film.clips) else [place]
    music = array("h")
    if film.music and film.music_volume > 0:
        music = decode(film.music, rate=AUDIO_RATE, layout="stereo")
        if music:
            music = _fit(music * (len(place) // len(music) + 1), len(place))
    # Sans les volumes choisis pour les voix : monter un plan ne baisse pas les autres.
    sounds = [(track, 1.0) for track in tracks]
    gain = _gain([*sounds, (music, film.music_volume)] if music else sounds)

    graph = Graph()
    sources, voices = [], []
    for track_levels in levels[: len(tracks)]:
        sources.append(_source(graph))
        voices.append(graph.add("volume", volume=_steps(track_levels, seconds), eval="frame"))
        sources[-1].link_to(voices[-1])
    speech = _together(graph, voices)
    if music:
        tracks.append(music)
        sources.append(_source(graph))
        speech = _under(graph, speech, sources[-1], film.music_volume, sum(seconds), film.ducks)
    graph.link_nodes(
        speech,
        graph.add("volume", f"{gain:.4f}"),
        graph.add("alimiter", "limit=0.84:level=disabled"),  # -1,5 dB
        graph.add("aformat", f"sample_fmts=fltp:sample_rates={AUDIO_RATE}:channel_layouts=stereo"),
        graph.add("abuffersink"),
    ).configure()

    start = 0
    for duration in seconds:
        # Aucun morceau à cheval sur deux plans : le volume change exactement entre les deux.
        end = start + round(duration * AUDIO_RATE)
        for at in range(start, end, _CHUNK):
            stop = min(at + _CHUNK, end)
            for source, track in zip(sources, tracks, strict=True):
                source.push(_sound(track[at * 2 : stop * 2], at))
            yield from _sounds(graph)
        start = end
    for source in sources:
        source.push(None)
    yield from _sounds(graph)


def _steps(levels: list[float], seconds: list[float]) -> str:
    """Un volume par plan, en expression FFmpeg."""
    at = f"round(t*{AUDIO_RATE})"
    start, parts = 0, []
    for level, duration in zip(levels, seconds, strict=True):
        end = start + round(duration * AUDIO_RATE)
        parts.append(f"{level:.2f}*gte({at},{start})*lt({at},{end})")
        start = end
    return "+".join(parts)


def _together(graph: Graph, parts: list[FilterContext]) -> FilterContext:
    if len(parts) == 1:
        return parts[0]
    both = graph.add("amix", f"inputs={len(parts)}:normalize=0")
    for number, part in enumerate(parts):
        part.link_to(both, 0, number)
    return both


def _gain(sounds: list[tuple[array[int], float]]) -> float:
    """Ce qui porte ces sons, chacun à son volume, au volume des réseaux sociaux."""
    if not any(any(track) for track, _ in sounds):
        return 1
    graph = Graph()
    sources = [_source(graph) for _ in sounds]
    parts = [graph.add("volume", f"{volume:.2f}") for _, volume in sounds]
    for source, part in zip(sources, parts, strict=True):
        source.link_to(part)
    graph.link_nodes(
        _together(graph, parts),
        graph.add("ebur128", "metadata=1:framelog=quiet"),
        graph.add("abuffersink"),
    ).configure()
    loudness = ""

    def drain() -> None:
        nonlocal loudness
        for frame in _sounds(graph):
            loudness = frame.metadata.get("lavfi.r128.I", loudness)

    step = AUDIO_RATE // 10  # la mesure avance par dixième de seconde
    for start in range(0, len(sounds[0][0]), step * 2):
        for source, (track, _) in zip(sources, sounds, strict=True):
            source.push(_sound(track[start : start + step * 2], start // 2))
        drain()
    for source in sources:
        source.push(None)
    drain()
    return float(10 ** (min(_LOUDNESS - float(loudness or _LOUDNESS), _GAIN_MAX) / 20))


def _source(graph: Graph) -> FilterContext:
    return graph.add_abuffer(
        sample_rate=AUDIO_RATE, format="s16", layout="stereo", time_base=Fraction(1, AUDIO_RATE)
    )


def _under(
    graph: Graph,
    speech: FilterContext,
    music: FilterContext,
    volume: float,
    seconds: float,
    ducks: bool,
) -> FilterContext:
    """La musique sous la voix : elle baisse quand on parle (`ducks`), et s'éteint à la fin."""
    lower = graph.add("volume", f"{volume:.2f}")
    fade = graph.add("afade", f"t=out:st={max(seconds - _FADE_S, 0):.3f}:d={_FADE_S}")
    both = graph.add("amix", "inputs=2:normalize=0")
    music.link_to(lower)
    lower.link_to(fade)
    if not ducks:
        speech.link_to(both, 0, 0)
        fade.link_to(both, 0, 1)
        return both
    twice = graph.add("asplit", "2")
    duck = graph.add("sidechaincompress", "threshold=0.03:ratio=5:attack=20:release=400")
    speech.link_to(twice)
    fade.link_to(duck, 0, 0)
    twice.link_to(duck, 1, 1)
    twice.link_to(both, 0, 0)
    duck.link_to(both, 0, 1)
    return both


def _sound(samples: array[int], at: int) -> av.AudioFrame:
    frame = av.AudioFrame(format="s16", layout="stereo", samples=len(samples) // 2)
    data = samples.tobytes()
    plane = frame.planes[0]
    plane.update(data + bytes(plane.buffer_size - len(data)))
    frame.sample_rate, frame.pts, frame.time_base = AUDIO_RATE, at, Fraction(1, AUDIO_RATE)
    return frame


def _sounds(graph: Graph) -> Iterator[av.AudioFrame]:
    while True:
        try:
            frame = graph.pull()
        except (av.BlockingIOError, av.EOFError):
            return
        assert isinstance(frame, av.AudioFrame)
        yield frame
