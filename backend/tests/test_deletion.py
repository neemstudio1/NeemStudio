"""Suppression d'un espace ou d'un compte, réservée au propriétaire."""

import uuid
from collections.abc import AsyncIterator

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import supabase_auth
from app.core.config import get_settings
from app.core.errors import AppError
from app.main import create_app
from app.modules.accounts import deletion
from app.modules.accounts import service as accounts_service
from app.modules.accounts.models import Membership, User, Workspace
from app.modules.media.models import Media
from app.modules.media.storage import get_storage
from tests.conftest import TokenFactory

OWNER = "owner@neem.studio"
ADMIN = "admin@neem.studio"
Sessions = async_sessionmaker[AsyncSession]


class FakeStorage:
    def __init__(self) -> None:
        self.deleted: list[str] = []
        self.fails = False

    async def delete(self, keys: list[str]) -> None:
        if self.fails:
            raise RuntimeError("stockage en panne")
        self.deleted += keys


@pytest.fixture
def storage() -> FakeStorage:
    return FakeStorage()


@pytest.fixture
def auth_deleted(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    """Comptes supprimés côté Supabase."""
    deleted: list[uuid.UUID] = []

    async def fake_delete(user_id: uuid.UUID) -> None:
        deleted.append(user_id)

    async def fake_exists(user_id: uuid.UUID) -> bool:
        return user_id not in deleted

    monkeypatch.setattr(deletion, "delete_auth_user", fake_delete)
    monkeypatch.setattr(accounts_service, "auth_user_exists", fake_exists)
    return deleted


@pytest.fixture
async def client(
    sessions: Sessions, tokens: TokenFactory, storage: FakeStorage
) -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.dependency_overrides[get_storage] = lambda: storage
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


async def _me(client: AsyncClient, tokens: TokenFactory, who: str) -> uuid.UUID:
    response = await client.get("/api/me", headers=tokens.headers(who))
    return uuid.UUID(response.json()["id"])


async def _brand(
    client: AsyncClient, tokens: TokenFactory, sessions: Sessions, owner: str, admin: str
) -> uuid.UUID:
    """Espace de marque avec un propriétaire, un administrateur et un média."""
    response = await client.post(
        "/api/workspaces", headers=tokens.headers(owner), json={"name": "Lumi Skin"}
    )
    workspace = uuid.UUID(response.json()["id"])
    admin_id = await _me(client, tokens, admin)
    async with sessions() as db, db.begin():
        db.add(Membership(workspace_id=workspace, user_id=admin_id, role="admin"))
        db.add(
            Media(
                workspace_id=workspace,
                kind="image",
                status="ready",
                source="upload",
                storage_key=f"ws/{workspace}/a.png",
                thumbnail_key=f"ws/{workspace}/a_thumb.webp",
                mime_type="image/png",
                size_bytes=10,
                created_by=admin_id,
            )
        )
    return workspace


async def _names(sessions: Sessions) -> list[str]:
    async with sessions() as db:
        return sorted(await db.scalars(select(Workspace.name)))


async def test_only_the_owner_deletes_the_workspace(
    client: AsyncClient, tokens: TokenFactory, sessions: Sessions, storage: FakeStorage
) -> None:
    workspace = await _brand(client, tokens, sessions, OWNER, ADMIN)
    path = f"/api/workspaces/{workspace}"
    assert (await client.delete(path, headers=tokens.headers(ADMIN))).status_code == 403
    assert storage.deleted == []

    assert (await client.delete(path, headers=tokens.headers(OWNER))).status_code == 204
    assert storage.deleted == [f"ws/{workspace}/a.png", f"ws/{workspace}/a_thumb.webp"]
    assert await _names(sessions) == ["Mon espace", "Mon espace"]
    async with sessions() as db:
        assert await db.scalar(select(func.count(Media.id))) == 0


async def test_personal_workspace_is_only_deleted_with_the_account(
    client: AsyncClient, tokens: TokenFactory
) -> None:
    me = (await client.get("/api/me", headers=tokens.headers(OWNER))).json()
    response = await client.delete(
        f"/api/workspaces/{me['workspaces'][0]['id']}", headers=tokens.headers(OWNER)
    )
    assert (response.status_code, response.json()["error"]["code"]) == (409, "personal_workspace")


async def test_deleting_the_account_deletes_owned_workspaces_only(
    client: AsyncClient,
    tokens: TokenFactory,
    sessions: Sessions,
    storage: FakeStorage,
    auth_deleted: list[uuid.UUID],
) -> None:
    owned = await _brand(client, tokens, sessions, OWNER, ADMIN)
    joined = await _brand(client, tokens, sessions, ADMIN, OWNER)  # le média y est de OWNER
    owner_id = await _me(client, tokens, OWNER)

    response = await client.delete("/api/me", headers=tokens.headers(OWNER))
    assert response.status_code == 204
    assert auth_deleted == [owner_id]
    assert all(key.startswith(f"ws/{owned}/") for key in storage.deleted)
    assert len(storage.deleted) == 2
    async with sessions() as db:
        assert await db.get(User, owner_id) is None
        assert set(await db.scalars(select(Workspace.id))) >= {joined}
        assert await db.get(Workspace, owned) is None
        media = (await db.scalars(select(Media))).one()
        assert (media.workspace_id, media.created_by) == (joined, None)

    # Le jeton encore valide d'un autre onglet ne recrée pas le compte.
    again = await client.get("/api/me", headers=tokens.headers(OWNER))
    assert again.status_code == 401


async def test_nothing_is_deleted_if_supabase_refuses(
    client: AsyncClient,
    tokens: TokenFactory,
    sessions: Sessions,
    storage: FakeStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _brand(client, tokens, sessions, OWNER, ADMIN)

    async def refuse(_: uuid.UUID) -> None:
        raise AppError("account_not_deleted", "Réessayez.", 502)

    monkeypatch.setattr(deletion, "delete_auth_user", refuse)
    response = await client.delete("/api/me", headers=tokens.headers(OWNER))
    assert response.status_code == 502
    assert "Lumi Skin" in await _names(sessions)
    assert storage.deleted == []


async def test_storage_failure_does_not_block_the_deletion(
    client: AsyncClient, tokens: TokenFactory, sessions: Sessions, storage: FakeStorage
) -> None:
    workspace = await _brand(client, tokens, sessions, OWNER, ADMIN)
    storage.fails = True
    response = await client.delete(f"/api/workspaces/{workspace}", headers=tokens.headers(OWNER))
    assert response.status_code == 204
    assert "Lumi Skin" not in await _names(sessions)


@pytest.mark.parametrize(
    ("status", "exists", "deleted"), [(200, True, True), (404, False, True), (500, True, False)]
)
async def test_supabase_auth_calls(
    monkeypatch: pytest.MonkeyPatch, status: int, exists: bool, deleted: bool
) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status, json={})

    settings = get_settings().model_copy(update={"SUPABASE_SECRET_KEY": SecretStr("cle")})
    real_client = httpx.AsyncClient
    monkeypatch.setattr(supabase_auth, "get_settings", lambda: settings)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **_: real_client(transport=httpx.MockTransport(handler))
    )
    user_id = uuid.uuid4()
    assert await supabase_auth.auth_user_exists(user_id) is exists
    if deleted:
        await supabase_auth.delete_auth_user(user_id)
    else:
        with pytest.raises(AppError):
            await supabase_auth.delete_auth_user(user_id)
    assert [request.method for request in requests] == ["GET", "DELETE"]
    assert str(requests[1].url) == f"https://test.supabase.co/auth/v1/admin/users/{user_id}"
    assert requests[1].headers["apikey"] == "cle"
