"""Sons : mettre une voix à la bonne durée (PyAV, sans binaire à installer)."""

import io
import wave
from array import array

import av
from av.filter import Graph

from app.modules.media.probe import UnreadableMediaError

RATE = 44_100
# Un son plus faible (sur 32 767) est du silence.
SILENCE = 330
STEP = RATE // 100  # 10 ms
# Silence gardé de chaque côté d'une voix : ni attaque ni fin de mot coupées.
MARGIN = STEP * 5


def _samples(data: bytes, speed: float = 1) -> array[int]:
    """Le son en mono 16 bits. `speed` : plus rapide, sans changer la hauteur de la voix."""
    graph = Graph()
    samples = array("h")

    def drain() -> None:
        while True:
            try:
                part = graph.pull()
            except (av.BlockingIOError, av.EOFError):
                return
            samples.frombytes(bytes(part.planes[0])[: part.samples * 2])  # type: ignore[union-attr]

    try:
        with av.open(io.BytesIO(data), mode="r") as source:
            stream = source.streams.audio[0]
            wanted = f"sample_fmts=s16:sample_rates={RATE}:channel_layouts=mono"
            graph.link_nodes(
                graph.add_abuffer(template=stream),
                graph.add("atempo", f"{speed:.5f}"),
                graph.add("aformat", wanted),
                graph.add("abuffersink"),
            ).configure()
            for frame in source.decode(stream):
                graph.push(frame)
                drain()
            graph.push(None)
            drain()
    except (av.FFmpegError, IndexError) as exc:
        raise UnreadableMediaError(str(exc)) from exc
    return samples


def _wav(samples: array[int]) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(samples.tobytes())
    return buffer.getvalue()


def lengthened(data: bytes, seconds: float) -> bytes:
    """Le même son en WAV mono, suivi de silence jusqu'à cette durée."""
    samples = _samples(data)
    samples.extend([0] * max(0, round(seconds * RATE) - len(samples)))
    return _wav(samples)


def trimmed(data: bytes) -> tuple[bytes, float]:
    """Le même son en WAV mono, sans le silence du début et de la fin, et sa durée."""
    samples = _samples(data)
    loud = [
        start
        for start in range(0, len(samples), STEP)
        if max(map(abs, samples[start : start + STEP])) > SILENCE
    ]
    if loud:
        samples = samples[max(0, loud[0] - MARGIN) : loud[-1] + STEP + MARGIN]
    return _wav(samples), len(samples) / RATE


def quickened(data: bytes, speed: float) -> bytes:
    """Le même son en WAV mono, dit plus vite : aucun mot coupé, même hauteur de voix."""
    return _wav(_samples(data, speed))
