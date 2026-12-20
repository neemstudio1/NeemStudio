"""Médias : envoi direct, vérifications, miniatures, URL signées, isolation des espaces."""

import io
import tempfile
import uuid
import wave
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import av
import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.main import create_app
from app.modules.accounts.models import Membership, MembershipRole
from app.modules.media import service
from app.modules.media.models import Media
from app.modules.media.rules import MediaKind, MediaSource, MediaStatus, canonical_mime, human_size
from app.modules.media.storage import ObjectInfo, S3Storage, UploadTarget, get_storage
from app.modules.media.tasks import get_thumbnail_queue
from tests.conftest import TokenFactory

AICHA = "aicha@neem.studio"
KOFI = "kofi@neem.studio"


# ── Fichiers de test ────────────────────────────────────────────────────────


def png(width: int = 1200, height: int = 800) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (240, 140, 30)).save(out, "PNG")
    return out.getvalue()


def mp4(seconds: int = 3) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "clip.mp4"
        with av.open(str(path), "w") as out:
            stream = out.add_stream("mpeg4", rate=25)
            stream.codec_context.width, stream.codec_context.height = 320, 240
            stream.codec_context.pix_fmt = "yuv420p"
            for index in range(seconds * 25):
                frame = av.VideoFrame.from_image(Image.new("RGB", (320, 240), (index * 3, 90, 200)))
                for packet in stream.encode(frame):
                    out.mux(packet)
            for packet in stream.encode():
                out.mux(packet)
        return path.read_bytes()


def wav(seconds: float = 2.0) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(16_000)
        file.writeframes(b"\x00\x00" * int(16_000 * seconds))
    return out.getvalue()


# ── Stockage simulé ─────────────────────────────────────────────────────────


class FakeStorage:
    """Stockage en mémoire ; les « URL » de lecture sont des fichiers locaux (lisibles par PyAV)."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.public: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, content_type: str) -> None:
        """Ce que fait le navigateur avec l'URL d'upload."""
        self.objects[key] = (data, content_type)

    async def create_upload_url(
        self, key: str, *, content_type: str, size: int, expires_in: int
    ) -> UploadTarget:
        return UploadTarget(
            url=f"https://upload.test/{key}", headers={"Content-Type": content_type}
        )

    async def create_read_urls(self, keys: list[str], *, expires_in: int) -> dict[str, str]:
        urls = {}
        for key in keys:
            if key in self.objects:
                path = self.folder / key.replace("/", "_")
                path.write_bytes(self.objects[key][0])
                urls[key] = str(path)
        return urls

    async def stat(self, key: str) -> ObjectInfo | None:
        if key not in self.objects:
            return None
        data, content_type = self.objects[key]
        return ObjectInfo(size=len(data), content_type=content_type)

    async def read(self, key: str) -> bytes:
        return self.objects[key][0]

    async def write(self, key: str, data: bytes, *, content_type: str) -> None:
        self.objects[key] = (data, content_type)

    async def write_public(self, key: str, data: bytes, *, content_type: str) -> None:
        self.public[key] = data

    async def delete(self, keys: list[str]) -> None:
        for key in keys:
            self.objects.pop(key, None)

    def public_url(self, key: str) -> str:
        return f"https://public.test/{key}"


@pytest.fixture
def storage(tmp_path: Path) -> FakeStorage:
    return FakeStorage(tmp_path)


@pytest.fixture
def queued() -> list[uuid.UUID]:
    return []


@pytest.fixture
async def client(
    sessions: async_sessionmaker[AsyncSession],
    tokens: TokenFactory,
    storage: FakeStorage,
    queued: list[uuid.UUID],
) -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_thumbnail_queue] = lambda: queued.append
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


class User:
    def __init__(self, client: AsyncClient, tokens: TokenFactory, email: str) -> None:
        self.client, self.headers = client, tokens.headers(email)
        self.workspace = ""

    async def login(self) -> "User":
        me = (await self.client.get("/api/me", headers=self.headers)).json()
        self.workspace = me["workspaces"][0]["id"]
        return self

    async def call(
        self, method: str, path: str, json: Any = None, workspace: str | None = None
    ) -> httpx.Response:
        headers = {**self.headers, "X-Workspace-Id": workspace or self.workspace}
        return await self.client.request(method, path, json=json, headers=headers)

    async def start(self, kind: str, mime: str, data: bytes, name: str = "f") -> dict[str, Any]:
        response = await self.call(
            "POST",
            "/api/media/upload-url",
            {"kind": kind, "mime": mime, "size": len(data), "filename": name},
        )
        assert response.status_code == 201, response.text
        body: dict[str, Any] = response.json()
        return body

    async def upload(
        self, storage: FakeStorage, kind: str, mime: str, data: bytes, name: str = "f"
    ) -> httpx.Response:
        ticket = await self.start(kind, mime, data, name)
        storage.put(key_of(ticket), data, mime)
        return await self.call("POST", f"/api/media/{ticket['media']['id']}/complete")


def key_of(ticket: dict[str, Any]) -> str:
    url: str = ticket["upload"]["url"]
    return url.removeprefix("https://upload.test/")


@pytest.fixture
async def aicha(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, AICHA).login()


@pytest.fixture
async def kofi(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, KOFI).login()


# ── Règles ──────────────────────────────────────────────────────────────────


def test_variantes_de_type_mime() -> None:
    assert canonical_mime("audio/x-m4a") == "audio/mp4"
    assert canonical_mime("Image/JPG; charset=binary") == "image/jpeg"
    assert human_size(2 * 1024**3) == "2,0 Go"
    assert human_size(500 * 1024**2) == "500 Mo"


async def test_exe_refuse_avec_message_clair(aicha: User) -> None:
    response = await aicha.call(
        "POST",
        "/api/media/upload-url",
        {"kind": "image", "mime": "application/x-msdownload", "size": 1000, "filename": "a.exe"},
    )
    assert response.status_code == 415
    error = response.json()["error"]
    assert error["code"] == "media_type_not_allowed"
    assert "JPG, PNG, WebP, MP4, MOV, MP3, WAV, M4A" in error["message"]


async def test_video_de_2_go_refusee(
    aicha: User, sessions: async_sessionmaker[AsyncSession]
) -> None:
    response = await aicha.call(
        "POST", "/api/media/upload-url", {"kind": "video", "mime": "video/mp4", "size": 2 * 1024**3}
    )
    assert response.status_code == 413
    assert response.json()["error"]["message"] == (
        "Fichier trop lourd (2,0 Go). Maximum pour une vidéo : 500 Mo."
    )
    async with sessions() as session:
        assert await session.scalar(select(Media)) is None  # rien n'a été créé


@pytest.mark.parametrize(
    ("kind", "mime", "size", "code"),
    [
        ("image", "image/png", 16 * 1024**2, "media_too_large"),
        ("audio", "audio/mpeg", 51 * 1024**2, "media_too_large"),
        ("video", "image/png", 1000, "media_kind_mismatch"),
    ],
)
async def test_limites_par_type(aicha: User, kind: str, mime: str, size: int, code: str) -> None:
    response = await aicha.call(
        "POST", "/api/media/upload-url", {"kind": kind, "mime": mime, "size": size}
    )
    assert response.json()["error"]["code"] == code


# ── Parcours complet ────────────────────────────────────────────────────────


async def test_import_d_une_photo_puis_miniature(
    aicha: User,
    storage: FakeStorage,
    queued: list[uuid.UUID],
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    ticket = await aicha.start("image", "image/png", png(), "C:\\Photos\\serum.png")
    media = ticket["media"]
    assert media["status"] == "uploading"
    assert media["original_name"] == "serum.png"
    key = key_of(ticket)
    assert key.startswith(f"ws/{aicha.workspace}/image/")
    assert key.endswith(f"/{media['id']}.png")
    assert ticket["upload"]["headers"] == {"Content-Type": "image/png"}

    storage.put(key, png(), "image/png")
    done = await aicha.call("POST", f"/api/media/{media['id']}/complete")
    assert done.status_code == 200, done.text
    ready = done.json()
    assert (ready["status"], ready["width"], ready["height"]) == ("ready", 1200, 800)
    assert ready["url"] and ready["urls_expire_at"]
    assert ready["thumbnail_url"] is None
    assert queued == [uuid.UUID(media["id"])]

    # La tâche Celery crée la miniature WebP (480 px de large).
    thumb_key = await service.generate_thumbnail(sessions, storage, uuid.UUID(media["id"]))
    assert thumb_key == key.replace(".png", ".thumb.webp")
    thumbnail = Image.open(io.BytesIO(storage.objects[thumb_key][0]))
    assert (thumbnail.format, thumbnail.size) == ("WEBP", (480, 320))
    # Rejouée, elle ne refait rien.
    assert await service.generate_thumbnail(sessions, storage, uuid.UUID(media["id"])) == thumb_key

    fetched = (await aicha.call("GET", f"/api/media/{media['id']}")).json()
    assert fetched["thumbnail_url"]
    # Appel répété : sans effet.
    again = await aicha.call("POST", f"/api/media/{media['id']}/complete")
    assert again.json()["status"] == "ready"


async def test_quatre_photos_listees_dans_l_ordre(aicha: User, storage: FakeStorage) -> None:
    ids = [
        (await aicha.upload(storage, "image", "image/jpeg", jpeg_bytes())).json()["id"]
        for _ in range(4)
    ]
    response = await aicha.call("GET", f"/api/media?ids={','.join(reversed(ids))}")
    assert [item["id"] for item in response.json()] == list(reversed(ids))
    assert all(item["url"] for item in response.json())


def jpeg_bytes() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (640, 640), (20, 120, 220)).save(out, "JPEG")
    return out.getvalue()


async def test_video_duree_dimensions_et_image_a_1_s(
    aicha: User, storage: FakeStorage, sessions: async_sessionmaker[AsyncSession]
) -> None:
    response = await aicha.upload(storage, "video", "video/mp4", mp4(3))
    video = response.json()
    assert (video["width"], video["height"]) == (320, 240)
    assert 2900 <= video["duration_ms"] <= 3100
    thumb_key = await service.generate_thumbnail(sessions, storage, uuid.UUID(video["id"]))
    assert thumb_key and Image.open(io.BytesIO(storage.objects[thumb_key][0])).format == "WEBP"


async def test_son_duree_sans_miniature(
    aicha: User, storage: FakeStorage, sessions: async_sessionmaker[AsyncSession]
) -> None:
    sound = (await aicha.upload(storage, "audio", "audio/x-wav", wav(2.0))).json()
    assert sound["mime_type"] == "audio/wav"
    assert 1900 <= sound["duration_ms"] <= 2100
    assert await service.generate_thumbnail(sessions, storage, uuid.UUID(sound["id"])) is None


# ── Fichiers non conformes après envoi ──────────────────────────────────────


async def test_exe_renomme_en_png_refuse_et_efface(
    aicha: User, storage: FakeStorage, sessions: async_sessionmaker[AsyncSession]
) -> None:
    fake = b"MZ\x90\x00" + b"\x00" * 2000  # en-tête d'un exécutable Windows
    ticket = await aicha.start("image", "image/png", fake, "photo.png")
    storage.put(key_of(ticket), fake, "image/png")
    response = await aicha.call("POST", f"/api/media/{ticket['media']['id']}/complete")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "media_unreadable"
    assert key_of(ticket) not in storage.objects
    async with sessions() as session:
        media = await session.get(Media, uuid.UUID(ticket["media"]["id"]))
        assert media is not None and media.status == MediaStatus.FAILED
    retry = await aicha.call("POST", f"/api/media/{ticket['media']['id']}/complete")
    assert retry.status_code == 409


async def test_fichier_recu_plus_gros_que_annonce(aicha: User, storage: FakeStorage) -> None:
    ticket = await aicha.start("image", "image/png", png())
    storage.put(key_of(ticket), png(2000, 2000), "image/png")
    response = await aicha.call("POST", f"/api/media/{ticket['media']['id']}/complete")
    assert response.json()["error"]["code"] == "media_size_mismatch"


async def test_fichier_pas_encore_arrive(aicha: User) -> None:
    ticket = await aicha.start("image", "image/png", png())
    response = await aicha.call("POST", f"/api/media/{ticket['media']['id']}/complete")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "media_not_uploaded"


# ── Isolation et droits ─────────────────────────────────────────────────────


async def test_media_d_un_autre_espace_404(aicha: User, kofi: User, storage: FakeStorage) -> None:
    media_id = (await aicha.upload(storage, "image", "image/png", png())).json()["id"]
    for method, path in [
        ("GET", f"/api/media/{media_id}"),
        ("POST", f"/api/media/{media_id}/complete"),
        ("DELETE", f"/api/media/{media_id}"),
    ]:
        response = await kofi.call(method, path)
        assert response.status_code == 404, (method, path)
        assert response.json()["error"]["code"] == "media_not_found"
    assert (await kofi.call("GET", f"/api/media?ids={media_id}")).json() == []
    # Kofi ne peut pas non plus viser l'espace d'Aïcha.
    response = await kofi.call("GET", f"/api/media/{media_id}", workspace=aicha.workspace)
    assert response.status_code == 403


async def test_lecteur_client_consulte_sans_importer(
    aicha: User, kofi: User, storage: FakeStorage, sessions: async_sessionmaker[AsyncSession]
) -> None:
    media_id = (await aicha.upload(storage, "image", "image/png", png())).json()["id"]
    me = (await kofi.client.get("/api/me", headers=kofi.headers)).json()
    async with sessions() as session, session.begin():
        session.add(
            Membership(
                workspace_id=uuid.UUID(aicha.workspace),
                user_id=uuid.UUID(me["id"]),
                role=MembershipRole.CLIENT_VIEWER,
            )
        )
    read = await kofi.call("GET", f"/api/media/{media_id}", workspace=aicha.workspace)
    assert read.status_code == 200
    write = await kofi.call(
        "POST",
        "/api/media/upload-url",
        {"kind": "image", "mime": "image/png", "size": 10},
        workspace=aicha.workspace,
    )
    assert write.status_code == 403


async def test_suppression_logique(aicha: User, storage: FakeStorage) -> None:
    media_id = (await aicha.upload(storage, "image", "image/png", png())).json()["id"]
    assert (await aicha.call("DELETE", f"/api/media/{media_id}")).status_code == 204
    assert (await aicha.call("GET", f"/api/media/{media_id}")).status_code == 404


# ── Médias générés ──────────────────────────────────────────────────────────


async def test_save_generated_media(
    aicha: User,
    storage: FakeStorage,
    sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_download(url: str) -> tuple[bytes, str | None]:
        assert url == "https://fournisseur.test/out.mp4"
        return mp4(2), "video/mp4"

    monkeypatch.setattr(service, "download_file", fake_download)
    async with sessions() as session, session.begin():
        image = await service.save_generated_media(
            session,
            storage,
            workspace_id=uuid.UUID(aicha.workspace),
            content=png(),
            kind=MediaKind.IMAGE,
            mime="image/png",
        )
        video = await service.save_generated_media(
            session,
            storage,
            workspace_id=uuid.UUID(aicha.workspace),
            content="https://fournisseur.test/out.mp4",
            kind=MediaKind.VIDEO,
        )
    assert (image.status, image.source, image.width) == (
        MediaStatus.READY,
        MediaSource.GENERATED,
        1200,
    )
    assert video.duration_ms and video.mime_type == "video/mp4"
    assert image.storage_key in storage.objects and video.storage_key in storage.objects
    listed = (await aicha.call("GET", f"/api/media?ids={image.id},{video.id}")).json()
    assert [item["source"] for item in listed] == ["generated", "generated"]


async def test_save_generated_media_refuse_un_mauvais_type(
    aicha: User, storage: FakeStorage, sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with sessions() as session:
        with pytest.raises(Exception, match="pas accepté"):
            await service.save_generated_media(
                session,
                storage,
                workspace_id=uuid.UUID(aicha.workspace),
                content=b"<html></html>",
                kind=MediaKind.IMAGE,
                mime="text/html",
            )


# ── Stockage S3 (Cloudflare R2…) : simulé par moto ──────────────────────────


@pytest.fixture(scope="module")
def s3() -> Iterator[S3Storage]:
    import boto3
    from botocore.config import Config
    from moto.server import ThreadedMotoServer

    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    client = boto3.client(
        "s3",
        endpoint_url=f"http://{host}:{port}",
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    client.create_bucket(Bucket="media")
    client.create_bucket(Bucket="catalog")
    yield S3Storage(client, "media", "catalog", "https://cdn.test")
    server.stop()


async def test_s3_envoi_direct_lecture_et_suppression(s3: S3Storage) -> None:
    data = png(100, 100)
    target = await s3.create_upload_url(
        "ws/a/image/x.png", content_type="image/png", size=len(data), expires_in=900
    )
    async with httpx.AsyncClient() as http:
        put = await http.put(target.url, content=data, headers=target.headers)
        assert put.status_code == 200
        info = await s3.stat("ws/a/image/x.png")
        assert info == ObjectInfo(size=len(data), content_type="image/png")
        urls = await s3.create_read_urls(["ws/a/image/x.png"], expires_in=3600)
        assert (await http.get(urls["ws/a/image/x.png"])).content == data
    await s3.delete(["ws/a/image/x.png"])
    assert await s3.stat("ws/a/image/x.png") is None
    assert s3.public_url("studios/ugc.jpg") == "https://cdn.test/studios/ugc.jpg"


async def test_s3_durees_de_validite_et_taille_signee(s3: S3Storage) -> None:
    """moto n'applique pas l'expiration : on vérifie ce qui est signé (testé en réel)."""
    from urllib.parse import parse_qs, urlsplit

    await s3.write("ws/a/image/y.png", b"abc", content_type="image/png")
    media = Media(storage_key="ws/a/image/y.png", status=MediaStatus.READY, thumbnail_key=None)
    [signed] = await service.sign(s3, [media])
    assert signed.url and parse_qs(urlsplit(signed.url).query)["X-Amz-Expires"] == ["3600"]

    target = await s3.create_upload_url(
        "ws/a/image/z.png", content_type="image/png", size=10, expires_in=service.UPLOAD_URL_TTL
    )
    query = parse_qs(urlsplit(target.url).query)
    assert query["X-Amz-Expires"] == ["900"]
    assert "content-length" in query["X-Amz-SignedHeaders"][0]
