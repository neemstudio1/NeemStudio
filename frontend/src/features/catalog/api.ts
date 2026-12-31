import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'

export type StudioCategory = 'paid' | 'organic' | 'ugc' | 'product' | 'story' | 'anim'
export type ProjectStep = 'product' | 'script' | 'cast' | 'refs' | 'board' | 'gen' | 'preview'
export type Casting = 'none' | 'single' | 'duo' | 'ensemble'
export type ModelKind = 'llm' | 'image' | 'image_edit' | 'video_ref' | 'tts' | 'lipsync'
export type PricingUnit =
  'per_image' | 'per_second' | 'per_call' | 'per_1000_chars' | 'per_1000_tokens'
export type VideoQuality = '360p' | '480p' | '720p' | '1080p' | '4k'
export type FormatChannel = 'meta' | 'social'

export interface Step {
  key: ProjectStep
  label: string
  description: string
}

export interface Studio {
  id: string
  name: string
  description: string
  format_code: string | null
  image_url: string | null
  categories: StudioCategory[]
  is_hot: boolean
  steps: Step[]
  profile: {
    casting: Casting
    roles: { key: string; label: string; description: string; default_talent: string | null }[]
    script_kind: string
    script_label: string
    settings: { label: string; image_url: string }[]
    inherited: boolean
  }
}

export interface AiModel {
  id: string
  name: string
  provider: string
  kind: ModelKind
  pricing_unit: PricingUnit
  /** Prix d'une unité (image, appel…), en crédits entiers ; 0 : gratuit. */
  credits: number
  /** Vidéo seulement : une ligne par qualité. */
  quality: VideoQuality | null
  /** Vidéo : durées de plan acceptées ; null : toutes. */
  durations_s: number[] | null
  /** Vidéo : prix des plans demandés à useModels ; null ou absent sinon. */
  duration_credits?: number | null
  badge: string | null
  /** Proposé d'office : badge « Recommandé », sinon le moins cher. */
  is_default: boolean
}

export interface AdFormat {
  id: string
  channel: FormatChannel
  category: string
  name: string
  description: string
  media_kind: 'image' | 'video' | 'carousel'
  image_url: string | null
  placements: string[]
  duration_hint: string | null
  /** Studio qui produit ce format ; null : « Bientôt ». */
  studio_id: string | null
  studio_name: string | null
}

/** Le catalogue change rarement : l'API le garde 5 min, le navigateur aussi. */
const CATALOG_STALE_MS = 5 * 60 * 1000

export function useStudios() {
  return useQuery({
    queryKey: ['catalog', 'studios'],
    queryFn: () => apiFetch<Studio[]>('/catalog/studios'),
    staleTime: CATALOG_STALE_MS,
  })
}

export function useStudio(id: string) {
  const queryClient = useQueryClient()
  return useQuery({
    queryKey: ['catalog', 'studios', id],
    queryFn: () => apiFetch<Studio>(`/catalog/studios/${id}`),
    staleTime: CATALOG_STALE_MS,
    enabled: id !== '',
    // Venant de /studios, la fiche est déjà dans la liste : affichage immédiat.
    initialData: () =>
      queryClient
        .getQueryData<Studio[]>(['catalog', 'studios'])
        ?.find((studio) => studio.id === id),
    retry: false,
  })
}

/** Modèles d'IA d'un usage. Vidéo : ceux d'une qualité, avec leur prix pour ces durées de plans. */
export function useModels(
  kind?: ModelKind,
  video?: { quality: VideoQuality; durations: number[] },
) {
  const query = new URLSearchParams(kind ? { kind } : {})
  if (video) {
    query.set('quality', video.quality)
    for (const duration of video.durations) query.append('duration_s', String(duration))
  }
  const params = query.toString()
  return useQuery({
    queryKey: ['catalog', 'models', params || 'all'],
    queryFn: () => apiFetch<AiModel[]>(`/catalog/models${params ? `?${params}` : ''}`),
    staleTime: CATALOG_STALE_MS,
    // Une durée change : la liste reste affichée pendant le calcul des nouveaux prix.
    ...(video ? { placeholderData: keepPreviousData } : {}),
  })
}

export function useFormats(channel: FormatChannel) {
  return useQuery({
    queryKey: ['catalog', 'formats', channel],
    queryFn: () => apiFetch<AdFormat[]>(`/catalog/formats/${channel}`),
    staleTime: CATALOG_STALE_MS,
  })
}
