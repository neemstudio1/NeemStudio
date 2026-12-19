"""Matrice des droits : seul endroit où l'on décide ce qu'un rôle peut faire."""

from typing import Literal

from app.modules.accounts.models import MembershipRole

Permission = Literal[
    "workspace:delete",
    "billing:manage",  # abonnement, achat de crédits
    "workspace:manage",  # renommer l'espace
    "members:manage",  # inviter, changer un rôle, retirer un membre (sauf le propriétaire)
    "projects:write",
    "generations:create",  # dépense des crédits
    "projects:read",  # projets et exports
]

_READ: frozenset[Permission] = frozenset({"projects:read"})
_CREATE: frozenset[Permission] = _READ | {"projects:write", "generations:create"}
_ADMIN: frozenset[Permission] = _CREATE | {"workspace:manage", "members:manage"}

ROLE_PERMISSIONS: dict[MembershipRole, frozenset[Permission]] = {
    MembershipRole.OWNER: _ADMIN | {"workspace:delete", "billing:manage"},
    MembershipRole.ADMIN: _ADMIN,
    MembershipRole.CREATIVE: _CREATE,
    MembershipRole.MEDIA_BUYER: _CREATE,
    MembershipRole.CLIENT_VIEWER: _READ,
}


def has_permission(role: MembershipRole | str, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[MembershipRole(role)]
