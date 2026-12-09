"""get_db() : une transaction par requête, validée avant l'envoi de la réponse."""

import uuid
from collections.abc import AsyncIterator

import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import db
from app.core.db import DbSession
from app.core.errors import AppError
from app.main import create_app
from app.modules.accounts.models import User

PREFIX = f"test-{uuid.uuid4().hex[:8]}"


@pytest.fixture
async def sessions(
    migrated_db: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(migrated_db, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db, "SessionLocal", factory)
    yield factory
    # Ces tests valident pour de vrai : on nettoie derrière eux.
    async with factory() as session, session.begin():
        await session.execute(delete(User).where(User.email.startswith(PREFIX)))
    await engine.dispose()


@pytest.fixture
async def client(sessions: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncClient]:
    app = create_app()
    router = APIRouter(prefix="/api/_test")

    @router.post("/users/{email}")
    async def create_user(email: str, session: DbSession) -> dict[str, str]:
        user = User(email=email)
        session.add(user)
        await session.flush()
        return {"id": str(user.id)}

    @router.post("/duplicate/{email}")
    async def duplicate(email: str, session: DbSession) -> dict[str, str]:
        # Pas de flush : la violation d'unicité n'apparaît qu'au commit, après l'endpoint.
        session.add_all([User(email=email), User(email=email)])
        return {"status": "ok"}

    @router.post("/fails-after-write/{email}")
    async def fails_after_write(email: str, session: DbSession) -> None:
        session.add(User(email=email))
        await session.flush()
        raise AppError("boom", "Échec après écriture.", status_code=409)

    app.include_router(router)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _exists(sessions: async_sessionmaker[AsyncSession], email: str) -> bool:
    async with sessions() as session:
        return (await session.scalar(select(User.id).where(User.email == email))) is not None


async def test_success_is_committed(
    client: AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    email = f"{PREFIX}-ok@neem.studio"
    response = await client.post(f"/api/_test/users/{email}")
    assert response.status_code == 200
    assert await _exists(sessions, email)


async def test_failed_commit_is_reported_to_client(
    client: AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    email = f"{PREFIX}-dup@neem.studio"
    response = await client.post(f"/api/_test/duplicate/{email}")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert not await _exists(sessions, email)


async def test_error_rolls_back(
    client: AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    email = f"{PREFIX}-rollback@neem.studio"
    response = await client.post(f"/api/_test/fails-after-write/{email}")
    assert response.status_code == 409
    assert not await _exists(sessions, email)
