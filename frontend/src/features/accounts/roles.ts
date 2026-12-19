import type { AssignableRole, Role } from './api'

/** Rôles que l'on peut donner. Les droits eux-mêmes sont vérifiés par l'API (accounts/permissions.py). */
export const ROLES: readonly { value: AssignableRole; label: string; description: string }[] = [
  {
    value: 'admin',
    label: 'Administrateur',
    description: 'Gère l’équipe, renomme l’espace, crée et génère.',
  },
  {
    value: 'creative',
    label: 'Créatif',
    description: 'Crée les projets et lance des générations.',
  },
  {
    value: 'media_buyer',
    label: 'Media buyer',
    description: 'Crée les projets et lance des générations.',
  },
  {
    value: 'client_viewer',
    label: 'Client',
    description: 'Consulte les projets et les exports, sans rien modifier.',
  },
]

export const OWNER = {
  label: 'Propriétaire',
  description:
    'A créé l’espace. Tous les droits, dont la facturation et la suppression de l’espace.',
}

/** Inviter, changer un rôle, retirer un membre (droit « members:manage »). */
export function canManageTeam(role: Role): boolean {
  return role === 'owner' || role === 'admin'
}

/** Créer et modifier des projets (droit « projects:write »). */
export function canWriteProjects(role: Role): boolean {
  return role !== 'client_viewer'
}

export function isRole(value: string): value is AssignableRole {
  return ROLES.some((role) => role.value === value)
}

export function roleLabel(role: Role): string {
  if (role === 'owner') return OWNER.label
  return ROLES.find(({ value }) => value === role)?.label ?? role
}
