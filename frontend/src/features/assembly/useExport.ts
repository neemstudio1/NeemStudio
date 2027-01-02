import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { toast } from '@/components/ui/toastStore'
import { isActive, useJobs } from '@/features/jobs/api'
import { showJob, useLiveStore } from '@/features/jobs/liveStore'
import type { Media } from '@/features/media/api'
import { humanSize } from '@/features/media/rules'
import { clock } from '@/lib/clock'

import { refreshMontage, type Render } from './api'

/** L'avancement d'un export, en direct. Suivi à l'écran : pas de message en plus. */
export function useRenderJob(item: Render) {
  const { data: jobs = [] } = useJobs()
  const live = jobs.find(({ id }) => id === item.job.id)
  // La fin annoncée en direct a pu se perdre : le plus récent des deux gagne.
  const job =
    live && Date.parse(live.updated_at) > Date.parse(item.job.updated_at) ? live : item.job
  useEffect(() => showJob(item.job.id), [item.job.id])
  // Fini en direct, mais la relecture de l'étape n'a pas encore donné le fichier.
  const made = job.status === 'succeeded' && isActive(item.job)
  const queryClient = useQueryClient()
  const connected = useLiveStore((state) => state.connected)
  // Direct coupé : personne d'autre ne relit l'étape.
  useEffect(() => {
    if (made && !connected) void refreshMontage(queryClient, job.workspace_id)
  }, [made, connected, queryClient, job.workspace_id])
  const label = made
    ? 'Presque prêt…'
    : job.status === 'pending'
      ? 'En file d’attente'
      : (job.progress_message ?? 'Préparation des vidéos…')
  return { job, waiting: isActive(job) || made, label }
}

/** « MP4 · 720 × 1280 · 0:20 · 4,8 Mo » */
export const describe = (file: Media | undefined) =>
  file
    ? `MP4 · ${String(file.width ?? 0)} × ${String(file.height ?? 0)} · ${clock(file.duration_ms ?? 0)} · ${humanSize(file.size_bytes)}`
    : 'MP4'

/** Télécharge un fichier à la fois ; un échec se dit. */
export function useDownload() {
  const [busy, setBusy] = useState(false)
  const download = async (file: () => Promise<void>) => {
    setBusy(true)
    try {
      await file()
    } catch (error) {
      toast(error instanceof Error ? error.message : 'Le téléchargement a échoué.', 'err')
    } finally {
      setBusy(false)
    }
  }
  return { busy, download }
}
