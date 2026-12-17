import type { IconName } from '@/components/ui/Icon'

export interface NavItem {
  label: string
  to: string
  icon: IconName
  description?: string
}

export interface NavEntry {
  id: string
  label: string
  /** Lien direct… */
  to?: string
  /** …ou menu déroulant (version simple : une liste). */
  items?: NavItem[]
  /** Préfixes d'URL pour lesquels l'entrée est « active ». */
  match: string[]
  /** Studios du catalogue ajoutés au menu (voir useNav) : les 6 premiers, ou les « Hot ». */
  studios?: 'first' | 'hot'
}

export const MORE_ITEMS: NavItem[] = [
  {
    label: 'Crédits & abonnement',
    to: '/credits',
    icon: 'card',
    description: 'Solde, plans, historique',
  },
  {
    label: 'Équipe et rôles',
    to: '/parametres/equipe',
    icon: 'users',
    description: 'Membres, invitations',
  },
  {
    label: 'Paramètres',
    to: '/parametres',
    icon: 'gear',
    description: 'Thème, langue, intégrations',
  },
]

export const NAV: NavEntry[] = [
  { id: 'home', label: 'Home', to: '/', match: [] },
  {
    id: 'studios',
    label: 'Studios',
    match: ['/studios'],
    studios: 'first',
    items: [
      {
        label: 'Tous les studios',
        to: '/studios',
        icon: 'grid',
        description: 'Formats guidés pas à pas',
      },
    ],
  },
  {
    id: 'video',
    label: 'Vidéo',
    match: [],
    studios: 'hot',
    items: [
      { label: 'Créer une vidéo', to: '/studios', icon: 'video', description: 'Choisir un studio' },
      { label: 'Mes projets vidéo', to: '/projets', icon: 'folder' },
    ],
  },
  { id: 'meta', label: 'Meta Ads', to: '/meta-ads', match: ['/meta-ads'] },
  { id: 'social', label: 'TikTok & Reels', to: '/tiktok-reels', match: ['/tiktok-reels'] },
  { id: 'audio', label: 'Audio', to: '/audio', match: ['/audio'] },
  { id: 'talents', label: 'AI Talent', to: '/talents', match: ['/talents'] },
  { id: 'projects', label: 'Projects', to: '/projets', match: ['/projets'] },
  { id: 'more', label: 'More', match: ['/credits', '/parametres', '/admin'], items: MORE_ITEMS },
]

export function isActive(entry: NavEntry, pathname: string) {
  if (entry.to === '/' && entry.match.length === 0) return pathname === '/'
  return entry.match.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`))
}
