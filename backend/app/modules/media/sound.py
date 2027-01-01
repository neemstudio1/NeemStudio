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


def decode(
    data: bytes, *filters: tuple[str, str], rate: int = RATE, layout: str = "mono"
) -> array[int]:
    """Le son d'un fichier (audio ou vidéo) en 16 bits, canaux entrelacés. Vide : aucun son."""
    samples = array("h")
    width = 2 * (1 if layout == "mono" else 2)
    graph = Graph()

    def drain() -> None:
        while True:
            try:
                part = graph.pull()
            except (av.BlockingIOError, av.EOFError):
                return
            samples.frombytes(bytes(part.planes[0])[: part.samples * width])  # type: ignore[union-attr]

    try:
        with av.open(io.BytesIO(data), mode="r") as source:
            if not source.streams.audio:
                return samples
            stream = source.streams.audio[0]
            wanted = f"sample_fmts=s16:sample_rates={rate}:channel_layouts={layout}"
            graph.link_nodes(
                graph.add_abuffer(template=stream),
                *(graph.add(name, args) for name, args in filters),
                graph.add("aformat", wanted),
                graph.add("abuffersink"),
            ).configure()
            for frame in source.decode(stream):
                graph.push(frame)
                drain()
            graph.push(None)
            drain()
    except av.FFmpegError as exc:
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
    samples = decode(data)
    samples.extend([0] * max(0, round(seconds * RATE) - len(samples)))
    return _wav(samples)


def trimmed(data: bytes) -> tuple[bytes, float, float]:
    """Le même son en WAV mono, sans le silence du début et de la fin ; sa durée, et ce qui a été
    coupé au début, en secondes."""
    samples = decode(data)
    loud = [
        start
        for start in range(0, len(samples), STEP)
        if max(map(abs, samples[start : start + STEP])) > SILENCE
    ]
    start = max(0, loud[0] - MARGIN) if loud else 0
    if loud:
        samples = samples[start : loud[-1] + STEP + MARGIN]
    return _wav(samples), len(samples) / RATE, start / RATE


def quickened(data: bytes, speed: float) -> bytes:
    """Le même son en WAV mono, dit plus vite : aucun mot coupé, même hauteur de voix."""
    return _wav(decode(data, ("atempo", f"{speed:.5f}")))
