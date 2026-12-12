from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.modules.media.rules import MediaKind, MediaSource, MediaStatus
from app.modules.media.service import SignedMedia


class UploadRequest(BaseModel):
    kind: MediaKind
    mime: str = Field(max_length=100)
    size: int = Field(gt=0, description="Taille en octets")
    filename: str | None = Field(default=None, max_length=1000)


class MediaOut(BaseModel):
    id: UUID
    kind: MediaKind
    status: MediaStatus
    source: MediaSource
    original_name: str | None
    mime_type: str
    size_bytes: int
    width: int | None
    height: int | None
    duration_ms: int | None
    created_at: datetime
    # URL de lecture signées (1 h), présentes quand le média est prêt.
    url: str | None = None
    thumbnail_url: str | None = None
    urls_expire_at: datetime | None = None

    @classmethod
    def of(cls, signed: SignedMedia) -> "MediaOut":
        media = signed.media
        return cls(
            id=media.id,
            kind=media.kind,
            status=media.status,
            source=media.source,
            original_name=media.original_name,
            mime_type=media.mime_type,
            size_bytes=media.size_bytes,
            width=media.width,
            height=media.height,
            duration_ms=media.duration_ms,
            created_at=media.created_at,
            url=signed.url,
            thumbnail_url=signed.thumbnail_url,
            urls_expire_at=signed.expires_at,
        )


class UploadTarget(BaseModel):
    url: str
    method: str
    headers: dict[str, str]


class UploadTicketOut(BaseModel):
    media: MediaOut
    upload: UploadTarget
