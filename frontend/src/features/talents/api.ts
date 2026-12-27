import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import { storeJob, type Job } from '@/features/jobs/api'
import { apiFetch } from '@/lib/api/client'

export const TAGS = [
  'ugc',
  'beauty',
  'podcast',
  'interview',
  'drama',
  'family',
  'skit',
  'tech',
  'b2b',
  'fashion',
] as const
export type TalentTag = (typeof TAGS)[number]

export const TAG_LABEL: Record<TalentTag, string> = {
  ugc: 'UGC',
  beauty: 'Beauté',
  podcast: 'Podcast',
  interview: 'Micro-trottoir',
  drama: 'Drama',
  family: 'Famille',
  skit: 'Sketch',
  tech: 'Tech',
  b2b: 'B2B',
  fashion: 'Mode',
}

/** Une carte de la grille. */
export interface TalentSummary {
  id: string
  name: string
  age: number
  city: string
  country: string
  role_label: string
  tags: TalentTag[]
  portrait_url: string | null
  /** Talent public NEEM : visible par tous, non modifiable. */
  is_public: boolean
}

export interface SheetImage {
  slot: string
  label: string
  url: string | null
}

/** La fiche complète (tiroir). */
export interface Talent extends TalentSummary {
  style: string
  personality: string
  languages: string[]
  voice_label: string | null
  has_voice: boolean
  views: SheetImage[]
  expressions: SheetImage[]
  usage_count: number
  can_edit: boolean
}

export interface VoiceSample {
  url: string
  mime_type: string
  duration_ms: number | null
}

function useWorkspaceId() {
  return useActiveWorkspace()?.id ?? ''
}

const talentsKey = (workspaceId: string) => workspaceKey(workspaceId, 'talents')

export function useTalents(tag: TalentTag | null, q: string) {
  const workspaceId = useWorkspaceId()
  const params = new URLSearchParams()
  if (tag) params.set('tag', tag)
  if (q) params.set('q', q)
  const query = params.toString()
  return useQuery({
    queryKey: [...talentsKey(workspaceId), 'list', tag ?? '', q],
    queryFn: () => apiFetch<TalentSummary[]>(query ? `/talents?${query}` : '/talents'),
    enabled: workspaceId !== '',
    placeholderData: (previous) => previous,
  })
}

export function useTalent(id: string | null) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: [...talentsKey(workspaceId), id ?? ''],
    queryFn: () => apiFetch<Talent>(`/talents/${id ?? ''}`),
    enabled: id !== null && workspaceId !== '',
  })
}

/** Extrait de la voix : demandé au 1er « Écouter », puis gardé (l'adresse vaut 1 h). */
export function useVoiceSample(id: string, enabled: boolean) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: [...talentsKey(workspaceId), id, 'voice'],
    queryFn: () => apiFetch<VoiceSample>(`/talents/${id}/voice-sample`),
    enabled: enabled && workspaceId !== '',
    staleTime: 50 * 60 * 1000,
    retry: false,
  })
}

/** Après une création ou un changement de voix : listes et fiches à relire. */
export function refreshTalents(queryClient: QueryClient, workspaceId: string) {
  return queryClient.invalidateQueries({ queryKey: talentsKey(workspaceId) })
}

export type Gender = 'female' | 'male'

/** Demande de création : une description libre, ou des champs, ou les deux. */
export interface TalentRequest {
  description?: string
  gender?: Gender
  age?: number
  city?: string
  /** Projet d'où vient la demande : ses consignes de Studio guident l'IA. */
  project_id?: string
}

/** Prix de la création d'un talent, en crédits (comme le serveur). */
export const CREATE_COST = 6

/** « Créer un talent » : lance le job talent.create (6 crédits, rien n'est débité s'il échoue). */
export function useCreateTalent() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (request: TalentRequest) =>
      apiFetch<Job>('/talents', { method: 'POST', json: request }),
    onSuccess: (job) => {
      storeJob(queryClient, job)
    },
  })
}

export interface VoiceOption {
  id: string
  name: string
  label: string
  is_current: boolean
}

/** Voix proposées à la création du talent (talents de l'espace seulement). */
export function useVoiceOptions(id: string, enabled: boolean) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: [...talentsKey(workspaceId), id, 'voices'],
    queryFn: () => apiFetch<VoiceOption[]>(`/talents/${id}/voices`),
    enabled: enabled && workspaceId !== '',
  })
}

export function useChooseVoice(id: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (voiceId: string) =>
      apiFetch<Talent>(`/talents/${id}/voice`, { method: 'PUT', json: { voice_id: voiceId } }),
    onSuccess: () => refreshTalents(queryClient, workspaceId),
  })
}
