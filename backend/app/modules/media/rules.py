"""Types de fichiers acceptés et tailles maximales : seul endroit où on les décide."""

from dataclasses import dataclass
from enum import StrEnum


class MediaKind(StrEnum):
    IMAGE = "image"
    VIDEO = "video"
    AUDIO = "audio"


class MediaStatus(StrEnum):
    UPLOADING = "uploading"
    READY = "ready"
    FAILED = "failed"


class MediaSource(StrEnum):
    UPLOAD = "upload"
    GENERATED = "generated"
    IMPORT = "import"
    # Fourni par NEEM (images des talents publics) : sans espace.
    SYSTEM = "system"


@dataclass(frozen=True, slots=True)
class FileType:
    kind: MediaKind
    extension: str
    label: str


# Type MIME canonique → nature, extension du fichier stocké, libellé pour les messages.
FILE_TYPES: dict[str, FileType] = {
    "image/jpeg": FileType(MediaKind.IMAGE, "jpg", "JPG"),
    "image/png": FileType(MediaKind.IMAGE, "png", "PNG"),
    "image/webp": FileType(MediaKind.IMAGE, "webp", "WebP"),
    "video/mp4": FileType(MediaKind.VIDEO, "mp4", "MP4"),
    "video/quicktime": FileType(MediaKind.VIDEO, "mov", "MOV"),
    "audio/mpeg": FileType(MediaKind.AUDIO, "mp3", "MP3"),
    "audio/wav": FileType(MediaKind.AUDIO, "wav", "WAV"),
    "audio/mp4": FileType(MediaKind.AUDIO, "m4a", "M4A"),
}

# Variantes envoyées par les navigateurs (Chrome sous Windows : audio/x-m4a…).
MIME_ALIASES = {
    "image/jpg": "image/jpeg",
    "image/pjpeg": "image/jpeg",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/vnd.wave": "audio/wav",
    "audio/x-m4a": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/mp3": "audio/mpeg",
}

MB = 1024 * 1024
MAX_SIZE: dict[MediaKind, int] = {
    MediaKind.IMAGE: 15 * MB,
    MediaKind.VIDEO: 500 * MB,
    MediaKind.AUDIO: 50 * MB,
}

KIND_LABEL = {MediaKind.IMAGE: "une image", MediaKind.VIDEO: "une vidéo", MediaKind.AUDIO: "un son"}

ACCEPTED_LABELS = ", ".join(file_type.label for file_type in FILE_TYPES.values())


def canonical_mime(mime: str) -> str:
    mime = mime.split(";")[0].strip().lower()
    return MIME_ALIASES.get(mime, mime)


def human_size(size: int) -> str:
    if size >= 1024 * MB:
        return f"{size / (1024 * MB):.1f} Go".replace(".", ",")
    return f"{max(size / MB, 0.1):.1f} Mo".replace(".", ",").replace(",0 ", " ")


def mime_check_sql() -> str:
    """Contrainte CHECK : type MIME autorisé ET cohérent avec kind."""
    by_kind: dict[MediaKind, list[str]] = {}
    for mime, file_type in FILE_TYPES.items():
        by_kind.setdefault(file_type.kind, []).append(f"'{mime}'")
    return " OR ".join(
        f"(kind = '{kind.value}' AND mime_type IN ({', '.join(mimes)}))"
        for kind, mimes in by_kind.items()
    )
