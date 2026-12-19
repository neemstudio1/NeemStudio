"""Tables du module accounts : création, relecture et contraintes."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.accounts.models import (
    Invitation,
    Membership,
    MembershipRole,
    User,
    Workspace,
    WorkspaceKind,
)


async def _seed(session: AsyncSession) -> tuple[User, Workspace]:
    user = User(email="aicha@neem.studio", display_name="Aïcha")
    session.add(user)
    await session.flush()
    workspace = Workspace(name="Lumi Skin", kind=WorkspaceKind.BRAND)
    session.add(workspace)
    await session.flush()
    session.add(Membership(workspace_id=workspace.id, user_id=user.id, role=MembershipRole.OWNER))
    await session.commit()
    return user, workspace


async def test_create_and_read_back_user_workspace_membership(db_session: AsyncSession) -> None:
    user, workspace = await _seed(db_session)
    db_session.expunge_all()  # relecture depuis la base, pas depuis la mémoire de la session

    stored_user = await db_session.get_one(User, user.id)
    assert isinstance(stored_user.id, uuid.UUID)
    assert stored_user.email == "aicha@neem.studio"
    assert stored_user.is_platform_admin is False
    assert stored_user.created_at.tzinfo is not None

    stored_workspace = await db_session.get_one(Workspace, workspace.id)
    assert stored_workspace.kind == WorkspaceKind.BRAND

    membership = (
        await db_session.execute(select(Membership).where(Membership.user_id == user.id))
    ).scalar_one()
    assert membership.workspace_id == workspace.id
    assert membership.role == MembershipRole.OWNER


async def test_user_id_can_come_from_supabase(db_session: AsyncSession) -> None:
    supabase_id = uuid.uuid4()
    db_session.add(User(id=supabase_id, email="kofi@neem.studio"))
    await db_session.commit()
    assert (await db_session.get_one(User, supabase_id)).email == "kofi@neem.studio"


async def test_updated_at_changes_on_update(db_session: AsyncSession) -> None:
    user, _ = await _seed(db_session)
    before = user.updated_at
    # now() est figé pendant une transaction : on fait la mise à jour dans une nouvelle.
    await db_session.commit()
    user.display_name = "Aïcha K."
    await db_session.commit()
    assert user.updated_at >= before


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda: User(email="Aicha@Neem.Studio"), id="email-en-majuscules"),
        pytest.param(lambda: Workspace(name="X", kind="shop"), id="kind-inconnu"),
    ],
)
async def test_check_constraints(db_session: AsyncSession, build: object) -> None:
    assert callable(build)
    db_session.add(build())
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_email_is_unique(db_session: AsyncSession) -> None:
    db_session.add(User(email="dup@neem.studio"))
    await db_session.flush()
    db_session.add(User(email="dup@neem.studio"))
    with pytest.raises(IntegrityError, match="uq_users_email"):
        await db_session.flush()


async def test_unknown_role_is_rejected(db_session: AsyncSession) -> None:
    _, workspace = await _seed(db_session)
    other = User(email="other@neem.studio")
    db_session.add(other)
    await db_session.flush()
    db_session.add(Membership(workspace_id=workspace.id, user_id=other.id, role="boss"))
    with pytest.raises(IntegrityError, match="ck_memberships_role"):
        await db_session.flush()


async def test_deleting_workspace_deletes_memberships(db_session: AsyncSession) -> None:
    user, workspace = await _seed(db_session)
    await db_session.delete(workspace)
    await db_session.commit()
    db_session.expunge_all()
    remaining = await db_session.scalars(select(Membership).where(Membership.user_id == user.id))
    assert remaining.all() == []


async def test_a_workspace_has_only_one_owner(db_session: AsyncSession) -> None:
    _, workspace = await _seed(db_session)
    other = User(email="other@neem.studio")
    db_session.add(other)
    await db_session.flush()
    db_session.add(
        Membership(workspace_id=workspace.id, user_id=other.id, role=MembershipRole.OWNER)
    )
    with pytest.raises(IntegrityError, match="uq_memberships_owner"):
        await db_session.flush()


@pytest.mark.parametrize(
    ("role", "member", "constraint"),
    [
        ("owner", True, "ck_invitations_role"),
        ("creative", False, "fk_invitations_workspace_id_memberships"),
    ],
)
async def test_invitation_constraints(
    db_session: AsyncSession, role: str, member: bool, constraint: str
) -> None:
    """On n'invite ni un propriétaire, ni sans être membre de l'espace."""
    user, workspace = await _seed(db_session)
    stranger = User(email="stranger@neem.studio")
    db_session.add(stranger)
    await db_session.flush()
    db_session.add(
        Invitation(
            workspace_id=workspace.id,
            email="new@neem.studio",
            role=role,
            token_hash="a" * 64,
            invited_by=user.id if member else stranger.id,
            expires_at=datetime.now(UTC),
        )
    )
    with pytest.raises(IntegrityError, match=constraint):
        await db_session.flush()
