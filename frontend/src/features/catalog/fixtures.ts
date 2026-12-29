/** Données de test du catalogue, au format renvoyé par l'API. */
import type { AdFormat, AiModel, Studio } from './api'

export const UGC_ID = '0b6d6a2e-1c1f-4b5e-9a51-6d1f3c2a0001'
export const DRAMA_ID = '0b6d6a2e-1c1f-4b5e-9a51-6d1f3c2a0002'
export const UNKNOWN_ID = '0b6d6a2e-1c1f-4b5e-9a51-6d1f3c2a0999'

const STEPS: Studio['steps'] = [
  { key: 'product', label: 'Produit', description: 'Le produit et l’offre.' },
  { key: 'script', label: 'Script', description: 'Le texte de la pub.' },
  { key: 'cast', label: 'Casting', description: 'Les talents.' },
  { key: 'refs', label: 'Références', description: 'Les images de référence.' },
  { key: 'board', label: 'Storyboard', description: 'Les plans.' },
  { key: 'gen', label: 'Génération', description: 'Les rendus.' },
  { key: 'preview', label: 'Aperçu & Export', description: 'Le montage final.' },
]

export const STUDIOS: Studio[] = [
  {
    id: UGC_ID,
    name: 'UGC Studio',
    description: 'Un créateur présente le produit face caméra.',
    format_code: 'UGC',
    image_url: null,
    categories: ['paid', 'ugc'],
    is_hot: true,
    steps: STEPS,
    profile: {
      casting: 'single',
      roles: [
        {
          key: 'creator',
          label: 'Créateur',
          description: 'Parle face caméra.',
          default_talent: null,
        },
      ],
      script_kind: 'monologue',
      script_label: 'Monologue',
      settings: [{ label: 'Salon', image_url: '/img/salon.webp' }],
      inherited: false,
    },
  },
  {
    id: DRAMA_ID,
    name: 'Drama Studio',
    description: 'Une mini-série qui met le produit en scène.',
    format_code: null,
    image_url: null,
    categories: ['story'],
    is_hot: false,
    steps: STEPS,
    profile: {
      casting: 'ensemble',
      roles: [
        { key: 'a', label: 'Héroïne', description: 'Personnage principal.', default_talent: null },
        { key: 'b', label: 'Amie', description: 'Confidente.', default_talent: null },
        { key: 'c', label: 'Rival', description: 'Antagoniste.', default_talent: null },
      ],
      script_kind: 'dialogue',
      script_label: 'Dialogue',
      settings: [],
      inherited: false,
    },
  },
]

export const MODELS: AiModel[] = [
  {
    id: 'llm-fin',
    name: 'Gemini Fin',
    provider: 'Google',
    kind: 'llm',
    pricing_unit: 'per_call',
    credits: 4,
    quality: null,
    durations_s: null,
    badge: 'Top',
    is_default: false,
  },
  {
    id: 'llm-eco',
    name: 'Gemini Éco',
    provider: 'Google',
    kind: 'llm',
    pricing_unit: 'per_call',
    credits: 1,
    quality: null,
    durations_s: null,
    badge: null,
    is_default: true,
  },
  {
    id: 'img-fin',
    name: 'Image Fine',
    provider: 'Google',
    kind: 'image',
    pricing_unit: 'per_image',
    credits: 3,
    quality: null,
    durations_s: null,
    badge: null,
    is_default: true,
  },
  {
    id: 'img-eco',
    name: 'Image Éco',
    provider: 'Google',
    kind: 'image',
    pricing_unit: 'per_image',
    credits: 1,
    quality: null,
    durations_s: null,
    badge: null,
    is_default: false,
  },
  {
    id: 'edit-fin',
    name: 'Retouche Fine',
    provider: 'Google',
    kind: 'image_edit',
    pricing_unit: 'per_image',
    credits: 4,
    quality: null,
    durations_s: null,
    badge: null,
    is_default: true,
  },
]

export const META_FORMATS: AdFormat[] = [
  {
    id: 'f1',
    channel: 'meta',
    category: 'static',
    name: 'Image produit',
    description: 'Le produit seul, fond épuré.',
    media_kind: 'image',
    image_url: null,
    placements: ['feed'],
    duration_hint: null,
    studio_id: null,
    studio_name: null,
  },
  {
    id: 'f2',
    channel: 'meta',
    category: 'short',
    name: 'Témoignage UGC',
    description: 'Un client raconte son expérience.',
    media_kind: 'video',
    image_url: null,
    placements: ['reels'],
    duration_hint: '15\u201330 s',
    studio_id: UGC_ID,
    studio_name: 'UGC Studio',
  },
  {
    id: 'f3',
    channel: 'meta',
    category: 'short',
    name: 'Démo rapide',
    description: 'Le produit en action.',
    media_kind: 'video',
    image_url: null,
    placements: ['reels'],
    duration_hint: null,
    studio_id: null,
    studio_name: null,
  },
]

/** Réponses de l'API du catalogue pour un fetch simulé ; undefined si le chemin n'en est pas. */
export function catalogReply(path: string): Response | undefined {
  const url = path.split('?')[0] ?? ''
  if (url === '/api/catalog/studios') return json(STUDIOS)
  if (url.startsWith('/api/catalog/studios/')) {
    const studio = STUDIOS.find((item) => url.endsWith(item.id))
    return studio
      ? json(studio)
      : json({ error: { code: 'studio_not_found', message: 'Studio introuvable' } }, 404)
  }
  if (url === '/api/catalog/models') {
    const kind = new URL(path, 'http://test').searchParams.get('kind')
    return json(MODELS.filter((model) => kind === null || model.kind === kind))
  }
  if (url === '/api/catalog/formats/meta') return json(META_FORMATS)
  if (url === '/api/catalog/formats/social') return json([])
  return undefined
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}
