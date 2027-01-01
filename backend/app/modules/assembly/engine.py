"""Assemble la vidéo finale avec FFmpeg (PyAV, sans binaire à installer). Sans accès à la base.

Chaque plan est mis à la même taille et à la même cadence, ses textes sont gravés dessus. Le son de
tous les plans passe ensuite d'un seul tenant : voix off, musique baissée sous la voix, puis volume
égalisé à celui attendu par les réseaux sociaux.
"""

import io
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

from app.modules.assembly.captions import Cue
from app.modules.assembly.rules import Layout, SubtitleStyle
from app.modules.assembly.subtitles import FONTS, script
from app.modules.media.probe import UnreadableMediaError
from app.modules.media.sound import decode

AUDIO_RATE = 48_000
_CHUNK = 1024  # échantillons envoyés à la fois
# Le bruit du lieu, sous une voix off.
_UNDER_VOICE = 0.35
_FADE_S = 1.5


class StoppedError(Exception):
    """L'export a été annulé."""


@dataclass(frozen=True, slots=True)
class Clip:
    video: bytes
    # Voix off à poser ; None : la voix est déjà dans la vidéo.
    voice: bytes | None
    cues: list[Cue]
    shows_cta: bool = False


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
                banner = False  # déjà affiché : pas de nouveau fondu au plan suivant
                for clip, seconds in zip(film.clips, lengths, strict=True):
                    first = shown
                    cta = film.cta if clip.shows_cta else None
                    written = script(
                        film.size, film.layout, film.style, clip.cues, cta, seconds, not banner
                    )
                    banner = cta is not None
                    if written:
                        texts.write_text(written, "utf-8")
                    for frame in _pictures(clip.video, film.size, rate, texts if written else None):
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
    data: bytes, size: tuple[int, int], rate: int, texts: Path | None
) -> Iterator[av.VideoFrame]:
    """Les images d'un plan, à la bonne taille, avec leurs textes (fichier ASS)."""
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
            steps.append(graph.add("ass", filename=texts.as_posix(), fontsdir=FONTS.as_posix()))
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
    for clip, duration in zip(film.clips, seconds, strict=True):
        length = round(duration * AUDIO_RATE) * 2
        lower = [("volume", str(_UNDER_VOICE))] if clip.voice else []
        place += _fit(decode(clip.video, *lower, rate=AUDIO_RATE, layout="stereo"), length)
        voice = decode(clip.voice, rate=AUDIO_RATE, layout="stereo") if clip.voice else array("h")
        over += _fit(voice, length)
    tracks = [place]
    graph = Graph()
    speech = _source(graph)
    sources = [speech]
    if any(clip.voice for clip in film.clips):
        tracks.append(over)
        sources.append(_source(graph))
        both = graph.add("amix", "inputs=2:normalize=0")
        speech.link_to(both, 0, 0)
        sources[1].link_to(both, 0, 1)
        speech = both
    if film.video_volume < 1:
        quieter = graph.add("volume", f"{film.video_volume:.2f}")
        speech.link_to(quieter)
        speech = quieter
    heard = film.video_volume > 0 and any(any(track) for track in tracks)
    if film.music and film.music_volume > 0:
        music = decode(film.music, rate=AUDIO_RATE, layout="stereo")
        if music:
            tracks.append(_fit(music * (len(place) // len(music) + 1), len(place)))
            sources.append(_source(graph))
            speech = _under(graph, speech, sources[-1], film.music_volume, sum(seconds), film.ducks)
            heard = heard or any(music)
    # Silence complet : rien à égaliser, et loudnorm ne le supporte pas.
    level = graph.add("loudnorm", "I=-14:TP=-1.5:LRA=11") if heard else graph.add("anull")
    # L'égalisation efface le volume choisi et ne garde que la balance : on le remet ensuite.
    loudest = max(film.video_volume, film.music_volume if film.music else 0)
    final = graph.add("volume", f"{loudest:.2f}")
    shape = graph.add(
        "aformat", f"sample_fmts=fltp:sample_rates={AUDIO_RATE}:channel_layouts=stereo"
    )
    sink = graph.add("abuffersink")
    speech.link_to(level)
    level.link_to(final)
    final.link_to(shape)
    shape.link_to(sink)
    graph.configure()

    for start in range(0, len(place), _CHUNK * 2):
        for source, track in zip(sources, tracks, strict=True):
            source.push(_sound(track[start : start + _CHUNK * 2], start // 2))
        yield from _sounds(graph)
    for source in sources:
        source.push(None)
    yield from _sounds(graph)


def _source(graph: Graph) -> av.filter.context.FilterContext:
    return graph.add_abuffer(
        sample_rate=AUDIO_RATE, format="s16", layout="stereo", time_base=Fraction(1, AUDIO_RATE)
    )


def _under(
    graph: Graph,
    speech: av.filter.context.FilterContext,
    music: av.filter.context.FilterContext,
    volume: float,
    seconds: float,
    ducks: bool,
) -> av.filter.context.FilterContext:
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
