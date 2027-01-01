# ruff: noqa: F401, F811
"""Bibliothèque de musiques : celles de NEEM, import par un espace, droits."""

import io
import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.modules.ai_gateway.fake import sample_video, sample_voice
from app.modules.media.models import Media
from app.modules.media.probe import av_metadata
from app.modules.media.rules import MediaKind, MediaSource
from app.modules.media.service import save_generated_media
from app.modules.music import service
from app.modules.music.models import MusicTrack
from app.modules.music.rules import Mood
from app.modules.music.seed import DATA_DIR, load_tracks, seed_music
from tests.test_casting import aicha, client, kofi, storage
from tests.test_media import FakeStorage
from tests.test_products import User


async def sound(
    user: User, sessions: Any, storage: FakeStorage, kind: MediaKind = MediaKind.AUDIO
) -> str:
    """Un fichier déjà envoyé dans l'espace de cette personne."""
    audio = kind == MediaKind.AUDIO
    async with sessions() as db, db.begin():
        media = await save_generated_media(
            db,
            storage,
            workspace_id=uuid.UUID(user.workspace),
            content=sample_voice(3, 2) if audio else sample_video(1, "9:16", 1),
            kind=kind,
            mime="audio/wav" if audio else "video/mp4",
            original_name="afro.wav",
            source=MediaSource.UPLOAD,
        )
    return str(media.id)


def body(media_id: str, **changes: Any) -> dict[str, Any]:
    return {"media_id": media_id, "title": " Afro d’été ", "rights_confirmed": True} | changes


def test_les_musiques_neem_ont_licence_et_fichier() -> None:
    tracks = load_tracks()
    assert {t.mood for t in tracks} == set(Mood) and len({t.id for t in tracks}) == len(tracks)
    for track in tracks:
        content = (DATA_DIR / track.file).read_bytes()
        length = av_metadata(io.BytesIO(content), MediaKind.AUDIO).duration_ms or 0
        assert 45_000 < length < 90_000 and len(content) < 2_000_000, track.title
        assert track.license and track.source


async def test_chargement_relancable_puis_ecoute(
    aicha: User, sessions: Any, storage: FakeStorage
) -> None:
    total = len(load_tracks())
    async with sessions() as db, db.begin():
        assert await seed_music(db, storage) == (total, total)
    async with sessions() as db, db.begin():
        assert await seed_music(db, storage) == (0, 0)
        assert await db.scalar(select(func.count()).select_from(MusicTrack)) == total
    listed = await aicha.ok("GET", "/music")
    assert len(listed) == total
    assert all(t["url"] and t["mood"] and not t["is_imported"] for t in listed)
    # Retirée : elle n'est plus proposée.
    async with sessions() as db, db.begin():
        (await db.get_one(MusicTrack, load_tracks()[0].id)).is_active = False
    assert len(await aicha.ok("GET", "/music")) == total - 1


async def test_import_reserve_a_l_espace(
    aicha: User, kofi: User, sessions: Any, storage: FakeStorage
) -> None:
    media_id = await sound(aicha, sessions, storage)
    response = await aicha.call("POST", "/music", body(media_id))
    assert response.status_code == 201
    track = response.json()
    assert (track["title"], track["mood"], track["is_imported"]) == ("Afro d’été", None, True)
    assert track["duration_ms"] == 2000 and track["url"]
    async with sessions() as db:
        row = await db.get_one(MusicTrack, uuid.UUID(track["id"]))
        assert row.rights_confirmed_at is not None
    # Même fichier ajouté deux fois : une seule musique.
    again = (await aicha.call("POST", "/music", body(media_id, title="Été"))).json()
    assert again["id"] == track["id"]
    assert [t["title"] for t in await aicha.ok("GET", "/music")] == ["Été"]

    assert await kofi.ok("GET", "/music") == []
    assert (await kofi.call("POST", "/music", body(media_id))).status_code == 404
    assert (await kofi.call("DELETE", f"/music/{track['id']}")).status_code == 404
    assert (await aicha.call("DELETE", f"/music/{track['id']}")).status_code == 204
    assert await aicha.ok("GET", "/music") == []
    assert (await aicha.call("DELETE", f"/music/{track['id']}")).status_code == 404


async def test_imports_refuses(
    aicha: User, sessions: Any, storage: FakeStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refused(**changes: Any) -> str:
        response = await aicha.call("POST", "/music", body(media_id, **changes))
        assert response.status_code == 422, response.text
        return str(response.json()["error"]["code"])

    media_id = await sound(aicha, sessions, storage)
    assert await refused(rights_confirmed=False) == "music_rights"
    monkeypatch.setattr(service, "IMPORT_MAX_S", 1)
    assert await refused() == "music_too_long"
    media_id = await sound(aicha, sessions, storage, MediaKind.VIDEO)
    assert await refused() == "music_invalid"


async def test_la_base_refuse_une_musique_sans_droits(
    aicha: User, sessions: Any, storage: FakeStorage
) -> None:
    media_id = uuid.UUID(await sound(aicha, sessions, storage))
    for owner in (None, uuid.UUID(aicha.workspace)):
        with pytest.raises(IntegrityError, match="ck_music_tracks_rights"):
            async with sessions() as db, db.begin():
                db.add(MusicTrack(workspace_id=owner, media_id=media_id, title="Sans droits"))
