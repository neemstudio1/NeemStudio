"""Lecture des métadonnées et création des miniatures (Pillow pour les images, PyAV pour la vidéo).

PyAV embarque FFmpeg : même moteur que ffprobe/ffmpeg, sans binaire à installer. Les vidéos sont
lues en flux depuis une URL signée (seuls les octets nécessaires sont téléchargés).
"""

import io
from dataclasses import dataclass
from typing import BinaryIO

import av
from PIL import Image, ImageOps, UnidentifiedImageError

from app.modules.media.rules import MediaKind

THUMBNAIL_SIZE = 480  # plus grand côté, en pixels
THUMBNAIL_QUALITY = 78
VIDEO_THUMBNAIL_AT_S = 1.0

# Formats Pillow attendus pour chaque type MIME d'image.
PILLOW_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}

# Anti « bombe de décompression » : au-delà, on refuse l'image.
Image.MAX_IMAGE_PIXELS = 80_000_000


class UnreadableMediaError(Exception):
    """Le fichier n'est pas ce qu'il prétend être (ou il est corrompu)."""


@dataclass(frozen=True, slots=True)
class Metadata:
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None


def image_metadata(data: bytes, mime: str) -> Metadata:
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != PILLOW_FORMATS.get(mime):
                raise UnreadableMediaError(f"contenu {image.format}, annoncé {mime}")
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            # Dimensions affichées (une photo de téléphone peut être pivotée par EXIF).
            width, height = ImageOps.exif_transpose(image).size
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise UnreadableMediaError(str(exc)) from exc
    return Metadata(width=width, height=height)


def audio_mime(data: bytes) -> str | None:
    """Type d'un son lu dans ses premiers octets : certains serveurs annoncent « text/plain »."""
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return "audio/mpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    return "audio/mp4" if data[4:8] == b"ftyp" else None


def av_metadata(source: str | BinaryIO, kind: MediaKind) -> Metadata:
    """Durée (et dimensions pour une vidéo) d'un fichier audio/vidéo, local ou distant."""
    try:
        with av.open(source, mode="r", timeout=20) as container:
            duration_ms = round(container.duration / 1000) if container.duration else None
            if kind == MediaKind.VIDEO:
                if not container.streams.video:
                    raise UnreadableMediaError("aucune piste vidéo")
                stream = container.streams.video[0]
                return Metadata(
                    width=stream.codec_context.width or None,
                    height=stream.codec_context.height or None,
                    duration_ms=duration_ms,
                )
            if not container.streams.audio:
                raise UnreadableMediaError("aucune piste audio")
            return Metadata(duration_ms=duration_ms)
    except av.FFmpegError as exc:
        raise UnreadableMediaError(str(exc)) from exc


def _to_webp(image: Image.Image, size: int = THUMBNAIL_SIZE) -> bytes:
    image = ImageOps.exif_transpose(image)
    image.thumbnail((size, size))
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
    out = io.BytesIO()
    image.save(out, "WEBP", quality=THUMBNAIL_QUALITY, method=4)
    return out.getvalue()


def image_thumbnail(data: bytes, size: int = THUMBNAIL_SIZE) -> bytes:
    """L'image réduite, en WebP ; `size` : son plus grand côté, en pixels."""
    with Image.open(io.BytesIO(data)) as image:
        return _to_webp(image, size)


def video_thumbnail(source: str) -> bytes:
    """Image de la vidéo à 1 s (ou la première si la vidéo est plus courte)."""
    with av.open(source, mode="r", timeout=20) as container:
        stream = container.streams.video[0]
        target = VIDEO_THUMBNAIL_AT_S
        if container.duration and container.duration / 1_000_000 <= target:
            target = 0
        # Le saut tombe sur l'image clé précédente : on décode ensuite jusqu'à 1 s.
        container.seek(int(target * 1_000_000))
        chosen = None
        for frame in container.decode(stream):
            chosen = frame
            if frame.time is None or frame.time >= target:
                break
        if chosen is None:
            raise UnreadableMediaError("aucune image décodable")
        return _to_webp(chosen.to_image())
