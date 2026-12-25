"""Bibliothèque de talents : seed des 12 talents publics, liste, fiche, voix, droits, media.

Sans fournisseur réel : la voix vient de FakeTTSProvider (mode factice).
"""

import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import create_app
from app.modules.ai_gateway import fake
from app.modules.catalog import service as catalog_service
from app.modules.catalog.seed import seed_catalog
from app.modules.media.models import Media
from app.modules.media.rules import MediaKind, MediaSource, MediaStatus
from app.modules.media.storage import get_storage
from app.modules.talents.models import Talent
from app.modules.talents.rules import TalentSlot
from app.modules.talents.seed import load_talents, seed_talents
from tests.conftest import TokenFactory
from tests.test_media import FakeStorage
from tests.test_products import CATALOG, User

Json = dict[str, Any]
TALENTS = {t.name.split()[0]: t for t in load_talents()}
AICHA = str(TALENTS["Aïcha"].id)


@pytest.fixture
def storage(tmp_path: Path) -> FakeStorage:
    return FakeStorage(tmp_path)


@pytest.fixture
async def client(
    sessions: Any, tokens: TokenFactory, storage: FakeStorage
) -> AsyncIterator[AsyncClient]:
    async with sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
        await seed_talents(db, storage)
    catalog_service.invalidate_cache()
    app = create_app()
    app.dependency_overrides[get_storage] = lambda: storage
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as http:
        yield http
    catalog_service.invalidate_cache()


@pytest.fixture
async def aicha(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, "aicha@neem.studio").login()


@pytest.fixture
async def kofi(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, "kofi@neem.studio").login()


# ── Seed ────────────────────────────────────────────────────────────────────


def test_douze_talents_avec_portrait_et_identite() -> None:
    entries = load_talents()
    assert len(entries) == 12
    assert {e.name.split()[0] for e in entries} == {
        *("Aïcha", "Awa", "Kofi", "Mariama", "Yann", "Nadia"),
        *("Moussa", "Fatou", "Ibrahim", "Ndèye", "Ama", "Tunde"),
    }
    assert all(TalentSlot.PORTRAIT in e.images and e.identity_prompt for e in entries)
    assert len(TALENTS["Aïcha"].images) == 11  # portrait + 4 vues + 6 expressions


async def test_seed_relancable_sans_doublon(db_session: AsyncSession, tmp_path: Path) -> None:
    storage = FakeStorage(tmp_path)
    first = await seed_talents(db_session, storage)
    again = await seed_talents(db_session, storage)
    assert (first.created, first.images) == (12, 22)
    assert (again.created, again.updated, again.images) == (0, 12, 0)
    count = await db_session.scalar(
        select(func.count()).select_from(Media).where(Media.source == MediaSource.SYSTEM)
    )
    assert count == 22
    portrait = await db_session.scalar(
        select(Media).where(
            Media.talent_id == TALENTS["Kofi"].id, Media.talent_slot == TalentSlot.PORTRAIT
        )
    )
    assert portrait is not None and portrait.workspace_id is None
    assert portrait.storage_key in storage.objects


async def test_media_sans_espace_reserve_aux_fichiers_neem(db_session: AsyncSession) -> None:
    media = Media(
        workspace_id=None,
        kind=MediaKind.IMAGE,
        status=MediaStatus.READY,
        source=MediaSource.UPLOAD,
        storage_key=f"x/{uuid.uuid4()}.png",
        mime_type="image/png",
        size_bytes=10,
    )
    db_session.add(media)
    with pytest.raises(IntegrityError, match="workspace_or_system"):
        await db_session.flush()


# ── API ─────────────────────────────────────────────────────────────────────


async def test_liste_filtres_et_recherche(aicha: User) -> None:
    talents = await aicha.ok("GET", "/talents")
    assert len(talents) == 12
    assert all(t["portrait_url"] and t["is_public"] for t in talents)
    podcast = {t["name"] for t in await aicha.ok("GET", "/talents?tag=podcast")}
    assert podcast == {"Awa S.", "Kofi A.", "Fatou N.", "Ibrahim S."}
    dakar = {t["name"] for t in await aicha.ok("GET", "/talents?q=dakar")}
    assert dakar == {"Mariama D.", "Fatou N.", "Ibrahim S.", "Ndèye B."}
    assert (await aicha.call("GET", "/talents?tag=inconnu")).status_code == 422


async def test_fiche_d_aicha(aicha: User) -> None:
    sheet = await aicha.ok("GET", f"/talents/{AICHA}")
    assert (sheet["name"], sheet["age"], sheet["city"]) == ("Aïcha K.", 26, "Abidjan")
    assert sheet["languages"] == ["FR", "Nouchi"] and sheet["voice_label"] == "Douce · FR-CI"
    assert [v["label"] for v in sheet["views"]] == ["Face", "Trois-quarts", "Profil", "En pied"]
    assert len(sheet["expressions"]) == 6 and all(v["url"] for v in sheet["expressions"])
    assert sheet["usage_count"] == 0 and sheet["can_edit"] is False
    # Données internes : jamais envoyées à l'écran.
    assert not {"identity_prompt", "seed", "voice_id"} & set(sheet)
    other = await aicha.ok("GET", f"/talents/{TALENTS['Kofi'].id}")
    assert other["views"] == [] and other["expressions"] == []


async def test_talent_public_non_modifiable(aicha: User) -> None:
    response = await aicha.call("PATCH", f"/talents/{AICHA}", {"name": "Autre"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "talent_public"


async def test_talent_de_l_espace_visible_et_modifiable_par_lui_seul(
    aicha: User, kofi: User, sessions: Any
) -> None:
    async with sessions() as db, db.begin():
        mine = Talent(
            workspace_id=uuid.UUID(aicha.workspace),
            name="Bintou",
            age=24,
            city="Abidjan",
            country="CI",
            role_label="Vendeuse",
            style="Wax",
            personality="Drôle",
            languages=["FR"],
            tags=["ugc"],
            identity_prompt="Young Ivorian woman with short braids and a bright smile.",
            seed=1,
        )
        db.add(mine)
    names = [t["name"] for t in await aicha.ok("GET", "/talents")]
    assert names[0] == "Bintou" and len(names) == 13  # ceux de l'espace d'abord
    assert len(await kofi.ok("GET", "/talents")) == 12
    assert (await kofi.call("GET", f"/talents/{mine.id}")).status_code == 404
    edited = await aicha.ok("PATCH", f"/talents/{mine.id}", {"name": "Bintou K."})
    assert edited["name"] == "Bintou K." and edited["can_edit"] and not edited["is_public"]


async def test_les_images_neem_ne_sont_pas_dans_la_mediatheque(aicha: User, sessions: Any) -> None:
    async with sessions() as db:
        ids = list(await db.scalars(select(Media.id).where(Media.workspace_id.is_(None))))
    assert ids
    listed = await aicha.ok("GET", f"/media?ids={','.join(map(str, ids[:5]))}")
    assert listed == []


async def test_voix_generee_une_fois_puis_reutilisee(
    aicha: User, sessions: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    said: list[tuple[str, str]] = []
    original = fake.FakeTTSProvider.generate

    async def spy(self: Any, text: str, voice: str, **kwargs: Any) -> Any:
        said.append((text, voice))
        return await original(self, text, voice, **kwargs)

    monkeypatch.setattr(fake.FakeTTSProvider, "generate", spy)
    first = await aicha.ok("GET", f"/talents/{AICHA}/voice-sample")
    assert first["mime_type"] == "audio/wav" and first["duration_ms"] > 500
    [(text, voice)] = said
    assert text.startswith("Bonjour, moi c’est Aïcha. Je suis testeuse beauté à Abidjan")
    assert voice == TALENTS["Aïcha"].voice_id

    started = time.perf_counter()
    again = await aicha.ok("GET", f"/talents/{AICHA}/voice-sample")
    assert time.perf_counter() - started < 2
    assert len(said) == 1 and again["mime_type"] == "audio/wav"
    async with sessions() as db:
        sample = await db.scalar(
            select(Media).where(
                Media.talent_id == TALENTS["Aïcha"].id,
                Media.talent_slot == TalentSlot.VOICE_SAMPLE,
            )
        )
    assert sample is not None and sample.workspace_id is None
    assert sample.source == MediaSource.SYSTEM and sample.kind == MediaKind.AUDIO

    english = await aicha.ok("GET", f"/talents/{TALENTS['Kofi'].id}/voice-sample")
    assert english["url"] and said[-1][0].startswith("Hi, I’m Kofi")


async def test_requete_elevenlabs_decrite_par_le_yaml() -> None:
    """La voix réelle passe par aggregators/elevenlabs.yaml : forme de la demande, son reçu."""
    import base64
    import json

    import respx
    from httpx import Response

    from app.core.config import get_settings
    from app.modules.ai_gateway.service import get_tts

    settings = get_settings().model_copy(
        update={
            "AI_PROVIDER_MODE": "real",
            "AI_TTS": "elevenlabs:eleven_multilingual_v2",
            "AI_KEYS": {"elevenlabs": SecretStr("cle-test")},
        }
    )
    audio = b"ID3" + bytes(200)
    url = "https://api.elevenlabs.io/v1/text-to-speech/voix-123/with-timestamps"
    with respx.mock(assert_all_called=True) as router:
        route = router.post(url).mock(
            return_value=Response(200, json={"audio_base64": base64.b64encode(audio).decode()})
        )
        provider = get_tts(settings)
        job = await provider.generate("Bonjour", "voix-123", language="fr")
        file = await provider.download(job.output_urls[0], MediaKind.AUDIO)
    request = route.calls[0].request
    assert request.headers["xi-api-key"] == "cle-test"
    assert request.url.params["output_format"] == "mp3_44100_128"
    body = json.loads(request.content)
    assert body["text"] == "Bonjour" and body["model_id"] == "eleven_multilingual_v2"
    assert body["language_code"] == "fr"
    assert job.is_done and (file.content, file.mime) == (audio, "audio/mpeg")
