"""Membres d'un espace et invitations."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.accounts.models import (
    Invitation,
    Membership,
    MembershipRole,
    User,
    Workspace,
    WorkspaceKind,
)
from app.modules.accounts.schemas import (
    InvitationCreate,
    InvitationOut,
    InvitationPreview,
    InvitationSent,
    MemberOut,
    WorkspaceSummary,
)
from app.modules.accounts.service import workspace_summary
from app.modules.notifications.email import invitation_email, send_email

INVITATION_DAYS = 7
# Le nom de l'espace et l'adresse sont libres : sans limite, l'invitation servirait à du spam.
MAX_INVITATIONS_PER_HOUR = 30

ROLE_LABELS = {
    MembershipRole.ADMIN: "Administrateur",
    MembershipRole.CREATIVE: "Créatif",
    MembershipRole.MEDIA_BUYER: "Media buyer",
    MembershipRole.CLIENT_VIEWER: "Client (lecture seule)",
}


# ── Membres ───────────────────────────────────────────────────────────────────


def _is_owner(workspace: Workspace, user_id: uuid.UUID) -> bool:
    """Le créateur d'un espace personnel en reste membre et administrateur."""
    return workspace.kind == WorkspaceKind.PERSONAL and workspace.created_by == user_id


def _member_out(user: User, membership: Membership, workspace: Workspace) -> MemberOut:
    return MemberOut(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        role=MembershipRole(membership.role),
        joined_at=membership.created_at,
        is_owner=_is_owner(workspace, user.id),
    )


async def list_members(db: AsyncSession, ctx: WorkspaceContext) -> list[MemberOut]:
    rows = await db.execute(
        scoped(
            select(User, Membership)
            .join(Membership, Membership.user_id == User.id)
            .order_by(Membership.created_at, User.id),
            ctx,
        )
    )
    return [_member_out(user, membership, ctx.workspace) for user, membership in rows]


async def _get_member(
    db: AsyncSession, ctx: WorkspaceContext, user_id: uuid.UUID
) -> tuple[User, Membership]:
    # Verrou sur l'espace : deux admins qui se retirent l'un l'autre au même moment
    # passent l'un après l'autre, et le second voit qu'il ne reste qu'un admin.
    await db.execute(select(Workspace.id).where(Workspace.id == ctx.workspace.id).with_for_update())
    row = (
        await db.execute(
            scoped(
                select(User, Membership)
                .join(Membership, Membership.user_id == User.id)
                .where(User.id == user_id),
                ctx,
            ).execution_options(populate_existing=True)
        )
    ).one_or_none()
    if row is None:
        raise AppError("member_not_found", "Ce membre ne fait pas partie de l'espace.", 404)
    return row[0], row[1]


async def _ensure_not_last_admin(
    db: AsyncSession, ctx: WorkspaceContext, membership: Membership
) -> None:
    if membership.role != MembershipRole.ADMIN:
        return
    admins = await db.scalar(
        scoped(
            select(func.count(Membership.user_id)).where(Membership.role == MembershipRole.ADMIN),
            ctx,
        )
    )
    if admins == 1:
        raise AppError("last_admin", "L'espace doit garder au moins un administrateur.", 409)


def _ensure_not_owner(ctx: WorkspaceContext, user_id: uuid.UUID) -> None:
    if _is_owner(ctx.workspace, user_id):
        raise AppError(
            "personal_owner",
            "Le créateur d'un espace personnel ne peut pas en être retiré ni changer de rôle.",
            409,
        )


async def change_role(
    db: AsyncSession, ctx: WorkspaceContext, user_id: uuid.UUID, role: MembershipRole
) -> MemberOut:
    user, membership = await _get_member(db, ctx, user_id)
    if role != membership.role:
        _ensure_not_owner(ctx, user_id)
    if role != MembershipRole.ADMIN:
        await _ensure_not_last_admin(db, ctx, membership)
    membership.role = role
    await db.flush()
    return _member_out(user, membership, ctx.workspace)


async def remove_member(db: AsyncSession, ctx: WorkspaceContext, user_id: uuid.UUID) -> None:
    _, membership = await _get_member(db, ctx, user_id)
    _ensure_not_owner(ctx, user_id)
    await _ensure_not_last_admin(db, ctx, membership)
    await db.delete(membership)
    await db.flush()


# ── Invitations ───────────────────────────────────────────────────────────────


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def list_invitations(db: AsyncSession, ctx: WorkspaceContext) -> list[InvitationOut]:
    """Invitations ni acceptées ni révoquées, y compris expirées (à renvoyer)."""
    rows = await db.scalars(
        scoped(
            select(Invitation)
            .where(Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None))
            .order_by(Invitation.created_at.desc()),
            ctx,
        )
    )
    return [InvitationOut.model_validate(invitation) for invitation in rows]


async def invite(
    db: AsyncSession, ctx: WorkspaceContext, payload: InvitationCreate
) -> InvitationSent:
    already_member = await db.scalar(
        scoped(
            select(Membership)
            .join(User, User.id == Membership.user_id)
            .where(User.email == payload.email),
            ctx,
        )
    )
    if already_member is not None:
        raise AppError("already_member", "Cette personne fait déjà partie de l'espace.", 409)

    pending = await db.scalar(
        scoped(
            select(Invitation)
            .where(
                Invitation.email == payload.email,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
            )
            .with_for_update(),
            ctx,
        )
    )
    if pending is not None:
        if pending.expires_at > datetime.now(UTC):
            raise _already_invited()
        await _revoke(db, pending)
    return await _create_and_send(db, ctx, payload.email, payload.role)


async def resend_invitation(
    db: AsyncSession, ctx: WorkspaceContext, invitation_id: uuid.UUID
) -> InvitationSent:
    """Révoque l'invitation et en envoie une nouvelle : le jeton d'origine n'est pas conservé."""
    invitation = await _get_pending(db, ctx, invitation_id)
    await _revoke(db, invitation)
    return await _create_and_send(db, ctx, invitation.email, MembershipRole(invitation.role))


async def revoke_invitation(
    db: AsyncSession, ctx: WorkspaceContext, invitation_id: uuid.UUID
) -> None:
    await _revoke(db, await _get_pending(db, ctx, invitation_id))


def _already_invited() -> AppError:
    return AppError(
        "already_invited", "Une invitation est déjà en attente pour cette adresse.", 409
    )


async def _get_pending(
    db: AsyncSession, ctx: WorkspaceContext, invitation_id: uuid.UUID
) -> Invitation:
    invitation = await db.scalar(
        scoped(
            select(Invitation)
            .where(
                Invitation.id == invitation_id,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
            )
            .with_for_update(),
            ctx,
        )
    )
    if invitation is None:
        raise AppError("invitation_not_found", "Cette invitation n'est plus en attente.", 404)
    return invitation


async def _revoke(db: AsyncSession, invitation: Invitation) -> None:
    invitation.revoked_at = datetime.now(UTC)
    await db.flush()


async def _create_and_send(
    db: AsyncSession, ctx: WorkspaceContext, email: str, role: MembershipRole
) -> InvitationSent:
    recent = await db.scalar(
        select(func.count(Invitation.id)).where(
            Invitation.invited_by == ctx.user.id,
            Invitation.created_at > datetime.now(UTC) - timedelta(hours=1),
        )
    )
    if (recent or 0) >= MAX_INVITATIONS_PER_HOUR:
        raise AppError("too_many_invitations", "Trop d'invitations. Réessayez plus tard.", 429)

    token = secrets.token_urlsafe(32)
    invitation = Invitation(
        workspace_id=ctx.workspace.id,
        email=email,
        role=role,
        token_hash=hash_token(token),
        invited_by=ctx.user.id,
        expires_at=datetime.now(UTC) + timedelta(days=INVITATION_DAYS),
    )
    try:
        async with db.begin_nested():
            db.add(invitation)
    except IntegrityError as exc:  # deux invitations simultanées pour la même adresse
        raise _already_invited() from exc

    # Envoi avant le commit : si l'e-mail échoue, l'invitation est annulée et l'admin le voit.
    sent = await send_email(
        invitation_email(
            to=email,
            workspace=ctx.workspace.name,
            inviter=ctx.user.display_name or ctx.user.email,
            role=ROLE_LABELS[role],
            url=f"{get_settings().APP_URL.rstrip('/')}/invitation/{token}",
            days=INVITATION_DAYS,
        )
    )
    return InvitationSent(**InvitationOut.model_validate(invitation).model_dump(), email_sent=sent)


async def _get_usable(db: AsyncSession, user: User, token: str) -> Invitation:
    """Invitation désignée par son jeton, si `user` peut encore l'accepter."""
    invitation = await db.scalar(
        select(Invitation).where(Invitation.token_hash == hash_token(token)).with_for_update()
    )
    if invitation is None:
        raise AppError("invitation_not_found", "Cette invitation n'existe pas.", 404)
    if invitation.email != user.email:
        raise AppError(
            "invitation_other_email",
            "Cette invitation a été envoyée à une autre adresse. "
            "Connectez-vous avec l'adresse qui l'a reçue.",
            403,
        )
    if invitation.accepted_at is not None:
        raise AppError("invitation_used", "Cette invitation a déjà été acceptée.", 410)
    if invitation.revoked_at is not None:
        raise AppError("invitation_revoked", "Cette invitation a été annulée ou remplacée.", 410)
    if invitation.expires_at <= datetime.now(UTC):
        raise AppError(
            "invitation_expired", "Cette invitation a expiré. Demandez-en une nouvelle.", 410
        )
    return invitation


async def preview_invitation(db: AsyncSession, user: User, token: str) -> InvitationPreview:
    invitation = await _get_usable(db, user, token)
    workspace = await db.get_one(Workspace, invitation.workspace_id)
    inviter = await db.get(User, invitation.invited_by) if invitation.invited_by else None
    return InvitationPreview(
        workspace_name=workspace.name,
        inviter_name=(inviter.display_name or inviter.email) if inviter else None,
        role=MembershipRole(invitation.role),
    )


async def accept_invitation(db: AsyncSession, user: User, token: str) -> WorkspaceSummary:
    invitation = await _get_usable(db, user, token)
    invitation.accepted_at = datetime.now(UTC)
    workspace = await db.get_one(Workspace, invitation.workspace_id)
    membership = await db.get(Membership, (workspace.id, user.id))
    if membership is None:
        membership = Membership(
            workspace_id=workspace.id, user_id=user.id, role=MembershipRole(invitation.role)
        )
        db.add(membership)
    await db.flush()
    return workspace_summary(workspace, membership.role)
