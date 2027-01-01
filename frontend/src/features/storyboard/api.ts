import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import type { VideoQuality } from '@/features/catalog/api'
import type { Job } from '@/features/jobs/api'
import { refreshScripts, type ScriptPart } from '@/features/scripts/api'
import { apiFetch } from '@/lib/api/client'

export type CameraAngle = 'high' | 'low' | 'travelling' | 'eye_level'

export interface Shot {
  id: string
  position: number
  title: string
  /** Partie du script à laquelle le plan appartient. */
  part: ScriptPart
  /** Nom de celui qui parle ; null : voix off. */
  speaker: string | null
  text: string
  duration_s: number
  /** Secondes nécessaires pour dire le texte. */
  needed_s: number
  camera: string
  angle: CameraAngle
  /** Clés des rôles à l'image. */
  characters: string[]
  shows_product: boolean
  /** Déroulé de la vidéo, seconde par seconde (« 0 à 4 s : … »), sans les paroles. */
  prompt: string
  /** Faux : écrit par l'application. */
  is_custom_prompt: boolean
  /** Tout ce que recevra le modèle vidéo : références, décor, tenue, déroulé, paroles… */
  full_prompt: string
  /** Voix choisie au Casting ; null : aucune. */
  voice: string | null
  /** Plus long que ce que son modèle fait en une fois : à changer avant d'approuver. */
  too_long: boolean
  model: { id: string; name: string; is_available: boolean }
  credits: number
  approved: boolean
}

/** Fiche approuvée à l'étape Références. */
export interface Sheet {
  kind: 'character' | 'product' | 'scale' | 'set'
  label: string
  role: string | null
  url: string | null
  thumbnail_url: string | null
}

export interface Estimate {
  video: number
  voice: number
  lipsync: number
  assembly: number
  total: number
}

export interface Storyboard {
  shots: Shot[]
  duration_s: number
  approved: number
  quality: VideoQuality
  roles: { key: string; label: string }[]
  has_product: boolean
  /** Le décor de la vidéo, le même pour tous les plans. */
  setting: string | null
  sheets: Sheet[]
  estimate: Estimate
  breakdown: {
    /** La version choisie du script n'a pas encore de plans. */
    needed: boolean
    /** Valider l'étape d'avant lance (et débite) la préparation des plans. */
    on_validate: boolean
    /** Nombre de vidéos que donnera la préparation. */
    videos: number
    /** Personnage, produit ou décor changés depuis : les plans sont peut-être à refaire. */
    outdated: boolean
    credits: number
    model: string
    job: Job | null
  }
  /** Ce que la dernière demande a ajusté (modèle remplacé, durée arrondie…). */
  notices: string[]
}

export type ShotChanges = Partial<
  Pick<
    Shot,
    'title' | 'text' | 'duration_s' | 'camera' | 'angle' | 'characters' | 'shows_product'
  > & { model_id: string; prompt: string | null }
>

/** Une demande sur le storyboard ; la réponse est toujours le storyboard entier. */
export type BoardAction =
  | { type: 'update'; shotId: string; changes: ShotChanges }
  | { type: 'delete' | 'approve'; shotId: string }
  | { type: 'insert'; after: number }
  | { type: 'reorder'; ids: string[] }
  | { type: 'model'; modelId: string }
  | { type: 'approve-all' }

function useWorkspaceId() {
  return useActiveWorkspace()?.id ?? ''
}

const boardsKey = (workspaceId: string) => workspaceKey(workspaceId, 'storyboard')

/** Plans prêts, script ou qualité changés : relit le storyboard des projets affichés. */
export function refreshStoryboard(queryClient: QueryClient, workspaceId: string) {
  // Les vidéos d'un plan modifié ne sont plus à jour.
  void queryClient.invalidateQueries({ queryKey: workspaceKey(workspaceId, 'generation') })
  return queryClient.invalidateQueries({ queryKey: boardsKey(workspaceId) })
}

export function useStoryboard(projectId: string, enabled = true) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: [...boardsKey(workspaceId), projectId],
    queryFn: () => apiFetch<Storyboard>(`/projects/${projectId}/shots`),
    enabled: enabled && workspaceId !== '',
  })
}

function send(projectId: string, action: BoardAction): Promise<Storyboard> {
  const shots = `/projects/${projectId}/shots`
  switch (action.type) {
    case 'update':
      return apiFetch(`/shots/${action.shotId}`, { method: 'PATCH', json: action.changes })
    case 'delete':
      return apiFetch(`/shots/${action.shotId}`, { method: 'DELETE' })
    case 'approve':
      return apiFetch(`/shots/${action.shotId}/approve`, { method: 'POST' })
    case 'insert':
      return apiFetch(shots, { method: 'POST', json: { after_position: action.after } })
    case 'reorder':
      return apiFetch(`${shots}/reorder`, { method: 'POST', json: { ids: action.ids } })
    case 'model':
      return apiFetch(`${shots}/model`, { method: 'POST', json: { model_id: action.modelId } })
    case 'approve-all':
      return apiFetch(`${shots}/approve-all`, { method: 'POST' })
  }
}

/** Demandes d'un même projet : l'une après l'autre. Quitter un champ puis cliquer sur
 *  « Approuver » enregistre donc d'abord le champ. */
export const projectScope = (projectId: string) => ({ id: `project-${projectId}` })

export function useBoardAction(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  const key = [...boardsKey(workspaceId), projectId]
  return useMutation({
    scope: projectScope(projectId),
    mutationFn: (action: BoardAction) => send(projectId, action),
    onMutate: (action) => {
      if (action.type !== 'reorder') return
      // Le plan reste là où on l'a posé pendant l'enregistrement.
      queryClient.setQueryData<Storyboard>(key, (old) => {
        if (!old) return old
        const rank = new Map(action.ids.map((id, index) => [id, index]))
        const shots = [...old.shots].sort((a, b) => (rank.get(a.id) ?? 0) - (rank.get(b.id) ?? 0))
        return { ...old, shots: shots.map((shot, position) => ({ ...shot, position })) }
      })
    },
    onSuccess: (board) => {
      queryClient.setQueryData(key, board)
      // Les plans portent le texte du script.
      void refreshScripts(queryClient, workspaceId)
    },
    onError: () => queryClient.invalidateQueries({ queryKey: key }),
  })
}

export function useStartBreakdown(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (replace: boolean) =>
      apiFetch<Job>(`/projects/${projectId}/shots/breakdown`, {
        method: 'POST',
        json: { replace },
      }),
    onSettled: () => refreshStoryboard(queryClient, workspaceId),
  })
}
