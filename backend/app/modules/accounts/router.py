import uuid

from fastapi import APIRouter

from app.core.db import DbSession
from app.modules.accounts import service, team
from app.modules.accounts.context import PathWorkspace
from app.modules.accounts.dependencies import Account
from app.modules.accounts.models import MembershipRole
from app.modules.accounts.schemas import (
    InvitationCreate,
    InvitationOut,
    InvitationPreview,
    InvitationSent,
    MemberOut,
    MemberUpdate,
    MeResponse,
    MeUpdate,
    WorkspaceCreate,
    WorkspaceSummary,
    WorkspaceUpdate,
)

router = APIRouter(tags=["accounts"])


# ── Profil ────────────────────────────────────────────────────────────────────


@router.get("/me")
async def read_me(user: Account, db: DbSession) -> MeResponse:
    return await service.read_me(db, user)


@router.patch("/me")
async def update_me(payload: MeUpdate, user: Account, db: DbSession) -> MeResponse:
    await service.update_me(db, user, payload)
    return await service.read_me(db, user)


# ── Espaces ───────────────────────────────────────────────────────────────────


@router.get("/workspaces")
async def list_workspaces(user: Account, db: DbSession) -> list[WorkspaceSummary]:
    return await service.list_workspaces(db, user.id)


@router.post("/workspaces", status_code=201)
async def create_workspace(
    payload: WorkspaceCreate, user: Account, db: DbSession
) -> WorkspaceSummary:
    workspace = await service.create_workspace(db, owner=user, name=payload.name, kind=payload.kind)
    return service.workspace_summary(workspace, MembershipRole.ADMIN)


@router.patch("/workspaces/{workspace_id}")
async def rename_workspace(
    payload: WorkspaceUpdate, ctx: PathWorkspace, db: DbSession
) -> WorkspaceSummary:
    ctx.require("workspace:manage")
    ctx.workspace.name = payload.name
    await db.flush()
    return service.workspace_summary(ctx.workspace, ctx.role)


# ── Membres ───────────────────────────────────────────────────────────────────


@router.get("/workspaces/{workspace_id}/members")
async def list_members(ctx: PathWorkspace, db: DbSession) -> list[MemberOut]:
    return await team.list_members(db, ctx)


@router.patch("/workspaces/{workspace_id}/members/{user_id}")
async def change_role(
    user_id: uuid.UUID, payload: MemberUpdate, ctx: PathWorkspace, db: DbSession
) -> MemberOut:
    ctx.require("members:manage")
    return await team.change_role(db, ctx, user_id, payload.role)


@router.delete("/workspaces/{workspace_id}/members/{user_id}", status_code=204)
async def remove_member(user_id: uuid.UUID, ctx: PathWorkspace, db: DbSession) -> None:
    ctx.require("members:manage")
    await team.remove_member(db, ctx, user_id)


# ── Invitations ───────────────────────────────────────────────────────────────


@router.get("/workspaces/{workspace_id}/invitations")
async def list_invitations(ctx: PathWorkspace, db: DbSession) -> list[InvitationOut]:
    ctx.require("members:manage")
    return await team.list_invitations(db, ctx)


@router.post("/workspaces/{workspace_id}/invitations", status_code=201)
async def invite(payload: InvitationCreate, ctx: PathWorkspace, db: DbSession) -> InvitationSent:
    ctx.require("members:manage")
    return await team.invite(db, ctx, payload)


@router.post("/workspaces/{workspace_id}/invitations/{invitation_id}/resend", status_code=201)
async def resend_invitation(
    invitation_id: uuid.UUID, ctx: PathWorkspace, db: DbSession
) -> InvitationSent:
    ctx.require("members:manage")
    return await team.resend_invitation(db, ctx, invitation_id)


@router.delete("/workspaces/{workspace_id}/invitations/{invitation_id}", status_code=204)
async def revoke_invitation(invitation_id: uuid.UUID, ctx: PathWorkspace, db: DbSession) -> None:
    ctx.require("members:manage")
    await team.revoke_invitation(db, ctx, invitation_id)


@router.get("/invitations/{token}")
async def preview_invitation(token: str, user: Account, db: DbSession) -> InvitationPreview:
    return await team.preview_invitation(db, user, token)


@router.post("/invitations/{token}/accept")
async def accept_invitation(token: str, user: Account, db: DbSession) -> WorkspaceSummary:
    return await team.accept_invitation(db, user, token)
