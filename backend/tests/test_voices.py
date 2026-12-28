"""Bibliothèque de voix : import depuis ElevenLabs, recherche et filtres, extrait gardé chez nous.

ElevenLabs n'est jamais appelé : ses réponses sont simulées par respx.
"""

import io
import uuid
import wave
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import create_app
from app.modules.media import service as media_service
from app.modules.media.models import Media
from app.modules.media.probe import audio_mime
from app.modules.media.rules import MediaKind, MediaSource
from app.modules.media.storage import get_storage
from app.modules.voices.models import Voice
from app.modules.voices.sync import API_URL, ElevenLabs, account_voice, shared_voice, sync_voices
from tests.conftest import TokenFactory
from tests.test_media import FakeStorage
from tests.test_products import User

Json = dict[str, Any]
TONY, ALIMATA, OLA, MARK, INACTIVE = (str(uuid.UUID(int=n)) for n in range(1, 6))
PREVIEW = "https://storage.googleapis.com/eleven-public-prod/{}.mp3"


def add_voices(db: AsyncSession) -> None:
    """Quatre voix proposées et une retirée."""

    def voice(id_: str, name: str, **values: Any) -> Voice:
        return Voice(
            **{
                "id": uuid.UUID(id_),
                "name": name,
                "description": "",
                "gender": "male",
                "age": "young",
                "languages": ["fr"],
                "accent": "african",
                "use": "advertisement",
                "preview_url": PREVIEW.format(name[:4]),
                "popularity": 10,
                "provider": "elevenlabs",
                "provider_voice_id": f"ref-{id_[-1]}",
                **values,
            }
        )

    db.add_all(
        [
            voice(TONY, "Tony - Punchy Ad", popularity=900, languages=["fr", "en"]),
            voice(
                ALIMATA,
                "Alimata - Welcoming",
                gender="female",
                age="middle_aged",
                use="conversational",
                description="Great for customer service.",
            ),
            voice(OLA, "Ola - Storyteller", languages=["en"], accent="nigerian"),
            voice(
                MARK,
                "Mark - Natural",
                languages=["en", "fr"],
                accent="american",
                popularity=18_747_181_770,
                gender=None,
                age=None,
                use=None,
            ),
            voice(INACTIVE, "Partie - Gone", is_active=False),
        ]
    )


def sound() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(bytes(16000))
    return buffer.getvalue()


def no_download(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Remplace le téléchargement des extraits ; renvoie la liste des adresses demandées."""
    asked: list[str] = []

    async def download(url: str, headers: Any = None) -> tuple[bytes, str]:
        asked.append(url)
        return sound(), "audio/wav"

    monkeypatch.setattr(media_service, "download_file", download)
    return asked


@pytest.fixture
def storage(tmp_path: Path) -> FakeStorage:
    return FakeStorage(tmp_path)


@pytest.fixture
async def client(sessions: Any, storage: FakeStorage) -> AsyncIterator[AsyncClient]:
    async with sessions() as db, db.begin():
        add_voices(db)
    app = create_app()
    app.dependency_overrides[get_storage] = lambda: storage
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as http:
        yield http


@pytest.fixture
async def aicha(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, "aicha@neem.studio").login()


# ── Recherche ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        # Accents d'Afrique d'abord, puis popularité ; jamais une voix retirée.
        ("", [TONY, ALIMATA, OLA, MARK]),
        # Langue d'origine seulement : Mark parle aussi français, mais c'est une voix anglaise.
        ("language=fr", [TONY, ALIMATA]),
        ("language=en", [OLA, MARK]),
        ("language=en&african=true", [OLA]),
        ("language=fr&gender=female&age=middle_aged&use=conversational", [ALIMATA]),
        ("african=true", [TONY, ALIMATA, OLA]),
        ("accent=nigerian", [OLA]),
        ("gender=female", [ALIMATA]),
        ("age=young", [TONY, OLA]),
        ("use=conversational", [ALIMATA]),
        ("q=alimata", [ALIMATA]),
        ("q=customer%20welcoming", [ALIMATA]),
        # Début de mot : « nat » trouve Natural, « ustomer » ne trouve pas customer.
        ("q=nat", [MARK]),
        ("q=ustomer", []),
        ("q=100%25", []),
        ("q=(", []),
        ("limit=1&offset=1", [ALIMATA]),
    ],
)
async def test_recherche_et_filtres(aicha: User, query: str, expected: list[str]) -> None:
    page = await aicha.ok("GET", f"/voices?{query}")
    assert [v["id"] for v in page["items"]] == expected
    assert page["total"] == (4 if "limit" in query else len(expected))


async def test_filtres_et_fiche(aicha: User) -> None:
    filters = await aicha.ok("GET", "/voices/filters?language=en")
    assert {f["value"]: f["count"] for f in filters["languages"]} == {"fr": 2, "en": 2}
    assert {f["value"] for f in filters["accents"]} == {"nigerian", "american"}
    voice = await aicha.ok("GET", f"/voices/{TONY}")
    assert voice["name"] == "Tony - Punchy Ad"
    # Données internes : jamais envoyées à l'écran.
    assert not {"provider", "provider_voice_id", "preview_url", "popularity"} & set(voice)
    assert (await aicha.call("GET", f"/voices/{uuid.uuid4()}")).status_code == 404
    assert (await aicha.call("GET", "/voices?gender=neutre")).status_code == 422


# ── Extrait ─────────────────────────────────────────────────────────────────


async def test_extrait_copie_une_fois_puis_reutilise(
    aicha: User, sessions: Any, storage: FakeStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = no_download(monkeypatch)
    first = await aicha.ok("GET", f"/voices/{TONY}/sample")
    assert first["mime_type"] == "audio/wav" and first["duration_ms"] == 1000
    await aicha.ok("GET", f"/voices/{TONY}/sample")
    assert asked == [PREVIEW.format("Tony")]
    async with sessions() as db:
        [media] = await db.scalars(select(Media).where(Media.voice_id.is_not(None)))
    assert (media.kind, media.source) == (MediaKind.AUDIO, MediaSource.SYSTEM)
    assert media.workspace_id is None and media.storage_key in storage.objects


@respx.mock(assert_all_mocked=False)
async def test_extrait_mal_annonce_par_le_fournisseur(aicha: User, respx_mock: Any) -> None:
    """ElevenLabs annonce beaucoup de ses extraits en « text/plain » : le contenu fait foi."""
    respx_mock.get(PREVIEW.format("Tony")).mock(
        return_value=httpx.Response(200, content=sound(), headers={"content-type": "text/plain"})
    )
    sample = await aicha.ok("GET", f"/voices/{TONY}/sample")
    assert sample["mime_type"] == "audio/wav" and sample["duration_ms"] == 1000


@pytest.mark.parametrize(
    ("start", "mime"),
    [
        (b"ID3\x04", "audio/mpeg"),
        (b"\xff\xfb\x90", "audio/mpeg"),
        (b"RIFF\x00\x00\x00\x00WAVE", "audio/wav"),
        (b"\x00\x00\x00\x20ftypM4A ", "audio/mp4"),
        (b"<html>", None),
        (b"", None),
    ],
)
def test_type_lu_dans_le_fichier(start: bytes, mime: str | None) -> None:
    assert audio_mime(start) == mime


@respx.mock(assert_all_mocked=False)
async def test_extrait_injoignable(aicha: User, sessions: Any, respx_mock: Any) -> None:
    respx_mock.get(PREVIEW.format("Tony")).mock(return_value=httpx.Response(404))
    response = await aicha.call("GET", f"/voices/{TONY}/sample")
    assert response.status_code == 502 and response.json()["error"]["code"] == "voice_failed"
    respx_mock.get(PREVIEW.format("Tony")).mock(
        return_value=httpx.Response(200, content=b"pas un son", headers={"content-type": "a/b"})
    )
    assert (await aicha.call("GET", f"/voices/{TONY}/sample")).status_code == 502
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Media)) == 0


async def test_un_media_n_est_pas_a_un_talent_et_a_une_voix(db_session: AsyncSession) -> None:
    from app.modules.talents.seed import seed_talents

    await seed_talents(db_session, None)
    add_voices(db_session)
    await db_session.flush()
    portrait = await db_session.scalar(select(Media).where(Media.talent_slot == "portrait"))
    assert portrait is not None
    portrait.voice_id = uuid.UUID(TONY)
    with pytest.raises(IntegrityError, match="talent_or_voice"):
        await db_session.flush()


# ── Import ──────────────────────────────────────────────────────────────────


def raw(ref: str, **values: Any) -> Json:
    return {
        "voice_id": ref,
        "name": "Awa - Sunny",
        "description": "Voix  claire\n",
        "gender": "female",
        "age": "middle-aged",
        "use_case": "social_media",
        "accent": "African",
        "language": "fr",
        "verified_languages": [{"language": "fr"}, {"language": "wo"}, {"language": "fr"}],
        "preview_url": PREVIEW.format(ref),
        "rate": 1.0,
        "fiat_rate": None,
        "notice_period": 730,
        "usage_character_count_1y": 42,
        **values,
    }


def test_ce_qui_est_garde_d_une_voix() -> None:
    row = shared_voice(raw("a"))
    assert row is not None
    assert row["description"] == "Voix claire" and row["accent"] == "african"
    assert (row["gender"], row["age"], row["use"]) == ("female", "middle_aged", "social_media")
    assert row["languages"] == ["fr", "wo"] and row["popularity"] == 42
    unknown = shared_voice(raw("a", gender="neutral", age="", use_case="autre", accent=None))
    assert unknown is not None
    assert [unknown[k] for k in ("gender", "age", "use", "accent")] == [None] * 4


@pytest.mark.parametrize(
    "values",
    [
        {"rate": 2.0},
        {"fiat_rate": 0.125},
        {"notice_period": None},
        {"notice_period": 0},
        {"preview_url": None},
        {"preview_url": "http://exemple.test/a.mp3"},
        {"language": None, "verified_languages": None},
    ],
)
def test_voix_ecartee(values: Json) -> None:
    assert shared_voice(raw("a", **values)) is None


def test_voix_du_compte() -> None:
    labels = {"language": "en", "gender": "male", "age": "old", "use_case": "advertisement"}
    mine = {
        "voice_id": "bill",
        "name": "Bill - Wise",
        "labels": labels,
        "preview_url": PREVIEW.format("bill"),
    }
    row = account_voice({**mine, "category": "premade"})
    assert row is not None and row["age"] == "old" and row["languages"] == ["en"]
    # Les clones du compte ne sont pas publics.
    assert account_voice({**mine, "category": "cloned"}) is None


async def sync(sessions: Any, *pages: list[Json], total: int) -> Any:
    """Un import, avec ces pages de la bibliothèque partagée."""
    with respx.mock(base_url=API_URL) as router:
        router.get("/v2/voices").mock(
            return_value=httpx.Response(200, json={"voices": [], "has_more": False})
        )
        answers = [
            httpx.Response(
                200,
                json={"voices": page, "has_more": n + 1 < len(pages), "total_count": total},
            )
            for n, page in enumerate(pages)
        ]
        # La 1re demande est refusée : trop rapide.
        router.get("/v1/shared-voices").mock(side_effect=[httpx.Response(429), *answers])
        async with ElevenLabs("cle", retry_s=0) as source:
            return await sync_voices(sessions, source)


async def test_import_relancable(sessions: Any) -> None:
    async def voices() -> dict[str, Voice]:
        async with sessions() as db:
            return {v.provider_voice_id: v for v in await db.scalars(select(Voice))}

    # « b » arrive deux fois : la liste a bougé pendant la lecture.
    report = await sync(sessions, [raw("a"), raw("b")], [raw("b"), raw("c")], total=3)
    assert (report.received, report.kept, report.deactivated) == (3, 3, 0) and report.complete
    before = await voices()

    # « a » change de nom, « b » devient payante, « c » disparaît.
    report = await sync(sessions, [raw("a", name="Awa - Douce"), raw("b", rate=2)], total=2)
    assert report.deactivated == 2
    after = await voices()
    assert after["a"].id == before["a"].id and after["a"].name == "Awa - Douce"
    assert {ref: v.is_active for ref, v in after.items()} == {"a": True, "b": False, "c": False}

    # Liste incomplète : rien n'est désactivé ; une voix revenue est de nouveau proposée.
    report = await sync(sessions, [raw("c")], total=50)
    assert not report.complete and report.deactivated == 0
    assert {ref: v.is_active for ref, v in (await voices()).items()} == {
        "a": True,
        "b": False,
        "c": True,
    }
