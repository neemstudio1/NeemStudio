"""Fixtures de base de données.

Les tests qui utilisent `db_session` ou `migrated_db` tournent sur une base dédiée
(TEST_DATABASE_URL, par défaut neem_test, créée si besoin) : jamais sur la base de développement.
Sans PostgreSQL, ces tests sont ignorés — sauf si REQUIRE_DB=1 (CI), où ils échouent.
"""

import asyncio
import os
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import asyncpg
import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import ec
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import db, security
from app.core.config import get_settings
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parent.parent


async def _ensure_database(url: str) -> None:
    """Crée la base de test si elle n'existe pas (connexion à la base « postgres » du serveur)."""
    target = make_url(url)
    admin_dsn = target.set(drivername="postgresql", database="postgres").render_as_string(
        hide_password=False
    )
    conn = await asyncpg.connect(admin_dsn, timeout=5)
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", target.database
        )
        if not exists:
            await conn.execute(f'CREATE DATABASE "{target.database}"')
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ["TEST_DATABASE_URL"]
    try:
        asyncio.run(_ensure_database(url))
    except (OSError, asyncpg.PostgresError, TimeoutError) as exc:
        message = f"PostgreSQL de test injoignable ({make_url(url).render_as_string()}) : {exc}"
        if os.environ.get("REQUIRE_DB") == "1":
            pytest.fail(message)
        pytest.skip(message)
    return url


def alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = database_url
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="session")
def migrated_db(database_url: str) -> Iterator[str]:
    """Base de test remise à zéro puis migrée jusqu'à la dernière révision."""
    config = alembic_config(database_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield database_url


@pytest.fixture
async def db_session(migrated_db: str) -> AsyncIterator[AsyncSession]:
    """Session dont tout le travail est annulé à la fin du test (même après un commit)."""
    engine = create_async_engine(migrated_db, poolclass=NullPool)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )
        try:
            yield session
        finally:
            await session.close()
            await transaction.rollback()
    await engine.dispose()


# ── Authentification ──────────────────────────────────────────────────────────

TEST_KID = "test-key"


class TokenFactory:
    """Signe des jetons comme Supabase (ES256) avec une clé propre aux tests."""

    def __init__(self) -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())

    def jwks(self) -> dict[str, Any]:
        jwk = jwt.algorithms.ECAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        return {"keys": [{**jwk, "kid": TEST_KID, "alg": "ES256", "use": "sig"}]}

    def __call__(
        self,
        email: str = "aicha@neem.studio",
        *,
        user_id: uuid.UUID | None = None,
        key: Any = None,
        kid: str = TEST_KID,
        algorithm: str = "ES256",
        **claims: Any,
    ) -> str:
        payload = {
            "sub": str(user_id or uuid.uuid5(uuid.NAMESPACE_DNS, email.lower())),
            "email": email,
            "aud": "authenticated",
            "iss": get_settings().jwt_issuer,
            "exp": int(time.time()) + 3600,
            **claims,
        }
        payload = {k: v for k, v in payload.items() if v is not None}
        return jwt.encode(payload, key or self.key, algorithm=algorithm, headers={"kid": kid})

    def headers(self, email: str = "aicha@neem.studio", **claims: Any) -> dict[str, str]:
        return {"Authorization": f"Bearer {self(email, **claims)}"}


@pytest.fixture
def tokens(monkeypatch: pytest.MonkeyPatch) -> TokenFactory:
    factory = TokenFactory()

    async def fake_fetch(_: str) -> dict[str, Any]:
        return factory.jwks()

    monkeypatch.setattr(security, "fetch_jwks", fake_fetch)
    monkeypatch.setattr(security, "jwks_cache", security.JwksCache())
    return factory


@pytest.fixture
async def sessions(
    migrated_db: str, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Branche l'API sur la base de test ; les écritures sont réelles, puis effacées."""
    engine = create_async_engine(migrated_db, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db, "SessionLocal", factory)
    yield factory
    tables = ", ".join(table.name for table in db.Base.metadata.sorted_tables)
    async with engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    await engine.dispose()


@pytest.fixture
async def api(
    sessions: async_sessionmaker[AsyncSession], tokens: TokenFactory
) -> AsyncIterator[AsyncClient]:
    """Client HTTP de l'API, base et authentification de test comprises."""
    transport = ASGITransport(app=create_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
