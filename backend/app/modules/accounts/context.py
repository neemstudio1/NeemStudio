"""Espace actif : appartenance, droits et filtrage des requêtes."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, cast

from fastapi import Depends, Header
from sqlalchemy import Delete, Select, Update, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import DbSession
from app.core.errors import AppError
from app.modules.accounts.dependencies import Account
from app.modules.accounts.models import Membership, MembershipRole, User, Workspace
from app.modules.accounts.permissions import Permission, has_permission


@dataclass(frozen=True, slots=True)
class WorkspaceContext:
    user: User
    workspace: Workspace
    role: MembershipRole

    def require(self, permission: Permission) -> None:
        if not has_permission(self.role, permission):
            raise AppError("forbidden", "Votre rôle ne permet pas cette action.", 403)


async def load_context(db: AsyncSession, user: User, workspace_id: uuid.UUID) -> WorkspaceContext:
    row = (
        await db.execute(
            select(Workspace, Membership.role)
            .join(Membership, Membership.workspace_id == Workspace.id)
            .where(Workspace.id == workspace_id, Membership.user_id == user.id)
        )
    ).one_or_none()
    if row is None:
        # Même réponse si l'espace n'existe pas : on ne révèle pas son existence.
        raise AppError("workspace_forbidden", "Vous n'avez pas accès à cet espace.", 403)
    workspace, role = row
    return WorkspaceContext(user=user, workspace=workspace, role=MembershipRole(role))


async def get_workspace_context(
    user: Account,
    db: DbSession,
    x_workspace_id: Annotated[uuid.UUID | None, Header()] = None,
) -> WorkspaceContext:
    """Espace actif, désigné par l'en-tête X-Workspace-Id."""
    if x_workspace_id is None:
        raise AppError("workspace_required", "En-tête X-Workspace-Id manquant.", 400)
    return await load_context(db, user, x_workspace_id)


async def get_path_workspace_context(
    workspace_id: uuid.UUID, user: Account, db: DbSession
) -> WorkspaceContext:
    """Espace désigné par l'URL (/workspaces/{workspace_id}/…), pour gérer l'espace lui-même."""
    return await load_context(db, user, workspace_id)


ActiveWorkspace = Annotated[WorkspaceContext, Depends(get_workspace_context)]
PathWorkspace = Annotated[WorkspaceContext, Depends(get_path_workspace_context)]


def require_permission(
    permission: Permission,
) -> Callable[[WorkspaceContext], Awaitable[WorkspaceContext]]:
    """Dépendance : espace actif, si le rôle de l'utilisateur y autorise `permission`."""

    async def check(ctx: ActiveWorkspace) -> WorkspaceContext:
        ctx.require(permission)
        return ctx

    return check


def scoped[Q: Select[*tuple[Any, ...]] | Update | Delete](query: Q, ctx: WorkspaceContext) -> Q:
    """Limite une requête à l'espace actif (WHERE workspace_id = …) sur chaque modèle visé.

    Lève TypeError si aucun modèle de la requête n'a de workspace_id : mieux vaut une erreur
    au développement qu'une requête non filtrée en production.
    """
    if isinstance(query, Select):
        entities = {d["entity"] for d in query.column_descriptions if d.get("entity") is not None}
    else:
        entities = {query.entity_description["entity"]}
    targets = [entity for entity in entities if hasattr(entity, "workspace_id")]
    if not targets:
        raise TypeError("scoped() : aucun modèle de cette requête n'a de colonne workspace_id")
    filters = [entity.workspace_id == ctx.workspace.id for entity in targets]
    return cast(Q, query.where(*filters))
