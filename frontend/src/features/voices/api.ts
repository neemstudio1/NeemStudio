import { keepPreviousData, useInfiniteQuery, useQuery } from '@tanstack/react-query'

import { useActiveWorkspace } from '@/features/accounts/api'
import type { Gender } from '@/features/talents/api'
import { apiFetch } from '@/lib/api/client'

export type VoiceAge = 'young' | 'middle_aged' | 'old'
export type VoiceUse =
  | 'conversational'
  | 'narrative_story'
  | 'social_media'
  | 'advertisement'
  | 'informative_educational'
  | 'entertainment_tv'
  | 'characters_animation'

/** Une voix de la bibliothèque, commune à tous les espaces et séparée des talents. */
export interface Voice {
  id: string
  name: string
  description: string
  /** null : voix neutre. */
  gender: Gender | null
  age: VoiceAge | null
  /** Codes de langue ; la première est la langue d'origine. */
  languages: string[]
  accent: string | null
  use: VoiceUse | null
  /** Faux : retirée de la bibliothèque, encore visible dans les projets qui l'utilisent. */
  is_active: boolean
}

export interface VoicePage {
  items: Voice[]
  total: number
}

export interface VoiceFilterValues {
  languages: { value: string; count: number }[]
  accents: { value: string; count: number }[]
}

export interface VoiceSample {
  url: string
  mime_type: string
  duration_ms: number | null
}

export interface VoiceSearch {
  q: string
  /** '' : toutes les valeurs. */
  language: string
  accent: string
  gender: Gender | ''
  age: VoiceAge | ''
  use: VoiceUse | ''
  /** Tous les accents d'Afrique à la fois. */
  african: boolean
}

export const NO_FILTER: VoiceSearch = {
  q: '',
  language: '',
  accent: '',
  gender: '',
  age: '',
  use: '',
  african: false,
}

const PAGE_SIZE = 30

function searchPath(search: VoiceSearch, offset: number) {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) })
  for (const [name, value] of Object.entries(search) as [string, string | boolean][]) {
    if (value) params.set(name, String(value))
  }
  return `/voices?${params.toString()}`
}

function useReady() {
  return useActiveWorkspace() !== undefined
}

/** Changer un filtre vide la liste le temps de la réponse : montrer encore les voix de l'ancien
 * filtre ferait croire que le nouveau n'est pas respecté. */
export function useVoices(search: VoiceSearch) {
  return useInfiniteQuery({
    queryKey: ['voices', 'list', search],
    queryFn: ({ pageParam }) => apiFetch<VoicePage>(searchPath(search, pageParam)),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((sum, page) => sum + page.items.length, 0)
      return last.items.length > 0 && loaded < last.total ? loaded : undefined
    },
    enabled: useReady(),
  })
}

/** Langues et accents réellement présents ; les accents sont ceux de la langue choisie. */
export function useVoiceFilters(language: string) {
  return useQuery({
    queryKey: ['voices', 'filters', language],
    queryFn: () =>
      apiFetch<VoiceFilterValues>(
        language ? `/voices/filters?language=${language}` : '/voices/filters',
      ),
    placeholderData: keepPreviousData,
    staleTime: 10 * 60_000,
    enabled: useReady(),
  })
}

/** Extrait d'une voix : demandé à la première écoute, puis gardé (l'adresse vaut 1 h). */
export const sampleQuery = (voiceId: string) => ({
  queryKey: ['voices', voiceId, 'sample'],
  queryFn: () => apiFetch<VoiceSample>(`/voices/${voiceId}/sample`),
  staleTime: 50 * 60_000,
  retry: false,
})
