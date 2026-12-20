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
    "jobs",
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


def test_owner_migration_keeps_existing_data(migrated_db: str) -> None:
    """0006 : le créateur devient propriétaire, sinon l'administrateur le plus ancien."""
    config = alembic_config(migrated_db)
    dsn = make_url(migrated_db).set(drivername="postgresql").render_as_string(hide_password=False)

    def sql(query: str) -> list[tuple[Any, ...]]:
        async def run() -> list[tuple[Any, ...]]:
            conn = await asyncpg.connect(dsn)
            try:
                if not query.lstrip().startswith("SELECT"):
                    await conn.execute(query)
                    return []
                return [tuple(row) for row in await conn.fetch(query)]
            finally:
                await conn.close()

        return asyncio.run(run())

    roles = (
        "SELECT w.name, u.email, m.role FROM memberships m "
        "JOIN workspaces w ON w.id = m.workspace_id JOIN users u ON u.id = m.user_id ORDER BY 1, 2"
    )
    command.downgrade(config, "0005")
    try:
        sql("""
            INSERT INTO users (email) VALUES ('a'), ('b'), ('c');
            INSERT INTO workspaces (name, kind, created_by)
                SELECT 'createur', 'brand', id FROM users WHERE email = 'b';
            INSERT INTO workspaces (name, kind, created_by)
                SELECT 'parti', 'brand', id FROM users WHERE email = 'c';
            INSERT INTO workspaces (name, kind) VALUES ('sans-createur', 'brand');
            INSERT INTO memberships (workspace_id, user_id, role, created_at)
                SELECT w.id, u.id, 'admin', now() - CASE u.email WHEN 'a' THEN interval '1 day'
                                                                ELSE interval '0' END
                FROM workspaces w, users u WHERE u.email IN ('a', 'b');
            INSERT INTO invitations (workspace_id, email, role, token_hash, expires_at, invited_by)
                SELECT w.id, u.email, 'creative', u.email, now(), u.id
                FROM workspaces w, users u WHERE w.name = 'parti' AND u.email IN ('a', 'c');
        """)
        command.upgrade(config, "head")
        assert sql(roles) == [
            ("createur", "a", "admin"),
            ("createur", "b", "owner"),
            ("parti", "a", "owner"),
            ("parti", "b", "admin"),
            ("sans-createur", "a", "owner"),
            ("sans-createur", "b", "admin"),
        ]
        # L'invitation d'une personne partie reste, sans auteur.
        assert sql("SELECT email, invited_by IS NULL FROM invitations ORDER BY 1") == [
            ("a", False),
            ("c", True),
        ]
        command.downgrade(config, "0005")
        assert {role for _, _, role in sql(roles)} == {"admin"}
        assert sql(
            "SELECT u.email FROM workspaces w JOIN users u ON u.id = w.created_by ORDER BY w.name"
        ) == [("b",), ("a",), ("a",)]
    finally:
        sql("TRUNCATE users, workspaces, memberships, invitations CASCADE")
        command.upgrade(config, "head")
