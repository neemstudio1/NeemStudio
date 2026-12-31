import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query'

import { toast } from '@/components/ui/toastStore'
import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import type { ProjectStep, VideoQuality } from '@/features/catalog/api'
import { projectScope, refreshStoryboard } from '@/features/storyboard/api'
import { apiFetch } from '@/lib/api/client'

export type ProjectStatus =
  'draft' | 'in_progress' | 'generating' | 'ready' | 'exported' | 'archived'
export type ProjectRatio = '9:16' | '1:1' | '4:5' | '16:9'
export type StepData = Record<string, unknown>

export interface ProjectSummary {
  id: string
  name: string
  status: ProjectStatus
  studio: { id: string; name: string; image_url: string | null }
  current_step: ProjectStep
  current_step_label: string
  /** Étapes validées, de 0 à 100. */
  progress: number
  version: number
  cover_url: string | null
  created_at: string
  updated_at: string
}

export interface ProjectStepState {
  key: ProjectStep
  label: string
  description: string
  status: 'todo' | 'done'
  /** Toutes les étapes précédentes sont validées. */
  is_open: boolean
  data: StepData
  validated_at: string | null
  updated_at: string
}

export type Goal = 'conversion_cod' | 'awareness' | 'organic'

/** Cible & format (étape Produit), rangés avec le projet. */
export interface ProjectTarget {
  market?: string
  language?: string
  audience?: string
  offer?: string
  goal?: Goal
}

export interface Project extends ProjectSummary {
  ratio: ProjectRatio
  target_duration_s: number | null
  /** Résolution des plans : elle fixe leur prix. */
  video_quality: VideoQuality
  /** Faux dès que la génération des plans est lancée. */
  can_change_quality: boolean
  /** Produit présenté (étape Produit). */
  product_id: string | null
  settings: ProjectTarget
  steps: ProjectStepState[]
  /** Ce que la dernière modification a ajusté dans le storyboard. */
  notices?: string[]
}

export interface ProjectPage {
  items: ProjectSummary[]
  total: number
}

export type ProjectChanges = Partial<
  Pick<Project, 'name' | 'ratio' | 'target_duration_s' | 'video_quality' | 'product_id'>
> & { [K in keyof ProjectTarget]?: ProjectTarget[K] | null }

export const IN_PROGRESS: readonly ProjectStatus[] = ['draft', 'in_progress', 'generating', 'ready']
const PAGE_SIZE = 24

function useWorkspaceId() {
  return useActiveWorkspace()?.id ?? ''
}

const listKey = (workspaceId: string) => workspaceKey(workspaceId, 'projects')
export const projectKey = (workspaceId: string, id: string) =>
  workspaceKey(workspaceId, 'project', id)

function listPath(statuses: readonly ProjectStatus[], q: string, limit: number, offset: number) {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  for (const status of statuses) params.append('status', status)
  if (q) params.set('q', q)
  return `/projects?${params.toString()}`
}

export function useProjects(statuses: readonly ProjectStatus[], q: string) {
  const workspaceId = useWorkspaceId()
  return useInfiniteQuery({
    queryKey: [...listKey(workspaceId), 'all', statuses, q],
    queryFn: ({ pageParam }) => apiFetch<ProjectPage>(listPath(statuses, q, PAGE_SIZE, pageParam)),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((sum, page) => sum + page.items.length, 0)
      return last.items.length > 0 && loaded < last.total ? loaded : undefined
    },
    // La grille reste affichée pendant la frappe d'une recherche.
    placeholderData: keepPreviousData,
    enabled: workspaceId !== '',
  })
}

/** Les derniers projets en cours, pour « Reprendre ». */
export function useProject(id: string) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: projectKey(workspaceId, id),
    queryFn: () => apiFetch<Project>(`/projects/${id}`),
    enabled: id !== '' && workspaceId !== '',
  })
}

function refreshLists(queryClient: QueryClient, workspaceId: string) {
  // « Reprendre » couvre tous les espaces : relu lui aussi.
  void queryClient.invalidateQueries({ queryKey: myRecentKey })
  return queryClient.invalidateQueries({ queryKey: listKey(workspaceId) })
}

export function useCreateProject() {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    /** voiceId : voix choisie dans l'onglet Audio, posée sur le premier rôle. */
    mutationFn: ({ studioId, voiceId }: { studioId: string; voiceId?: string }) =>
      apiFetch<Project>('/projects', {
        method: 'POST',
        json: { studio_id: studioId, ...(voiceId ? { voice_id: voiceId } : {}) },
      }),
    onSuccess: (project) => {
      queryClient.setQueryData(projectKey(workspaceId, project.id), project)
      void refreshLists(queryClient, workspaceId)
    },
  })
}

export function useDuplicateProject() {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (id: string) => apiFetch<Project>(`/projects/${id}/duplicate`, { method: 'POST' }),
    onSuccess: () => refreshLists(queryClient, workspaceId),
  })
}

export function useDeleteProject() {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (id: string) => apiFetch<undefined>(`/projects/${id}`, { method: 'DELETE' }),
    onSuccess: (_, id) => {
      queryClient.removeQueries({ queryKey: projectKey(workspaceId, id) })
      return refreshLists(queryClient, workspaceId)
    },
  })
}

export function useUpdateProject(id: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    scope: projectScope(id),
    mutationFn: (json: ProjectChanges) =>
      apiFetch<Project>(`/projects/${id}`, { method: 'PATCH', json }),
    onSuccess: (project, changes) => {
      if (changes.video_quality) {
        // Les plans ont changé de modèle et de prix ; le storyboard a pu se rouvrir.
        for (const notice of project.notices ?? []) toast(notice)
        void refreshStoryboard(queryClient, workspaceId)
        if (project.notices?.length) {
          void queryClient.invalidateQueries({ queryKey: projectKey(workspaceId, id) })
        }
      }
      // Les étapes en mémoire peuvent être plus récentes (saisie en cours d'envoi) : on les garde.
      queryClient.setQueryData<Project>(projectKey(workspaceId, id), (old) =>
        old ? { ...project, steps: old.steps } : project,
      )
      void refreshLists(queryClient, workspaceId)
    },
  })
}

export interface VideoEstimate {
  duration_s: number
  /** Seulement les qualités proposées, avec le prix du modèle le moins cher. */
  qualities: { quality: VideoQuality; credits: number }[]
}

/** Prix de la vidéo dans chaque qualité ; ne réserve rien. */
export function useVideoEstimate(durationS: number, ratio: ProjectRatio) {
  return useQuery({
    queryKey: ['catalog', 'estimate-video', durationS, ratio],
    queryFn: () =>
      apiFetch<VideoEstimate>('/projects/estimate-video', {
        method: 'POST',
        json: { duration_s: durationS, ratio },
      }),
    staleTime: 5 * 60_000,
    // Les anciens prix restent affichés pendant le calcul des nouveaux.
    placeholderData: keepPreviousData,
  })
}

/** Valide ou rouvre une étape ; la réponse remplace le projet en mémoire. */
export function useStepAction(id: string, action: 'validate' | 'reopen') {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    scope: projectScope(id),
    mutationFn: (step: ProjectStep) =>
      apiFetch<Project>(`/projects/${id}/steps/${step}/${action}`, { method: 'POST' }),
    onSuccess: (project) => {
      // Le texte des plans suit le script, et la validation des références les fait préparer.
      void refreshStoryboard(queryClient, workspaceId)
      queryClient.setQueryData(projectKey(workspaceId, id), project)
      void refreshLists(queryClient, workspaceId)
    },
    // L'état affiché n'était peut-être plus à jour (autre onglet, autre membre).
    onError: () => queryClient.invalidateQueries({ queryKey: projectKey(workspaceId, id) }),
  })
}

/** Enregistre la saisie d'une étape dans son espace, même si l'espace actif change entre-temps. */
export function saveStep(workspaceId: string, id: string, step: ProjectStep, data: StepData) {
  return apiFetch<{ updated_at: string }>(`/projects/${id}/steps/${step}`, {
    method: 'PUT',
    json: { data },
    headers: { 'X-Workspace-Id': workspaceId },
  })
}

// ── Reprendre : projets en cours dans tous mes espaces ──────────────────────

/** Un projet en cours, avec l'espace où il se trouve. */
export interface RecentProject extends ProjectSummary {
  workspace: { id: string; name: string; kind: string }
}

export const myRecentKey = ['me', 'projects', 'recent'] as const

/** Mes projets commencés et pas finis, dans tous mes espaces, du plus récent au plus ancien. */
export function useMyRecentProjects(limit = 8) {
  return useQuery({
    queryKey: [...myRecentKey, limit],
    queryFn: () => apiFetch<RecentProject[]>(`/me/projects/recent?limit=${String(limit)}`),
  })
}
