import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { workspaceKey } from '@/features/accounts/api'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'
import { apiFetch } from '@/lib/api/client'

import { useLiveStore } from './liveStore'

export type JobStatus = 'pending' | 'running' | 'succeeded' | 'failed' | 'cancelled'

export interface Job {
  id: string
  workspace_id: string
  project_id: string | null
  kind: string
  title: string
  status: JobStatus
  model_id: string | null
  /** De 0 à 100. */
  progress: number
  progress_message: string | null
  error_code: string | null
  error_message: string | null
  attempts: number
  /** Décimaux envoyés en texte par l'API. */
  credits_estimated: string
  credits_charged: string
  media_ids: string[]
  /** Ce que le job a créé quand ce n'est pas un média (ex. le talent de talent.create). */
  result_id?: string | null
  created_at: string
  updated_at: string
  started_at: string | null
  finished_at: string | null
}

export function isActive(job: Job): boolean {
  return job.status === 'pending' || job.status === 'running'
}

const ALL = 'all'
/** Sans le direct, on redemande les jobs en cours à ce rythme. */
const FALLBACK_POLL_MS = 5000

const listsKey = (workspaceId: string) => workspaceKey(workspaceId, 'jobs')

function useWorkspaceId() {
  return useActiveWorkspaceStore((state) => state.workspaceId) ?? ''
}

/** Jobs de l'espace, ou d'un projet, tenus à jour en direct par useLiveEvents. */
export function useJobs(projectId?: string) {
  const workspaceId = useWorkspaceId()
  const live = useLiveStore((state) => state.connected)
  return useQuery({
    queryKey: [...listsKey(workspaceId), projectId ?? ALL],
    queryFn: () => apiFetch<Job[]>(projectId ? `/jobs?project_id=${projectId}` : '/jobs'),
    enabled: workspaceId !== '',
    refetchInterval: (query) =>
      !live && query.state.data?.some(isActive) ? FALLBACK_POLL_MS : false,
  })
}

/** Range un job reçu en direct dans les listes déjà chargées. */
export function storeJob(queryClient: QueryClient, job: Job) {
  for (const [key, jobs] of queryClient.getQueriesData<Job[]>({
    queryKey: listsKey(job.workspace_id),
  })) {
    const scope = key[key.length - 1]
    if (!jobs || (scope !== ALL && scope !== job.project_id)) continue
    const known = jobs.find(({ id }) => id === job.id)
    // Deux messages peuvent se croiser : le plus récent gagne.
    if (known && Date.parse(known.updated_at) > Date.parse(job.updated_at)) continue
    queryClient.setQueryData<Job[]>(
      key,
      known ? jobs.map((item) => (item.id === job.id ? job : item)) : [job, ...jobs],
    )
  }
}

export function refreshJobs(queryClient: QueryClient, workspaceId: string) {
  return queryClient.invalidateQueries({ queryKey: listsKey(workspaceId) })
}

export function useJobAction(action: 'retry' | 'cancel') {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (id: string) => apiFetch<Job>(`/jobs/${id}/${action}`, { method: 'POST' }),
    onSuccess: (job) => {
      storeJob(queryClient, job)
    },
    // L'état affiché n'était peut-être plus à jour.
    onError: () => refreshJobs(queryClient, workspaceId),
  })
}

export interface DemoJob {
  seconds: number
  fail?: 'rate_limited' | 'invalid_input'
  ffmpeg?: boolean
  /** Crédits réservés par tâche (vrais crédits de l'espace). */
  credits?: number
  /** Tâches lancées ensemble : toutes réservées, ou aucune. */
  count?: number
}

/** Tâches d'essai (route absente en production). */
export function useCreateDemoJob() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (json: DemoJob) => apiFetch<Job[]>('/jobs/demo', { method: 'POST', json }),
    onSuccess: (jobs) => {
      for (const job of jobs) storeJob(queryClient, job)
    },
  })
}
