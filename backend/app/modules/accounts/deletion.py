"""Suppression définitive d'un espace ou d'un compte, fichiers compris."""

import uuid
from collections.abc import Sequence

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.supabase_auth import delete_auth_user
from app.modules.accounts.context import WorkspaceContext
from app.modules.accounts.models import Membership, MembershipRole, User, Workspace, WorkspaceKind
from app.modules.media.models import Media
from app.modules.media.storage import StorageBackend

logger = structlog.get_logger("app.accounts")

# Supabase et S3 limitent une suppression groupée à 1000 fichiers.
FILES_PER_CALL = 500


async def delete_workspace(db: AsyncSession, ctx: WorkspaceContext) -> list[str]:
    """Supprime l'espace actif ; renvoie les fichiers à effacer du stockage."""
    if ctx.workspace.kind == WorkspaceKind.PERSONAL:
        raise AppError(
            "personal_workspace",
            "L'espace personnel ne se supprime qu'avec votre compte.",
            409,
        )
    return await _delete_workspaces(db, [ctx.workspace.id])


async def delete_account(db: AsyncSession, user: User) -> list[str]:
    """Supprime le compte et ses espaces ; renvoie les fichiers à effacer du stockage.

    Dans les espaces des autres, ce que le compte a créé reste, sans auteur.
    """
    # Verrou : un espace créé au même moment ne doit pas se retrouver sans propriétaire.
    await db.execute(select(User.id).where(User.id == user.id).with_for_update())
    owned = await db.scalars(
        select(Membership.workspace_id).where(
            Membership.user_id == user.id, Membership.role == MembershipRole.OWNER
        )
    )
    keys = await _delete_workspaces(db, owned.all())
    await db.execute(delete(User).where(User.id == user.id))
    # En dernier, avant le commit : si Supabase refuse, rien n'est supprimé.
    await delete_auth_user(user.id)
    return keys


async def _delete_workspaces(db: AsyncSession, ids: Sequence[uuid.UUID]) -> list[str]:
    files = await db.execute(
        select(Media.storage_key, Media.thumbnail_key).where(Media.workspace_id.in_(ids))
    )
    keys = [key for row in files for key in row if key is not None]
    # Membres, invitations, médias et projets suivent (ON DELETE CASCADE).
    await db.execute(delete(Workspace).where(Workspace.id.in_(ids)))
    return keys


async def delete_files(storage: StorageBackend, keys: list[str]) -> None:
    for start in range(0, len(keys), FILES_PER_CALL):
        batch = keys[start : start + FILES_PER_CALL]
        try:
            await storage.delete(batch)
        except Exception as exc:  # l'espace n'existe plus : on garde la trace des fichiers restants
            logger.error("files_not_deleted", keys=batch, error=repr(exc))
