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

export type Gender = 'female' | 'male'

/** Une carte de la grille. */
export interface TalentSummary {
  id: string
  name: string
  gender: Gender
  age: number
  city: string
  country: string
  role_label: string
  tags: TalentTag[]
  portrait_url: string | null
  /** Talent public NEEM : visible par tous, non modifiable. */
  is_public: boolean
  /** Faux : son portrait attend d'être gardé, il ne peut pas encore jouer un rôle. */
  is_ready: boolean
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
  /** Fiche complète : face, profil, dos et gros plans sur une seule image. */
  sheet_url: string | null
  /** Créé depuis la photo d'une vraie personne, avec son accord. */
  from_photo: boolean
  views: SheetImage[]
  expressions: SheetImage[]
  usage_count: number
  can_edit: boolean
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

/** Après une création : listes et fiches à relire. */
export function refreshTalents(queryClient: QueryClient, workspaceId: string) {
  return queryClient.invalidateQueries({ queryKey: talentsKey(workspaceId) })
}

/** Demande de création : une description libre, des champs, ou les deux. */
export interface TalentRequest {
  description?: string
  name?: string
  gender?: Gender
  age?: number
  city?: string
  /** Projet d'où vient la demande : ses consignes de Studio guident l'IA. */
  project_id?: string
  /** Vraie photo : la fiche complète est faite directement, avec l'accord de la personne. */
  photo_id?: string
  consent?: boolean
  model_id?: string
}

export interface PortraitRequest {
  description?: string
  project_id?: string
  model_id?: string
}

/** Lance une génération au prix du modèle choisi ; rien n'est débité si elle échoue. */
function useLaunch<T>(path: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (request: T) => apiFetch<Job>(path, { method: 'POST', json: request }),
    onSuccess: (job) => {
      storeJob(queryClient, job)
    },
  })
}

/** Un nouveau personnage : son portrait, ou sa fiche complète avec une photo. */
export const useCreateTalent = () => useLaunch<TalentRequest>('/talents')

/** « Régénérer » : un autre portrait. */
export const useRedrawPortrait = (id: string) =>
  useLaunch<PortraitRequest>(`/talents/${id}/portrait`)

/** « Garder » : la fiche complète, à partir du portrait. */
export const useApprovePortrait = (id: string) =>
  useLaunch<{ model_id?: string }>(`/talents/${id}/portrait/approve`)

/** Abandonne un personnage dont le portrait n'a pas été gardé. */
export function useDeleteDraft(id: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: () => apiFetch(`/talents/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: [...talentsKey(workspaceId), 'list'] })
    },
  })
}
