"""Comptes : provisionnement « juste à temps » et profil."""

import uuid
from typing import Any

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import CurrentUser, unauthorized
from app.core.supabase_auth import auth_user_exists
from app.modules.accounts.models import Membership, MembershipRole, User, Workspace, WorkspaceKind
from app.modules.accounts.schemas import HttpsUrl, MeResponse, MeUpdate, WorkspaceSummary
from app.modules.credits import service as credits

DEFAULT_WORKSPACE_NAME = "Mon espace"
_https_url: TypeAdapter[Any] = TypeAdapter(HttpsUrl)


def _email_conflict() -> AppError:
    return AppError("email_already_used", "Cette adresse e-mail est déjà liée à un compte.", 409)


def _profile_from_metadata(metadata: dict[str, Any]) -> dict[str, str | None]:
    """Nom et avatar fournis par Google ou le formulaire d'inscription, s'ils sont exploitables."""
    name = next(
        (v.strip() for k in ("full_name", "name") if isinstance(v := metadata.get(k), str)), ""
    )
    avatar = metadata.get("avatar_url") or metadata.get("picture")
    try:
        avatar = str(_https_url.validate_python(avatar))
    except ValidationError:
        avatar = None
    return {"display_name": name[:120] or None, "avatar_url": avatar}


async def get_or_create_user(db: AsyncSession, current: CurrentUser) -> User:
    """Renvoie la ligne users ; au premier appel, la crée avec un espace personnel."""
    user = await db.get(User, current.id)
    if user is None:
        # Le jeton d'un compte supprimé reste valide jusqu'à une heure : sans cette vérification,
        # un onglet resté ouvert recréerait le compte.
        if not await auth_user_exists(current.id):
            raise unauthorized("Ce compte n'existe plus.")
        # ON CONFLICT : deux premiers appels simultanés ne créent qu'un compte et qu'un espace.
        created = await db.scalar(
            insert(User)
            .values(id=current.id, email=current.email, **_profile_from_metadata(current.metadata))
            .on_conflict_do_nothing()
            .returning(User.id)
        )
        user = await db.get(User, current.id)
        if user is None:
            raise _email_conflict()
        if created is not None:
            personal = await create_workspace(
                db, owner=user, name=DEFAULT_WORKSPACE_NAME, kind=WorkspaceKind.PERSONAL
            )
            # Une fois par compte : les autres espaces partent de 0.
            await credits.give_welcome(db, personal.id, get_settings().WELCOME_CREDITS)
    elif user.email != current.email:
        # Adresse changée dans Supabase.
        try:
            async with db.begin_nested():
                user.email = current.email
        except IntegrityError as exc:
            raise _email_conflict() from exc
    return user


async def create_workspace(
    db: AsyncSession, *, owner: User, name: str, kind: WorkspaceKind
) -> Workspace:
    """Crée un espace dont `owner` est propriétaire, avec un compte de crédits à 0."""
    workspace = Workspace(name=name, kind=kind)
    db.add(workspace)
    await db.flush()
    db.add(Membership(workspace_id=workspace.id, user_id=owner.id, role=MembershipRole.OWNER))
    await credits.open_account(db, workspace.id)
    await db.flush()
    return workspace


async def list_workspaces(db: AsyncSession, user_id: uuid.UUID) -> list[WorkspaceSummary]:
    rows = await db.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user_id)
        .order_by(Workspace.created_at, Workspace.id)
    )
    return [workspace_summary(workspace, role) for workspace, role in rows]


def workspace_summary(workspace: Workspace, role: str) -> WorkspaceSummary:
    return WorkspaceSummary(
        id=workspace.id, name=workspace.name, kind=workspace.kind, role=MembershipRole(role)
    )


async def read_me(db: AsyncSession, user: User) -> MeResponse:
    return MeResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        is_platform_admin=user.is_platform_admin,
        workspaces=await list_workspaces(db, user.id),
    )


async def update_me(db: AsyncSession, user: User, payload: MeUpdate) -> None:
    for name, value in payload.model_dump(exclude_unset=True, mode="json").items():
        setattr(user, name, value)
    await db.flush()
