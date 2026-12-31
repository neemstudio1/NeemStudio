import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import type { Job } from '@/features/jobs/api'
import { apiFetch } from '@/lib/api/client'

export type ScriptKind = 'monologue' | 'dialogue' | 'interview' | 'scenes' | 'voice' | 'voiceover'

/** Les 3 parties d'un script, dans l'ordre. */
export const PARTS = ['Hook', 'Body', 'CTA'] as const
export type ScriptPart = (typeof PARTS)[number]

/** Une réplique : qui parle, ce qu'on entend, ce qu'on voit. */
export interface Beat {
  id: string
  position: number
  key: ScriptPart
  /** Clé d'un rôle du Studio ; null : voix off. */
  speaker_role: string | null
  text: string
  direction: string | null
  /** Début estimé, en secondes (mots / 2,6). */
  start_s: number
  words: number
}

export interface Script {
  id: string
  version_no: number
  name: string
  summary: string | null
  kind: ScriptKind
  source: 'generated' | 'rewrite' | 'manual'
  is_selected: boolean
  prompt_version: string | null
  beats: Beat[]
  duration_s: number
  too_long: boolean
  hook_too_long: boolean
  updated_at: string
}

export interface ScriptStep {
  kind: ScriptKind
  kind_label: string
  target_duration_s: number
  roles: { key: string; label: string }[]
  versions: Script[]
  hooks: string[]
  /** Encadré « À savoir ». */
  notes: string[]
  job: Job | null
}

/** Réplique envoyée : sans id, c'est une nouvelle réplique. */
export interface BeatInput {
  id?: string
  key: ScriptPart
  speaker_role: string | null
  text: string
  direction: string | null
}

// ── Durée : même règle que le serveur (mots / 2,6) ──────────────────────────

export const WORDS_PER_SECOND = 2.6
export const OVER_TARGET = 1.2

export function countWords(text: string): number {
  return text.match(/[\p{L}\p{N}_’']+/gu)?.length ?? 0
}

export function durationOf(beats: { text: string }[]): number {
  return beats.reduce((total, beat) => total + countWords(beat.text), 0) / WORDS_PER_SECOND
}

export function isTooLong(seconds: number, target: number): boolean {
  return seconds > target * OVER_TARGET
}

export function selectedOf(step: ScriptStep | undefined): Script | undefined {
  return step?.versions.find((version) => version.is_selected)
}

export function speakerLabel(step: ScriptStep, role: string | null): string {
  if (role === null) return 'Voix off'
  return step.roles.find(({ key }) => key === role)?.label ?? role
}

export function toInput(beat: Beat | BeatInput): BeatInput {
  return {
    ...(beat.id ? { id: beat.id } : {}),
    key: beat.key,
    speaker_role: beat.speaker_role,
    text: beat.text,
    direction: beat.direction,
  }
}

// ── Requêtes ────────────────────────────────────────────────────────────────

function useWorkspaceId() {
  return useActiveWorkspace()?.id ?? ''
}

const scriptsKey = (workspaceId: string) => workspaceKey(workspaceId, 'scripts')
const scriptKey = (workspaceId: string, projectId: string) =>
  [...scriptsKey(workspaceId), projectId] as const

/** Génération terminée : relit l'étape Script des projets affichés. */
export function refreshScripts(queryClient: QueryClient, workspaceId: string) {
  return queryClient.invalidateQueries({ queryKey: scriptsKey(workspaceId) })
}

export function useScriptStep(projectId: string, enabled = true) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: scriptKey(workspaceId, projectId),
    queryFn: () => apiFetch<ScriptStep>(`/projects/${projectId}/script`),
    enabled: enabled && workspaceId !== '',
  })
}

export function useGenerateScript(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (json: { replace: boolean; model_id?: string | undefined }) =>
      apiFetch<Job>(`/projects/${projectId}/script/generate`, { method: 'POST', json }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: scriptKey(workspaceId, projectId) }),
  })
}

export function useUpdateScript(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  const key = scriptKey(workspaceId, projectId)
  return useMutation({
    mutationFn: ({ scriptId, beats }: { scriptId: string; beats: BeatInput[] }) =>
      apiFetch<Script>(`/projects/${projectId}/script/${scriptId}`, {
        method: 'PUT',
        json: { beats },
      }),
    onSuccess: (script) => {
      queryClient.setQueryData<ScriptStep>(
        key,
        (old) =>
          old && {
            ...old,
            versions: old.versions.map((v) => (v.id === script.id ? script : v)),
          },
      )
    },
    onError: () => queryClient.invalidateQueries({ queryKey: key }),
  })
}

export function useSelectScript(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (scriptId: string) =>
      apiFetch<ScriptStep>(`/projects/${projectId}/script/${scriptId}/select`, {
        method: 'POST',
      }),
    onSuccess: (step) => {
      queryClient.setQueryData(scriptKey(workspaceId, projectId), step)
      // Une autre version n'a pas les mêmes plans.
      void queryClient.invalidateQueries({ queryKey: workspaceKey(workspaceId, 'storyboard') })
    },
  })
}
