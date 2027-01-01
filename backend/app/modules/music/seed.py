"""Charge les musiques de NEEM depuis data/tracks.yaml, avec leurs fichiers.

Relançable sans doublon : une musique est retrouvée par son id. Les fichiers vont dans le stockage
privé, à une adresse fixe (system/music/<id>.mp3).
"""

import io
import uuid
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.media.models import Media
from app.modules.media.probe import av_metadata
from app.modules.media.rules import MediaKind, MediaSource, MediaStatus
from app.modules.media.storage import StorageBackend
from app.modules.music.models import MusicTrack
from app.modules.music.rules import LICENSE_MAX, SOURCE_MAX, TITLE_MAX, Mood

DATA_DIR = Path(__file__).parent / "data"


class TrackEntry(BaseModel):
    """Une ligne de tracks.yaml."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    title: str = Field(max_length=TITLE_MAX)
    mood: Mood
    # Fichier MP3 de data/.
    file: str
    license: str = Field(max_length=LICENSE_MAX)
    source: str = Field(max_length=SOURCE_MAX)


@cache
def load_tracks() -> list[TrackEntry]:
    raw = yaml.safe_load((DATA_DIR / "tracks.yaml").read_text(encoding="utf-8"))
    return [TrackEntry.model_validate(row) for row in raw["tracks"]]


async def seed_music(db: AsyncSession, storage: StorageBackend) -> tuple[int, int]:
    """Met la base et le stockage à l'image de tracks.yaml. Renvoie (musiques créées, fichiers
    envoyés)."""
    created = sent = 0
    for entry in load_tracks():
        content = (DATA_DIR / entry.file).read_bytes()
        track = await db.get(MusicTrack, entry.id)
        media = await db.get(Media, track.media_id) if track else None
        if media is None or media.size_bytes != len(content):
            key = f"system/music/{entry.id}.mp3"
            await storage.write(key, content, content_type="audio/mpeg")
            sent += 1
            media = media or Media(kind=MediaKind.AUDIO, source=MediaSource.SYSTEM)
            media.status, media.storage_key, media.mime_type = MediaStatus.READY, key, "audio/mpeg"
            media.original_name, media.size_bytes = entry.file, len(content)
            media.duration_ms = av_metadata(io.BytesIO(content), MediaKind.AUDIO).duration_ms
            db.add(media)
            await db.flush()
        if track is None:
            track = MusicTrack(id=entry.id)
            db.add(track)
            created += 1
        track.media_id, track.title, track.mood = media.id, entry.title, entry.mood
        track.license, track.source = entry.license, entry.source
        await db.flush()
    return created, sent
