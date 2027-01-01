import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import { apiFetch } from '@/lib/api/client'

export type Mood = 'calm' | 'energetic' | 'festive' | 'emotion'

export interface Track {
  id: string
  title: string
  /** null : musique importée. */
  mood: Mood | null
  duration_ms: number
  /** Adresse d'écoute, valable 1 h. */
  url: string | null
  is_imported: boolean
}

export const MOODS: Record<Mood, string> = {
  calm: 'Calme',
  energetic: 'Énergique',
  festive: 'Festif',
  emotion: 'Émotion',
}

/** Limites du serveur (music/rules.py). */
export const TITLE_MAX = 120
export const IMPORT_MAX_S = 300

/** Les adresses d'écoute sont redemandées avant leur fin. */
const RENEW_MS = 50 * 60 * 1000

const musicKey = (workspaceId: string) => workspaceKey(workspaceId, 'music')

/** Musiques de l'espace, puis celles de NEEM. */
export function useTracks() {
  const workspaceId = useActiveWorkspace()?.id ?? ''
  return useQuery({
    queryKey: musicKey(workspaceId),
    queryFn: () => apiFetch<Track[]>('/music'),
    enabled: workspaceId !== '',
    staleTime: RENEW_MS,
    refetchInterval: RENEW_MS,
  })
}

/** Ajoute un son déjà envoyé à la bibliothèque de l'espace. */
export function useImportTrack() {
  const queryClient = useQueryClient()
  const workspaceId = useActiveWorkspace()?.id ?? ''
  return useMutation({
    mutationFn: (body: { media_id: string; title: string; rights_confirmed: boolean }) =>
      apiFetch<Track>('/music', { method: 'POST', json: body }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: musicKey(workspaceId) }),
  })
}

export function useRemoveTrack() {
  const queryClient = useQueryClient()
  const workspaceId = useActiveWorkspace()?.id ?? ''
  return useMutation({
    mutationFn: (id: string) => apiFetch<undefined>(`/music/${id}`, { method: 'DELETE' }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: musicKey(workspaceId) }),
  })
}
