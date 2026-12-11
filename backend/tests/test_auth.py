"""Authentification par jeton Supabase et endpoints /api/me."""

import asyncio
import time
import uuid

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import security
from app.core.errors import AppError
from app.modules.accounts.models import User, Workspace
from tests.conftest import TokenFactory


async def test_valid_token_returns_user(tokens: TokenFactory) -> None:
    user_id = uuid.uuid4()
    user = await security.verify_token(tokens("Aicha@Neem.Studio", user_id=user_id))
    assert user == security.CurrentUser(id=user_id, email="aicha@neem.studio")


OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"exp": int(time.time()) - 60}, id="expiré"),
        pytest.param({"key": OTHER_KEY}, id="signé-par-une-autre-clé"),
        pytest.param({"key": OTHER_KEY, "kid": "inconnu"}, id="clé-inconnue"),
        pytest.param({"key": "x" * 32, "algorithm": "HS256"}, id="algorithme-symétrique"),
        pytest.param({"aud": "anon"}, id="mauvaise-audience"),
        pytest.param({"iss": "https://evil.example/auth/v1"}, id="mauvais-émetteur"),
        pytest.param({"exp": None}, id="sans-expiration"),
        pytest.param({"email": ""}, id="sans-email"),
        pytest.param({"sub": "pas-un-uuid"}, id="sub-invalide"),
    ],
)
async def test_bad_tokens_are_rejected(tokens: TokenFactory, overrides: dict[str, object]) -> None:
    email = str(overrides.pop("email", "aicha@neem.studio"))
    with pytest.raises(AppError) as error:
        await security.verify_token(tokens(email, **overrides))  # type: ignore[arg-type]
    assert error.value.status_code == 401


async def test_jwks_is_cached_and_not_hammered(
    tokens: TokenFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0

    async def counting_fetch(_: str) -> dict[str, object]:
        nonlocal calls
        calls += 1
        return tokens.jwks()

    monkeypatch.setattr(security, "fetch_jwks", counting_fetch)
    for _ in range(3):
        await security.verify_token(tokens())
    for _ in range(3):
        with pytest.raises(AppError):
            await security.verify_token(tokens(kid="inconnu"))
    assert calls == 1


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nimporte.quoi.ici"}])
async def test_me_requires_a_valid_token(
    tokens: TokenFactory, api: AsyncClient, headers: dict[str, str]
) -> None:
    response = await api.get("/api/me", headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_first_call_creates_user_and_personal_workspace(
    tokens: TokenFactory, api: AsyncClient
) -> None:
    metadata = {"full_name": "Aïcha K.", "avatar_url": "https://lh3.googleusercontent.com/a"}
    headers = tokens.headers(user_metadata=metadata)
    first = (await api.get("/api/me", headers=headers)).json()
    assert first["email"] == "aicha@neem.studio"
    assert first["display_name"] == "Aïcha K."
    assert first["avatar_url"] == metadata["avatar_url"]
    assert first["is_platform_admin"] is False
    [workspace] = first["workspaces"]
    assert (workspace["name"], workspace["kind"], workspace["role"]) == (
        "Mon espace",
        "personal",
        "admin",
    )
    assert (await api.get("/api/me", headers=headers)).json() == first


async def test_simultaneous_first_calls_create_one_workspace(
    tokens: TokenFactory, api: AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    responses = await asyncio.gather(
        *(api.get("/api/me", headers=tokens.headers()) for _ in range(5))
    )
    assert [r.status_code for r in responses] == [200] * 5
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(User)) == 1
        assert await session.scalar(select(func.count()).select_from(Workspace)) == 1


async def test_email_change_is_synced(tokens: TokenFactory, api: AsyncClient) -> None:
    user_id = uuid.uuid4()
    await api.get("/api/me", headers=tokens.headers("old@neem.studio", user_id=user_id))
    me = await api.get("/api/me", headers=tokens.headers("new@neem.studio", user_id=user_id))
    assert me.json()["email"] == "new@neem.studio"


async def test_email_already_used_by_another_account(
    tokens: TokenFactory, api: AsyncClient
) -> None:
    await api.get("/api/me", headers=tokens.headers(user_id=uuid.uuid4()))
    response = await api.get("/api/me", headers=tokens.headers(user_id=uuid.uuid4()))
    assert response.status_code == 409


async def test_update_profile(tokens: TokenFactory, api: AsyncClient) -> None:
    headers = tokens.headers()
    updated = await api.patch("/api/me", headers=headers, json={"display_name": "  Aïcha  "})
    assert updated.json()["display_name"] == "Aïcha"
    assert updated.json()["avatar_url"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"display_name": "  "},
        {"avatar_url": "javascript:alert(1)"},
        {"avatar_url": "http://example.com/a.png"},
        {"is_platform_admin": True},
    ],
)
async def test_invalid_profile_updates_are_rejected(
    tokens: TokenFactory, api: AsyncClient, payload: dict[str, object]
) -> None:
    response = await api.patch("/api/me", headers=tokens.headers(), json=payload)
    assert response.status_code == 422
