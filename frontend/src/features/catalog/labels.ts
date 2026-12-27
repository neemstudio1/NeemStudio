import type { Casting, FormatChannel, StudioCategory } from './api'

export const STUDIO_FILTERS: readonly { value: 'all' | StudioCategory; label: string }[] = [
  { value: 'all', label: 'Tous' },
  { value: 'paid', label: 'Paid Ads' },
  { value: 'organic', label: 'Organic' },
  { value: 'ugc', label: 'UGC' },
  { value: 'product', label: 'Produit' },
  { value: 'story', label: 'Storytelling' },
  { value: 'anim', label: 'Animation' },
]

export const CASTING_LABEL: Record<Casting, string> = {
  none: 'Sans casting',
  single: '1 talent',
  duo: '2 talents',
  ensemble: 'Casting multiple',
}

export const FORMAT_CATEGORIES: Record<FormatChannel, readonly { value: string; label: string }[]> =
  {
    meta: [
      { value: 'static', label: 'Images statiques' },
      { value: 'carousel', label: 'Carrousels' },
      { value: 'short', label: 'Vidéos courtes' },
      { value: 'story', label: 'Vidéos narratives' },
      { value: 'remix', label: 'Remix' },
    ],
    social: [
      { value: 'trend', label: 'Tendances' },
      { value: 'story', label: 'Storytelling' },
      { value: 'product', label: 'Produit' },
      { value: 'format', label: 'Formats NEEM' },
    ],
  }

/** « Gratuit », « 1 crédit », « 25 crédits ». */
export function costLabel(credits: number): string {
  if (credits === 0) return 'Gratuit'
  return `${credits.toLocaleString('fr-FR')} crédit${credits >= 2 ? 's' : ''}`
}
