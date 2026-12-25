"""Charge les talents publics de NEEM depuis data/talents.yaml, avec leurs images.

Relançable sans doublon : un talent est retrouvé par son id, une image par sa place
(media.talent_id, media.talent_slot). Les images vont dans le stockage privé, à une adresse fixe
(system/talents/<talent>/<place>.webp) ; elles se lisent par URL signée, comme tout média.
"""

import uuid
from dataclasses import dataclass, field
from functools import cache
from io import BytesIO
from pathlib import Path

import yaml
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.media.models import Media
from app.modules.media.rules import MediaKind, MediaSource, MediaStatus
from app.modules.media.storage import StorageBackend
from app.modules.talents.models import Talent
from app.modules.talents.rules import AGE_MAX, AGE_MIN, TalentSlot, TalentTag

DATA_DIR = Path(__file__).parent / "data"
IMAGES_DIR = DATA_DIR / "images"
VOICE_PROVIDER = "elevenlabs"


class TalentEntry(BaseModel):
    """Une ligne de talents.yaml."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    name: str = Field(max_length=80)
    age: int = Field(ge=AGE_MIN, le=AGE_MAX)
    city: str = Field(max_length=80)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    role_label: str = Field(max_length=80)
    style: str = Field(max_length=200)
    personality: str = Field(max_length=200)
    languages: list[str] = Field(min_length=1)
    tags: list[TalentTag] = Field(min_length=1)
    identity_prompt: str = Field(min_length=40)
    seed: int = Field(ge=0)
    voice_id: str | None = Field(default=None, max_length=80)
    voice_label: str | None = Field(default=None, max_length=60)
    # Place → nom d'un fichier de data/images (sans .webp). Le portrait est obligatoire ; pas
    # d'extrait de voix ici : il est généré à la première écoute.
    images: dict[TalentSlot, str]

    @model_validator(mode="after")
    def _check_images(self) -> "TalentEntry":
        if TalentSlot.PORTRAIT not in self.images:
            raise ValueError(f"{self.name} : portrait manquant")
        if TalentSlot.VOICE_SAMPLE in self.images:
            raise ValueError(f"{self.name} : l'extrait de voix est généré, pas fourni")
        for name in self.images.values():
            if not (IMAGES_DIR / f"{name}.webp").is_file():
                raise ValueError(f"{self.name} : image {name}.webp introuvable")
        return self


@cache
def load_talents() -> list[TalentEntry]:
    raw = yaml.safe_load((DATA_DIR / "talents.yaml").read_text(encoding="utf-8"))
    entries = [TalentEntry.model_validate(row) for row in raw["talents"]]
    ids = [entry.id for entry in entries]
    if len(set(ids)) != len(ids):
        raise ValueError("talents.yaml : deux talents ont le même id")
    return entries


def storage_key(talent_id: uuid.UUID, slot: TalentSlot, extension: str) -> str:
    return f"system/talents/{talent_id}/{slot.value}.{extension}"


@dataclass
class SeedReport:
    created: int = 0
    updated: int = 0
    images: int = 0
    skipped: list[str] = field(default_factory=list)


async def seed_talents(
    db: AsyncSession, storage: StorageBackend | None, entries: list[TalentEntry] | None = None
) -> SeedReport:
    """Met la base (et le stockage, si `storage`) à l'image de talents.yaml."""
    report = SeedReport()
    for entry in entries or load_talents():
        talent = await db.get(Talent, entry.id)
        values = entry.model_dump(exclude={"id", "images"})
        values["tags"] = [tag.value for tag in entry.tags]
        values["voice_provider"] = VOICE_PROVIDER if entry.voice_id else None
        if talent is None:
            talent = Talent(id=entry.id, workspace_id=None, created_by=None, **values)
            db.add(talent)
            report.created += 1
        else:
            for name, value in values.items():
                setattr(talent, name, value)
            report.updated += 1
        await db.flush()
        for slot, name in entry.images.items():
            report.images += await _image(db, storage, entry.id, slot, name)
    return report


async def _image(
    db: AsyncSession,
    storage: StorageBackend | None,
    talent_id: uuid.UUID,
    slot: TalentSlot,
    name: str,
) -> int:
    """Crée ou remplace l'image d'une place. Renvoie 1 si le fichier a été (r)envoyé."""
    content = (IMAGES_DIR / f"{name}.webp").read_bytes()
    with Image.open(BytesIO(content)) as image:
        width, height = image.size
    key = storage_key(talent_id, slot, "webp")
    media = await db.scalar(
        select(Media).where(Media.talent_id == talent_id, Media.talent_slot == slot)
    )
    if media is not None and media.size_bytes == len(content) and media.storage_key == key:
        return 0  # déjà à jour
    if storage is not None:
        await storage.write(key, content, content_type="image/webp")
    if media is None:
        media = Media(talent_id=talent_id, talent_slot=slot)
        db.add(media)
    media.workspace_id = None
    media.kind = MediaKind.IMAGE
    media.status = MediaStatus.READY
    media.source = MediaSource.SYSTEM
    media.storage_key = key
    media.original_name = f"{name}.webp"
    media.mime_type = "image/webp"
    media.size_bytes = len(content)
    media.width, media.height = width, height
    media.duration_ms = None
    media.thumbnail_key = None
    media.deleted_at = None
    await db.flush()
    return 1
