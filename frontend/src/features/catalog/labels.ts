import type { AiModel, Casting, FormatChannel, StudioCategory } from './api'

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

const UNIT_LABEL: Record<AiModel['pricing_unit'], string> = {
  per_image: 'image',
  per_5s_video: '5 s de vidéo',
  per_1000_chars: '1 000 caractères',
  per_1000_tokens: '1 000 jetons',
}

/** « 1,5 crédit / image », « 6 crédits / 5 s de vidéo ». */
export function costLabel(model: Pick<AiModel, 'credit_cost' | 'pricing_unit'>): string {
  const cost = Number(model.credit_cost)
  const amount = cost.toLocaleString('fr-FR', { maximumFractionDigits: 2 })
  return `${amount} crédit${cost >= 2 ? 's' : ''} / ${UNIT_LABEL[model.pricing_unit]}`
}
