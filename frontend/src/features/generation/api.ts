import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import type { VideoQuality } from '@/features/catalog/api'
import { refreshCredits } from '@/features/credits/api'
import type { Job } from '@/features/jobs/api'
import type { ScriptPart } from '@/features/scripts/api'
import { projectScope } from '@/features/storyboard/api'
import { apiFetch } from '@/lib/api/client'

/** outdated : le plan, sa voix ou ses fiches ont changé depuis sa vidéo. */
export type TakeState = 'ready' | 'pending' | 'running' | 'done' | 'outdated' | 'failed'

/** Une vidéo déjà faite pour un plan. */
export interface Attempt {
  id: string
  attempt: number
  model: { id: string; name: string }
  duration_s: number
  credits: number
  media_id: string
  is_selected: boolean
  outdated: boolean
  created_at: string
}

/** Un plan du storyboard et ses vidéos. */
export interface Take {
  id: string
  position: number
  title: string
  part: ScriptPart
  duration_s: number
  /** Modèle du dernier essai, sinon celui choisi au Storyboard. */
  model: { id: string; name: string }
  state: TakeState
  /** Prix d'une nouvelle vidéo avec le modèle du Storyboard, voix comprise. */
  credits: number
  /** Part de la voix ; 0 : rien à dire, ou déjà enregistrée. */
  voice_credits: number
  /** Personne ne parle à l'image : la voix sera posée au montage. */
  voice_over: boolean
  /** Ce qui empêche de lancer ce plan. */
  problem: string | null
  /** Durée à donner au plan pour que sa voix, déjà enregistrée, y tienne ; null : rien à changer. */
  needed_s: number | null
  poster_url: string | null
  job: Job | null
  /** Du plus récent au plus ancien. */
  attempts: Attempt[]
}

export interface Generation {
  quality: VideoQuality
  ratio: string
  shots: Take[]
  done: number
  /** Ce que « Lancer » enverra, et son prix total. */
  to_launch: number
  budget: number
  spent: number
}

export type GenerationAction =
  | { type: 'launch' }
  | { type: 'regenerate'; shotId: string; modelId: string; durationS?: number }
  | { type: 'select'; shotId: string; attemptId: string }

const generationsKey = (workspaceId: string) => workspaceKey(workspaceId, 'generation')

/** Vidéo prête ou ratée, storyboard changé : relit la Génération des projets affichés. */
export function refreshGeneration(queryClient: QueryClient, workspaceId: string) {
  return queryClient.invalidateQueries({ queryKey: generationsKey(workspaceId) })
}

export function useGeneration(projectId: string, enabled = true) {
  const workspaceId = useActiveWorkspace()?.id ?? ''
  return useQuery({
    queryKey: [...generationsKey(workspaceId), projectId],
    queryFn: () => apiFetch<Generation>(`/projects/${projectId}/generation`),
    enabled: enabled && workspaceId !== '',
  })
}

function send(projectId: string, action: GenerationAction): Promise<Generation> {
  switch (action.type) {
    case 'launch':
      return apiFetch(`/projects/${projectId}/generate`, { method: 'POST' })
    case 'regenerate':
      return apiFetch(`/shots/${action.shotId}/regenerate`, {
        method: 'POST',
        json: {
          model_id: action.modelId,
          ...(action.durationS ? { duration_s: action.durationS } : {}),
        },
      })
    case 'select':
      return apiFetch(`/shots/${action.shotId}/generations/${action.attemptId}/select`, {
        method: 'POST',
      })
  }
}

export function useGenerationAction(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useActiveWorkspace()?.id ?? ''
  const key = [...generationsKey(workspaceId), projectId]
  return useMutation({
    scope: projectScope(projectId),
    mutationFn: (action: GenerationAction) => send(projectId, action),
    onSuccess: (generation) => {
      queryClient.setQueryData(key, generation)
      void refreshCredits(queryClient, workspaceId)
      // Statut du projet et étape validée toute seule.
      void queryClient.invalidateQueries({
        queryKey: workspaceKey(workspaceId, 'project', projectId),
      })
    },
    onError: () => queryClient.invalidateQueries({ queryKey: key }),
  })
}
