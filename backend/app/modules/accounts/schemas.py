import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AnyUrl,
    BaseModel,
    ConfigDict,
    EmailStr,
    StringConstraints,
    UrlConstraints,
)

from app.modules.accounts.models import ASSIGNABLE_ROLES, MembershipRole, WorkspaceKind

ShortName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
LowerEmail = Annotated[EmailStr, AfterValidator(str.lower)]
HttpsUrl = Annotated[AnyUrl, UrlConstraints(max_length=2048, allowed_schemes=["https"])]


def _assignable(role: MembershipRole) -> MembershipRole:
    if role not in ASSIGNABLE_ROLES:
        raise ValueError("le rôle de propriétaire ne s'attribue pas")
    return role


AssignableRole = Annotated[MembershipRole, AfterValidator(_assignable)]


class WorkspaceSummary(BaseModel):
    id: uuid.UUID
    name: str
    kind: WorkspaceKind
    role: MembershipRole


class MeResponse(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str | None
    avatar_url: str | None
    is_platform_admin: bool
    workspaces: list[WorkspaceSummary]


class MeUpdate(BaseModel):
    """Champs absents : inchangés. null : effacé."""

    model_config = ConfigDict(extra="forbid")

    display_name: ShortName | None = None
    avatar_url: HttpsUrl | None = None


class WorkspaceCreate(BaseModel):
    """L'espace personnel est créé automatiquement : on ne crée que des marques et des agences."""

    model_config = ConfigDict(extra="forbid")

    name: ShortName
    kind: Literal[WorkspaceKind.BRAND, WorkspaceKind.AGENCY] = WorkspaceKind.BRAND


class WorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ShortName


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str | None
    avatar_url: str | None
    role: MembershipRole
    joined_at: datetime


class MemberUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: AssignableRole


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: LowerEmail
    role: AssignableRole


class InvitationOut(BaseModel):
    """Invitation en attente. Le jeton n'est jamais renvoyé par l'API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    role: MembershipRole
    expires_at: datetime
    created_at: datetime


class InvitationSent(InvitationOut):
    # False : envoi non configuré (poste de développement), le lien est dans les logs de l'API.
    email_sent: bool


class InvitationPreview(BaseModel):
    workspace_name: str
    inviter_name: str | None
    role: MembershipRole
