import { useEffect, useState } from 'react'

import { toast } from '@/components/ui/toastStore'
import { isActive, useJobs } from '@/features/jobs/api'
import { showJob } from '@/features/jobs/liveStore'

import type { Render } from './api'

/** L'avancement d'un export, en direct. Suivi à l'écran : pas de message en plus. */
export function useRenderJob(item: Render) {
  const { data: live = [] } = useJobs()
  const job = live.find(({ id }) => id === item.job.id) ?? item.job
  useEffect(() => showJob(item.job.id), [item.job.id])
  // Fini en direct, mais la relecture de l'étape n'a pas encore donné le fichier.
  const waiting = isActive(job) || (job.status === 'succeeded' && isActive(item.job))
  return { job, waiting }
}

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
