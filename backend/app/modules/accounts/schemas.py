import uuid
from typing import Annotated

from pydantic import AnyUrl, BaseModel, ConfigDict, StringConstraints, UrlConstraints

from app.modules.accounts.models import MembershipRole, WorkspaceKind

ShortName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
HttpsUrl = Annotated[AnyUrl, UrlConstraints(max_length=2048, allowed_schemes=["https"])]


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
