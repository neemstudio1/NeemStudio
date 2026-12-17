"""Espaces, équipe, droits, isolation et invitations."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

import httpx
import pytest
from fastapi import APIRouter, Depends
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.db import DbSession
from app.core.errors import AppError
from app.main import create_app
from app.modules.accounts import team
from app.modules.accounts.context import WorkspaceContext, require_permission, scoped
from app.modules.accounts.models import Invitation, Membership, MembershipRole, User, Workspace
from app.modules.accounts.permissions import ROLE_PERMISSIONS
from app.modules.notifications import email as email_module
from app.modules.notifications.email import Email, invitation_email
from tests.conftest import TokenFactory

ADMIN = "admin@neem.studio"
AICHA = "aicha@neem.studio"
KOFI = "kofi@neem.studio"


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[Email]:
    sent: list[Email] = []

    async def fake_send(email: Email) -> bool:
        sent.append(email)
        return True

    monkeypatch.setattr(team, "send_email", fake_send)
    return sent


def token_of(email: Email) -> str:
    return email.text.split("/invitation/")[1].split()[0]


class Team:
    """Raccourcis : appels au nom d'un utilisateur."""

    def __init__(self, api: AsyncClient, tokens: TokenFactory, outbox: list[Email]) -> None:
        self.api, self.tokens, self.outbox = api, tokens, outbox

    async def call(
        self, who: str, method: str, path: str, json: Any = None, workspace: str | None = None
    ) -> httpx.Response:
        headers = self.tokens.headers(who)
        if workspace:
            headers["X-Workspace-Id"] = workspace
        return await self.api.request(method, f"/api{path}", headers=headers, json=json)

    async def create(self, who: str, name: str = "Lumi Skin") -> str:
        response = await self.call(who, "POST", "/workspaces", {"name": name})
        assert response.status_code == 201
        return str(response.json()["id"])

    async def join(self, workspace: str, who: str, role: str, admin: str = ADMIN) -> str:
        """Invite puis fait accepter `who` ; renvoie son id."""
        sent = await self.call(
            admin, "POST", f"/workspaces/{workspace}/invitations", {"email": who, "role": role}
        )
        assert sent.status_code == 201, sent.text
        accepted = await self.call(who, "POST", f"/invitations/{token_of(self.outbox[-1])}/accept")
        assert accepted.status_code == 200, accepted.text
        return str((await self.call(who, "GET", "/me")).json()["id"])


@pytest.fixture
def team_api(api: AsyncClient, tokens: TokenFactory, outbox: list[Email]) -> Team:
    return Team(api, tokens, outbox)


# ── Parcours principal ────────────────────────────────────────────────────────


async def test_invite_and_join(team_api: Team) -> None:
    workspace = await team_api.create(ADMIN)
    await team_api.join(workspace, "Aicha@Neem.studio", "creative")
    [email] = team_api.outbox
    assert email.to == AICHA
    assert "Lumi Skin" in email.subject

    names = {
        w["name"]: w["role"] for w in (await team_api.call(AICHA, "GET", "/workspaces")).json()
    }
    assert names == {"Mon espace": "admin", "Lumi Skin": "creative"}
    members = (await team_api.call(AICHA, "GET", f"/workspaces/{workspace}/members")).json()
    assert {m["email"]: m["role"] for m in members} == {ADMIN: "admin", AICHA: "creative"}


async def test_rename_workspace_is_admin_only(team_api: Team) -> None:
    workspace = await team_api.create(ADMIN)
    await team_api.join(workspace, AICHA, "creative")
    path = f"/workspaces/{workspace}"
    assert (await team_api.call(AICHA, "PATCH", path, {"name": "X"})).status_code == 403
    renamed = await team_api.call(ADMIN, "PATCH", path, {"name": "Lumi"})
    assert renamed.json()["name"] == "Lumi"


# ── Isolation entre espaces ───────────────────────────────────────────────────


async def test_outsider_cannot_read_or_write_another_workspace(team_api: Team) -> None:
    workspace = await team_api.create(ADMIN)
    member = (await team_api.call(ADMIN, "GET", "/me")).json()["id"]
    base = f"/workspaces/{workspace}"
    for method, path, json in [
        ("PATCH", base, {"name": "Piraté"}),
        ("GET", f"{base}/members", None),
        ("PATCH", f"{base}/members/{member}", {"role": "client_viewer"}),
        ("DELETE", f"{base}/members/{member}", None),
        ("GET", f"{base}/invitations", None),
        ("POST", f"{base}/invitations", {"email": KOFI, "role": "admin"}),
    ]:
        response = await team_api.call(KOFI, method, path, json)
        assert response.status_code == 403, (method, path)
    unknown = await team_api.call(KOFI, "GET", f"/workspaces/{uuid.uuid4()}/members")
    assert unknown.json() == response.json()


async def test_admin_cannot_reach_another_workspace_through_his_own(team_api: Team) -> None:
    """Un admin de A, dans l'URL de A, ne peut pas viser une invitation ou un membre de B."""
    mine, other = await team_api.create(KOFI, "A"), await team_api.create(ADMIN, "B")
    invitation = await team_api.call(
        ADMIN, "POST", f"/workspaces/{other}/invitations", {"email": AICHA, "role": "creative"}
    )
    invitation_id = invitation.json()["id"]
    member = (await team_api.call(ADMIN, "GET", "/me")).json()["id"]
    for method, path in [
        ("DELETE", f"/workspaces/{mine}/invitations/{invitation_id}"),
        ("POST", f"/workspaces/{mine}/invitations/{invitation_id}/resend"),
        ("DELETE", f"/workspaces/{mine}/members/{member}"),
    ]:
        assert (await team_api.call(KOFI, method, path)).status_code == 404
    assert len((await team_api.call(ADMIN, "GET", f"/workspaces/{other}/invitations")).json()) == 1


async def test_scoped_filters_select_update_and_delete(db_session: AsyncSession) -> None:
    user = User(email=ADMIN)
    spaces = [Workspace(name=name, kind="brand") for name in "AB"]
    db_session.add_all([user, *spaces])
    await db_session.flush()
    for space in spaces:
        db_session.add(
            Invitation(
                workspace_id=space.id,
                email=AICHA,
                role="creative",
                token_hash=space.name * 64,
                expires_at=datetime.now(UTC),
            )
        )
    await db_session.flush()
    ctx = WorkspaceContext(user=user, workspace=spaces[0], role=MembershipRole.ADMIN)

    async def emails() -> list[str]:
        query = select(Invitation.email).order_by(Invitation.token_hash)
        return list(await db_session.scalars(query))

    found = list(await db_session.scalars(scoped(select(Invitation), ctx)))
    assert [i.workspace_id for i in found] == [spaces[0].id]
    assert await db_session.scalar(scoped(select(func.count(Invitation.id)), ctx)) == 1
    await db_session.execute(scoped(update(Invitation).values(email=KOFI), ctx))
    assert await emails() == [KOFI, AICHA]
    await db_session.execute(scoped(delete(Invitation), ctx))
    assert await emails() == [AICHA]

    with pytest.raises(TypeError):
        scoped(select(User), ctx)


# ── Droits ────────────────────────────────────────────────────────────────────


def test_permission_matrix() -> None:
    create = {"projects:read", "projects:write", "generations:create"}
    manage = {"workspace:manage", "members:manage", "billing:manage"}
    assert {
        MembershipRole.ADMIN: create | manage,
        MembershipRole.CREATIVE: create,
        MembershipRole.MEDIA_BUYER: create,
        MembershipRole.CLIENT_VIEWER: {"projects:read"},
    } == ROLE_PERMISSIONS


@pytest.fixture
async def project_api(
    team_api: Team, sessions: async_sessionmaker[AsyncSession]
) -> AsyncIterator[Team]:
    """Routes « projet » fictives : le module n'existe pas encore, sa protection si."""
    app = create_app()
    router = APIRouter(prefix="/api/_projects")

    @router.get("")
    async def read(
        ctx: Annotated[WorkspaceContext, Depends(require_permission("projects:read"))],
        db: DbSession,
    ) -> int:
        return await db.scalar(scoped(select(func.count(Membership.user_id)), ctx)) or 0

    @router.post("")
    async def write(
        ctx: Annotated[WorkspaceContext, Depends(require_permission("projects:write"))],
    ) -> str:
        return ctx.workspace.name

    app.include_router(router)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield Team(client, team_api.tokens, team_api.outbox)


async def test_active_workspace_header_decides_rights(project_api: Team) -> None:
    workspace = await project_api.create(ADMIN)
    await project_api.join(workspace, AICHA, "client_viewer")
    await project_api.join(workspace, KOFI, "media_buyer")

    async def status(who: str, method: str, workspace: str | None = workspace) -> int:
        return (await project_api.call(who, method, "/_projects", None, workspace)).status_code

    assert await status(AICHA, "GET") == 200
    assert await status(AICHA, "POST") == 403
    assert await status(KOFI, "POST") == 200
    assert await status("inconnu@neem.studio", "GET") == 403
    assert await status(ADMIN, "GET", None) == 400
    assert await status(ADMIN, "GET", "pas-un-uuid") == 422


# ── Membres ───────────────────────────────────────────────────────────────────


async def test_last_admin_is_protected(team_api: Team) -> None:
    workspace = await team_api.create(ADMIN)
    aicha = await team_api.join(workspace, AICHA, "creative")
    admin = (await team_api.call(ADMIN, "GET", "/me")).json()["id"]
    path = f"/workspaces/{workspace}/members"

    for method, json in [("DELETE", None), ("PATCH", {"role": "creative"})]:
        response = await team_api.call(ADMIN, method, f"{path}/{admin}", json)
        assert (response.status_code, response.json()["error"]["code"]) == (409, "last_admin")

    promoted = await team_api.call(ADMIN, "PATCH", f"{path}/{aicha}", {"role": "admin"})
    assert promoted.json()["role"] == "admin"
    assert (await team_api.call(ADMIN, "DELETE", f"{path}/{admin}")).status_code == 204
    assert (await team_api.call(ADMIN, "GET", path)).status_code == 403


async def test_personal_workspace_keeps_its_creator(team_api: Team) -> None:
    me = (await team_api.call(ADMIN, "GET", "/me")).json()
    personal = next(w["id"] for w in me["workspaces"] if w["kind"] == "personal")
    aicha = await team_api.join(personal, AICHA, "admin")
    path = f"/workspaces/{personal}/members"

    members = {m["user_id"]: m for m in (await team_api.call(ADMIN, "GET", path)).json()}
    assert (members[me["id"]]["is_owner"], members[aicha]["is_owner"]) == (True, False)

    # Même un autre administrateur ne peut ni retirer ni rétrograder le créateur.
    for who, method, json in [
        (AICHA, "DELETE", None),
        (AICHA, "PATCH", {"role": "client_viewer"}),
        (ADMIN, "DELETE", None),
    ]:
        response = await team_api.call(who, method, f"{path}/{me['id']}", json)
        assert (response.status_code, response.json()["error"]["code"]) == (409, "personal_owner")
    unchanged = await team_api.call(AICHA, "PATCH", f"{path}/{me['id']}", {"role": "admin"})
    assert unchanged.status_code == 200

    # Les autres membres restent libres de partir.
    assert (await team_api.call(AICHA, "DELETE", f"{path}/{aicha}")).status_code == 204


async def test_two_admins_removing_each_other_leaves_one(team_api: Team) -> None:
    for _ in range(5):
        workspace = await team_api.create(ADMIN)
        aicha = await team_api.join(workspace, AICHA, "admin")
        admin = (await team_api.call(ADMIN, "GET", "/me")).json()["id"]
        path = f"/workspaces/{workspace}/members"
        results = await asyncio.gather(
            team_api.call(ADMIN, "DELETE", f"{path}/{aicha}"),
            team_api.call(AICHA, "DELETE", f"{path}/{admin}"),
        )
        assert sorted(r.status_code for r in results) in ([204, 403], [204, 409])


async def test_non_admin_cannot_manage_members(team_api: Team) -> None:
    workspace = await team_api.create(ADMIN)
    aicha = await team_api.join(workspace, AICHA, "creative")
    base = f"/workspaces/{workspace}"
    for method, path, json in [
        ("PATCH", f"/members/{aicha}", {"role": "admin"}),
        ("GET", "/invitations", None),
        ("POST", "/invitations", {"email": KOFI, "role": "admin"}),
    ]:
        assert (await team_api.call(AICHA, method, base + path, json)).status_code == 403


# ── Invitations ───────────────────────────────────────────────────────────────


async def _invite(team_api: Team, workspace: str, email: str = AICHA) -> httpx.Response:
    return await team_api.call(
        ADMIN, "POST", f"/workspaces/{workspace}/invitations", {"email": email, "role": "creative"}
    )


def code(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


async def test_token_is_never_exposed_nor_stored(
    team_api: Team, sessions: async_sessionmaker[AsyncSession], caplog: pytest.LogCaptureFixture
) -> None:
    response = await _invite(team_api, await team_api.create(ADMIN))
    token = token_of(team_api.outbox[0])
    await team_api.call(AICHA, "GET", f"/invitations/{token}")
    assert token not in response.text
    logged = [str(record.msg) for record in caplog.records if record.name == "app.request"]
    assert any("/api/invitations/***" in line for line in logged)
    assert not any(token in line for line in logged)
    async with sessions() as session:
        invitation = (await session.scalars(select(Invitation))).one()
    assert invitation.token_hash == team.hash_token(token)


async def test_invitation_is_single_use_and_bound_to_its_email(team_api: Team) -> None:
    await _invite(team_api, await team_api.create(ADMIN))
    path = f"/invitations/{token_of(team_api.outbox[0])}"

    assert code(await team_api.call(KOFI, "GET", path)) == (403, "invitation_other_email")
    assert code(await team_api.call(KOFI, "POST", f"{path}/accept")) == (
        403,
        "invitation_other_email",
    )
    preview = await team_api.call(AICHA, "GET", path)
    assert preview.json() == {
        "workspace_name": "Lumi Skin",
        "inviter_name": ADMIN,
        "role": "creative",
    }
    results = await asyncio.gather(
        *(team_api.call(AICHA, "POST", f"{path}/accept") for _ in range(3))
    )
    assert sorted(r.status_code for r in results) == [200, 410, 410]
    unknown = await team_api.call(AICHA, "POST", "/invitations/inconnu/accept")
    assert code(unknown) == (404, "invitation_not_found")


async def test_duplicate_invitations_are_refused(team_api: Team) -> None:
    workspace = await team_api.create(ADMIN)
    results = await asyncio.gather(*(_invite(team_api, workspace) for _ in range(3)))
    assert sorted(r.status_code for r in results) == [201, 409, 409]
    assert code(await _invite(team_api, workspace, ADMIN)) == (409, "already_member")


async def test_expired_invitation_can_be_replaced(
    team_api: Team, sessions: async_sessionmaker[AsyncSession]
) -> None:
    workspace = await team_api.create(ADMIN)
    await _invite(team_api, workspace)
    async with sessions() as session, session.begin():
        await session.execute(
            update(Invitation).values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    accept = f"/invitations/{token_of(team_api.outbox[0])}/accept"
    assert code(await team_api.call(AICHA, "POST", accept)) == (410, "invitation_expired")

    assert (await _invite(team_api, workspace)).status_code == 201
    assert code(await team_api.call(AICHA, "POST", accept)) == (410, "invitation_revoked")
    accept = f"/invitations/{token_of(team_api.outbox[1])}/accept"
    assert (await team_api.call(AICHA, "POST", accept)).status_code == 200


async def test_resend_and_revoke(team_api: Team) -> None:
    workspace = await team_api.create(ADMIN)
    first = (await _invite(team_api, workspace)).json()["id"]
    base = f"/workspaces/{workspace}/invitations"
    second = (await team_api.call(ADMIN, "POST", f"{base}/{first}/resend")).json()["id"]
    old, new = (f"/invitations/{token_of(email)}/accept" for email in team_api.outbox)
    assert code(await team_api.call(AICHA, "POST", old)) == (410, "invitation_revoked")

    assert (await team_api.call(ADMIN, "DELETE", f"{base}/{second}")).status_code == 204
    assert code(await team_api.call(AICHA, "POST", new)) == (410, "invitation_revoked")
    assert (await team_api.call(ADMIN, "GET", base)).json() == []


async def test_failed_email_cancels_the_invitation(
    team_api: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def failing_send(_: Email) -> bool:
        raise AppError("email_failed", "Échec", 502)

    workspace = await team_api.create(ADMIN)
    monkeypatch.setattr(team, "send_email", failing_send)
    assert (await _invite(team_api, workspace)).status_code == 502
    listed = await team_api.call(ADMIN, "GET", f"/workspaces/{workspace}/invitations")
    assert listed.json() == []


async def test_invitations_are_rate_limited(
    team_api: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(team, "MAX_INVITATIONS_PER_HOUR", 2)
    workspace = await team_api.create(ADMIN)
    statuses = [
        (await _invite(team_api, workspace, f"p{i}@neem.studio")).status_code for i in range(3)
    ]
    assert statuses == [201, 201, 429]


# ── E-mail ────────────────────────────────────────────────────────────────────


def test_invitation_email_escapes_user_content() -> None:
    email = invitation_email(
        to=AICHA, workspace="<b>Lumi</b>", inviter="<script>", role="Créatif", url="u", days=7
    )
    assert "<script>" not in email.html
    assert "&lt;b&gt;Lumi&lt;/b&gt;" in email.html


@pytest.mark.parametrize(("status", "ok"), [(201, True), (401, False)])
async def test_brevo_request(monkeypatch: pytest.MonkeyPatch, status: int, ok: bool) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status, json={})

    settings = get_settings().model_copy(
        update={"KEY_API_BREVO": SecretStr("cle"), "EMAIL_FROM": "n@neem.studio"}
    )
    real_client = httpx.AsyncClient
    monkeypatch.setattr(email_module, "get_settings", lambda: settings)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **_: real_client(transport=httpx.MockTransport(handler))
    )
    email = Email(to=AICHA, subject="S", html="<p>H</p>", text="T")
    if ok:
        assert await email_module.send_email(email) is True
    else:
        with pytest.raises(AppError):
            await email_module.send_email(email)
    assert requests[0].url == email_module.BREVO_URL
    assert requests[0].headers["api-key"] == "cle"
