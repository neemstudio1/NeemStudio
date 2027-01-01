"""Fournisseurs factices : développer et tester sans réseau ni dépense.

Les images viennent du prototype (visuels du catalogue) ; une vidéo est un lent zoom sur l'une
d'elles. Tout l'état d'une demande est dans son identifiant : elle se suit donc depuis n'importe
quel processus, comme une vraie.
"""

import asyncio
import io
import math
import random
import time
import uuid
import wave
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from typing import Any
from urllib.parse import parse_qsl, urlencode

import av
from PIL import Image, ImageOps
from pydantic import BaseModel, ValidationError

from app.modules.ai_gateway.errors import ProviderFailed, ProviderInvalidInput
from app.modules.ai_gateway.interfaces import (
    Download,
    ImageProvider,
    JobProvider,
    JobStatus,
    LLMMessage,
    LLMProvider,
    LLMResult,
    MediaRef,
    ProviderJob,
    SpokenWord,
    TTSProvider,
    VideoProvider,
    failed,
    log_call,
)
from app.modules.catalog.seed import IMAGES_DIR
from app.modules.media.rules import MediaKind

SCHEME = "fake://"
FPS = 12


def _size(ratio: str, short_side: int = 360) -> tuple[int, int]:
    """Dimensions paires (exigées par H.264) au ratio demandé."""
    try:
        width, height = (int(part) for part in ratio.split(":"))
        scale = short_side / min(width, height)
    except (ValueError, ZeroDivisionError):
        raise ProviderInvalidInput(f"Format inconnu : {ratio}.") from None
    return round(width * scale / 2) * 2, round(height * scale / 2) * 2


def _picture(index: int, size: tuple[int, int]) -> Image.Image:
    samples = sorted(IMAGES_DIR.glob("*.webp"))
    with Image.open(samples[index % len(samples)]) as image:
        return ImageOps.fit(image.convert("RGB"), size)


def sample_image(index: int, ratio: str) -> bytes:
    buffer = io.BytesIO()
    _picture(index, _size(ratio, 720)).save(buffer, "WEBP", quality=80)
    return buffer.getvalue()


def sample_voice(index: int, seconds: float) -> bytes:
    """Son d'exemple (WAV mono) : une mélodie douce, dont la hauteur dépend de la voix."""
    rate, base = 16_000, 180 + (index % 7) * 25
    frames = bytearray()
    for n in range(int(rate * seconds)):
        t = n / rate
        syllable = 0.5 - 0.5 * math.cos(2 * math.pi * 3 * t)  # trois « syllabes » par seconde
        tone = math.sin(2 * math.pi * base * (1 + 0.05 * math.sin(2 * math.pi * 0.7 * t)) * t)
        value = int(9000 * syllable * tone)
        frames += value.to_bytes(2, "little", signed=True)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(bytes(frames))
    return buffer.getvalue()


def sample_video(index: int, ratio: str, duration_s: int, voice_s: float = 0) -> bytes:
    """Vidéo d'exemple. `voice_s` : durée du son ; 0 : vidéo muette."""
    width, height = _size(ratio)
    # Image 20 % plus grande que le cadre : la fenêtre s'y resserre peu à peu.
    picture = _picture(index, (width * 6 // 5, height * 6 // 5))
    buffer = io.BytesIO()
    total = duration_s * FPS
    with av.open(buffer, "w", format="mp4") as out:
        stream = out.add_stream("libx264", rate=FPS, options={"preset": "ultrafast"})
        stream.width, stream.height = width, height
        stream.codec_context.pix_fmt = "yuv420p"
        stream.time_base = Fraction(1, FPS)
        sound = out.add_stream("aac", rate=16_000, layout="mono") if voice_s else None
        for position in range(total):
            margin = position / total / 12
            box = (
                picture.width * margin,
                picture.height * margin,
                picture.width * (1 - margin),
                picture.height * (1 - margin),
            )
            frame = av.VideoFrame.from_image(picture.resize((width, height), box=box))
            out.mux(stream.encode(frame))
        out.mux(stream.encode())
        if sound is not None:
            with av.open(io.BytesIO(sample_voice(index, voice_s)), mode="r") as voice:
                for heard in voice.decode(audio=0):
                    out.mux(sound.encode(heard))
            out.mux(sound.encode())
    return buffer.getvalue()


class FakeProvider(JobProvider):
    name = "fake"

    def __init__(self, endpoint: str, *, delay_s: float = 2.0, fail_rate: float = 0.0) -> None:
        self.endpoint = endpoint
        self.delay_s = delay_s
        self.fail_rate = fail_rate

    async def _start(self, **params: object) -> ProviderJob:
        async def submit() -> ProviderJob:
            state: dict[str, object] = {
                "id": uuid.uuid4().hex,
                "ready": time.time() + self.delay_s,
                "fail": int(random.random() < self.fail_rate),
            }
            return ProviderJob(
                provider=self.name,
                endpoint=self.endpoint,
                provider_job_id=urlencode(state | params),
                status=JobStatus.QUEUED,
                created_at=datetime.now(UTC),
            )

        return await self._submit(self.endpoint, submit)

    async def _refresh(self, job: ProviderJob) -> ProviderJob:
        params = dict(parse_qsl(job.provider_job_id))
        if time.time() < float(params["ready"]):
            return replace(job, status=JobStatus.RUNNING)
        if params["fail"] == "1":
            return failed(job, ProviderFailed(detail="échec simulé"))
        shape: dict[str, object] = {
            key: params[key]
            for key in ("ratio", "duration_s", "seconds", "voice_s")
            if key in params
        }
        urls = tuple(
            SCHEME + urlencode(shape | {"index": int(params["index"]) + offset})
            for offset in range(int(params.get("n", 1)))
        )
        return replace(job, status=JobStatus.SUCCEEDED, output_urls=urls, real_cost=Decimal(0))

    async def download(self, url: str, kind: MediaKind) -> Download:
        params = dict(parse_qsl(url.removeprefix(SCHEME)))
        index, ratio = int(params["index"]), params["ratio"]
        if kind is MediaKind.VIDEO:
            duration_s = int(params["duration_s"])
            voice_s = float(params.get("voice_s", 0))
            video = await asyncio.to_thread(sample_video, index, ratio, duration_s, voice_s)
            return Download(video, "video/mp4")
        return Download(await asyncio.to_thread(sample_image, index, ratio), "image/webp")


class FakeImageProvider(FakeProvider, ImageProvider):
    async def generate(
        self,
        prompt: str,
        refs: Sequence[MediaRef] = (),
        *,
        ratio: str,
        n: int = 1,
        seed: int | None = None,
    ) -> ProviderJob:
        _size(ratio)  # refuse un ratio illisible dès la demande
        index = random.randrange(1000) if seed is None else seed
        return await self._start(index=index, ratio=ratio, n=n)


class FakeVideoProvider(FakeProvider, VideoProvider):
    async def generate(
        self,
        prompt: str,
        refs: Sequence[MediaRef] = (),
        voice: MediaRef | None = None,
        *,
        duration_s: int,
        ratio: str,
        resolution: str | None = None,
    ) -> ProviderJob:
        _size(ratio)
        voice_s = min(voice.seconds or duration_s, duration_s) if voice else 0
        return await self._start(
            index=random.randrange(1000), ratio=ratio, duration_s=duration_s, voice_s=voice_s
        )


class FakeTTSProvider(FakeProvider, TTSProvider):
    """Voix d'exemple : un son, de la durée qu'aurait le texte lu (2,6 mots par seconde)."""

    async def generate(
        self, text: str, voice: str, *, language: str | None = None, speed: float = 1.0
    ) -> ProviderJob:
        seconds = min(max(len(text.split()) / 2.6 / speed, 1.0), 8.0)
        index = sum(map(ord, voice)) % 1000
        return await self._start(index=index, seconds=round(seconds, 1), text=text)

    async def _refresh(self, job: ProviderJob) -> ProviderJob:
        job = await super()._refresh(job)
        params = dict(parse_qsl(job.provider_job_id))
        texts = params.get("text", "").split()
        each = float(params["seconds"]) / max(len(texts), 1)
        return replace(
            job, words=tuple(SpokenWord(t, n * each, (n + 1) * each) for n, t in enumerate(texts))
        )

    async def download(self, url: str, kind: MediaKind) -> Download:
        params = dict(parse_qsl(url.removeprefix(SCHEME)))
        voice = await asyncio.to_thread(
            sample_voice, int(params["index"]), float(params["seconds"])
        )
        return Download(voice, "audio/wav")


# ── Texte ────────────────────────────────────────────────────────────────────


def sample_value(schema: dict[str, Any], defs: dict[str, Any]) -> Any:
    """Plus petite valeur plausible pour un schéma JSON (ceux que produit Pydantic)."""
    if "$ref" in schema:
        return sample_value(defs[schema["$ref"].rsplit("/", 1)[-1]], defs)
    # Un schéma peut porter son exemple (json_schema_extra) : jamais envoyé aux vrais modèles.
    if schema.get("examples"):
        return schema["examples"][0]
    for key in ("const", "default"):
        if key in schema:
            return schema[key]
    if "enum" in schema:
        return schema["enum"][0]
    for key in ("anyOf", "oneOf", "allOf"):
        if key in schema:
            return sample_value(schema[key][0], defs)
    match schema.get("type"):
        case "object":
            required = schema.get("required", [])
            return {name: sample_value(schema["properties"][name], defs) for name in required}
        case "array":
            count = max(schema.get("minItems", 1), 1)
            return [sample_value(schema.get("items", {}), defs) for _ in range(count)]
        case "integer" | "number":
            low = schema.get("minimum", schema.get("exclusiveMinimum", 0) + 1)
            return min(low, schema.get("maximum", low))
        case "boolean":
            return True
        case "null":
            return None
    text = "Texte d’exemple".ljust(schema.get("minLength", 0), ".")
    return text[: schema.get("maxLength")]


class FakeLLM(LLMProvider):
    name = "fake"

    def __init__(self, *, delay_s: float = 0.5, fail_rate: float = 0.0) -> None:
        self.delay_s = delay_s
        self.fail_rate = fail_rate

    async def complete(
        self,
        messages: Sequence[LLMMessage],
        schema: type[BaseModel] | None = None,
        *,
        temperature: float | None = None,
        max_tokens: int = 16_000,
    ) -> LLMResult[Any]:
        await asyncio.sleep(self.delay_s)
        error = ProviderFailed(detail="échec simulé") if random.random() < self.fail_rate else None
        log_call(
            provider=self.name,
            model="fake",
            status="failed" if error else "succeeded",
            duration_s=self.delay_s,
            real_cost=Decimal(0),
            error=error,
        )
        if error:
            raise error
        if schema is None:
            return LLMResult("Réponse d’exemple (mode factice).", "fake", Decimal(0))
        spec = schema.model_json_schema()
        try:
            output = schema.model_validate(sample_value(spec, spec.get("$defs", {})))
        except ValidationError as exc:
            raise ProviderFailed(
                code="provider_invalid_output", retryable=False, detail="exemple impossible"
            ) from exc
        return LLMResult(output, "fake", Decimal(0))
