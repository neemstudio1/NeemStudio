import { useStudios } from '@/features/catalog/api'

import { NAV, type NavEntry, type NavItem } from './navigation'

/** Menus de la barre : les Studios viennent du catalogue (liens par id, jamais en dur). */
export function useNav(): NavEntry[] {
  const { data: studios = [] } = useStudios()
  return NAV.map((entry) => {
    if (!entry.studios || !entry.items) return entry
    const picked = entry.studios === 'hot' ? studios.filter((s) => s.is_hot) : studios.slice(0, 6)
    const links: NavItem[] = picked.map((studio) => ({
      label: studio.name,
      to: `/studios/${studio.id}`,
      icon: 'studio',
    }))
    // « Tous les studios » / « Créer une vidéo » en tête, les autres liens fixes à la fin.
    const [first, ...rest] = entry.items
    return { ...entry, items: [...(first ? [first] : []), ...links, ...rest] }
  })
}
