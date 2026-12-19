"""La migration est réversible : upgrade head crée les tables, downgrade base les supprime."""

import asyncio
from typing import Any

import asyncpg
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.db import Base, import_all_models
from tests.conftest import alembic_config

EXPECTED_TABLES = {
    "users",
    "workspaces",
    "memberships",
    "invitations",
    "media",
    "studios",
    "ai_models",
    "ad_formats",
    "projects",
    "project_steps",
    "project_versions",
}


async def _public_tables(url: str) -> dict[str, bool]:
    """Tables du schéma public → RLS activée ou non."""
    dsn = make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            "SELECT relname, relrowsecurity FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relkind = 'r' AND relname <> 'alembic_version'"
        )
    finally:
        await conn.close()
    return {row["relname"]: row["relrowsecurity"] for row in rows}


def test_upgrade_then_downgrade_then_upgrade(migrated_db: str) -> None:
    config = alembic_config(migrated_db)

    tables = asyncio.run(_public_tables(migrated_db))
    assert set(tables) >= EXPECTED_TABLES
    assert all(tables.values()), "RLS doit être activée sur chaque table"

    command.downgrade(config, "base")
    assert asyncio.run(_public_tables(migrated_db)) == {}

    # On laisse la base migrée pour les autres tests.
    command.upgrade(config, "head")
    assert set(asyncio.run(_public_tables(migrated_db))) >= EXPECTED_TABLES


def test_models_match_migrations(migrated_db: str) -> None:
    """Aucune différence entre les modèles et la base migrée (sinon : migration oubliée)."""
    import_all_models()

    async def _diff() -> list[Any]:
        engine = create_async_engine(migrated_db)
        async with engine.connect() as conn:
            diff = await conn.run_sync(
                lambda sync_conn: compare_metadata(
                    MigrationContext.configure(sync_conn, opts={"compare_type": True}),
                    Base.metadata,
                )
            )
        await engine.dispose()
        return list(diff)

    assert asyncio.run(_diff()) == []
