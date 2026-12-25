import { useQuery } from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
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
