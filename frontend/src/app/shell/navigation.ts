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
}

/** Les 12 studios du prototype (slug d'URL → nom). */
export const STUDIOS: readonly { slug: string; name: string }[] = [
  { slug: 'ugc', name: 'UGC Studio' },
  { slug: 'interview', name: 'Street Interview' },
  { slug: 'podcast', name: 'Podcast Studio' },
  { slug: 'drama', name: 'Drama Studio' },
  { slug: 'skit', name: 'Skits & Comedy' },
  { slug: 'anim', name: 'Animation Studio' },
  { slug: 'demo', name: 'Product Demo' },
  { slug: 'explainer', name: '3D Explainer' },
  { slug: 'influencer', name: 'AI Influencer Shorts' },
  { slug: 'storytime', name: 'Storytime Studio' },
  { slug: 'voice', name: 'Voice / WhatsApp' },
  { slug: 'fashion', name: 'Fashion & Lifestyle' },
]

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
    items: [
      {
        label: 'Tous les studios',
        to: '/studios',
        icon: 'grid',
        description: 'Formats guidés pas à pas',
      },
      ...STUDIOS.slice(0, 6).map((studio) => ({
        label: studio.name,
        to: `/studios/${studio.slug}`,
        icon: 'studio' as const,
      })),
    ],
  },
  {
    id: 'video',
    label: 'Vidéo',
    match: [],
    items: [
      { label: 'Créer une vidéo', to: '/studios', icon: 'video', description: 'Choisir un studio' },
      { label: 'Product Demo', to: '/studios/demo', icon: 'film' },
      { label: 'UGC Studio', to: '/studios/ugc', icon: 'user' },
      { label: 'Mes projets vidéo', to: '/projets', icon: 'folder' },
    ],
  },
  { id: 'audio', label: 'Audio', to: '/audio', match: ['/audio'] },
  { id: 'talents', label: 'AI Talent', to: '/talents', match: ['/talents'] },
  { id: 'projects', label: 'Projects', to: '/projets', match: ['/projets'] },
  { id: 'more', label: 'More', match: ['/credits', '/parametres', '/admin'], items: MORE_ITEMS },
]

export function isActive(entry: NavEntry, pathname: string) {
  if (entry.to === '/' && entry.match.length === 0) return pathname === '/'
  return entry.match.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`))
}
