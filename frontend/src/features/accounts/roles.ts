import type { Role } from './api'

/** Les droits eux-mêmes sont vérifiés par l'API (accounts/permissions.py). */
export const ROLES: readonly { value: Role; label: string; description: string }[] = [
  {
    value: 'admin',
    label: 'Administrateur',
    description: 'Gère l’équipe et la facturation, crée et génère.',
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

/** Créer et modifier des projets (droit « projects:write »). */
export function canWriteProjects(role: Role): boolean {
  return role !== 'client_viewer'
}

export function isRole(value: string): value is Role {
  return ROLES.some((role) => role.value === value)
}

export function roleLabel(role: Role): string {
  return ROLES.find(({ value }) => value === role)?.label ?? role
}
