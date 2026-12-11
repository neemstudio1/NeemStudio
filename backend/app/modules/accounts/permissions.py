"""Matrice des droits : seul endroit où l'on décide ce qu'un rôle peut faire."""

from typing import Literal

from app.modules.accounts.models import MembershipRole

Permission = Literal[
    "workspace:manage",  # renommer l'espace
    "members:manage",  # inviter, changer un rôle, retirer un membre
    "billing:manage",
    "projects:write",
    "generations:create",  # dépense des crédits
    "projects:read",  # projets et exports
]

_READ: frozenset[Permission] = frozenset({"projects:read"})
_CREATE: frozenset[Permission] = _READ | {"projects:write", "generations:create"}

ROLE_PERMISSIONS: dict[MembershipRole, frozenset[Permission]] = {
    MembershipRole.ADMIN: _CREATE | {"workspace:manage", "members:manage", "billing:manage"},
    MembershipRole.CREATIVE: _CREATE,
    MembershipRole.MEDIA_BUYER: _CREATE,
    MembershipRole.CLIENT_VIEWER: _READ,
}


def has_permission(role: MembershipRole | str, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[MembershipRole(role)]
