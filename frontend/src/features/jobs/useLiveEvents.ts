import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'

import { toast } from '@/components/ui/toastStore'
import { apiRequest } from '@/lib/api/client'
import { readEvents } from '@/lib/api/events'

import { workspaceKey } from '@/features/accounts/api'
import { refreshCasting } from '@/features/casting/api'
import { refreshCredits } from '@/features/credits/api'
import { refreshGeneration } from '@/features/generation/api'
import { refreshMontage } from '@/features/assembly/api'
import { refreshProducts } from '@/features/products/api'
import { refreshScripts } from '@/features/scripts/api'
import { refreshStoryboard } from '@/features/storyboard/api'
import { refreshTalents } from '@/features/talents/api'

import { isActive, refreshJobs, storeJob, type Job } from './api'
import { isShown, useLiveStore } from './liveStore'

const MIN_RETRY_MS = 1000
const MAX_RETRY_MS = 30_000

function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = window.setTimeout(resolve, ms)
    signal.addEventListener(
      'abort',
      () => {
        window.clearTimeout(timer)
        resolve()
      },
      { once: true },
    )
  })
}

/** Prévient de la fin d'un job, sauf s'il est déjà sous les yeux. */
function announce(type: string, job: Job) {
  if (isShown(job.id)) return
  if (type === 'job.succeeded') toast(`Génération terminée : ${job.title}`, 'ok')
  if (type === 'job.failed') toast(`Génération échouée : ${job.title}`, 'err')
}

/**
 * Suit en direct les jobs de l'espace et met à jour le cache. À appeler une seule fois, dans
 * AppLayout. La connexion se rétablit seule ; à chaque fois, les jobs sont relus pour rattraper ce
 * qui a pu être manqué.
 */
export function useLiveEvents(workspaceId: string | undefined) {
  const queryClient = useQueryClient()

  useEffect(() => {
    if (!workspaceId) return
    const stop = new AbortController()
    const stopped = () => stop.signal.aborted

    const listen = async () => {
      let retry = MIN_RETRY_MS
      while (!stopped()) {
        try {
          const response = await apiRequest('/events', {
            signal: stop.signal,
            headers: { Accept: 'text/event-stream', 'X-Workspace-Id': workspaceId },
          })
          await readEvents(response, ({ type, data }) => {
            if (stopped()) return
            if (type === 'ready') {
              retry = MIN_RETRY_MS
              useLiveStore.setState({ connected: true })
              void refreshJobs(queryClient, workspaceId)
              void refreshCredits(queryClient, workspaceId)
            } else if (type.startsWith('job.')) {
              const job = JSON.parse(data) as Job
              storeJob(queryClient, job)
              announce(type, job)
              // Lancé, réussi, échoué, annulé, relancé : le solde a bougé.
              if (type !== 'job.progress') void refreshCredits(queryClient, workspaceId)
              // Analyse d'un lien terminée : la fiche a été remplie (ou l'échec noté).
              if (job.kind === 'product.analyze' && !isActive(job)) {
                void refreshProducts(queryClient, workspaceId)
              }
              // Script écrit (ou échec) : versions et hooks à relire.
              if (job.kind === 'script.generate' && !isActive(job)) {
                void refreshScripts(queryClient, workspaceId)
                void refreshStoryboard(queryClient, workspaceId)
              }
              // Plans prêts (ou échec, avec des plans écrits automatiquement).
              if (job.kind === 'storyboard.breakdown' && !isActive(job)) {
                void refreshStoryboard(queryClient, workspaceId)
              }
              // Vidéo d'un plan prête (ou échec) : l'étape et l'avancement du projet à relire.
              if (job.kind === 'shot.video' && !isActive(job)) {
                void refreshGeneration(queryClient, workspaceId)
                void refreshMontage(queryClient, workspaceId)
                void queryClient.invalidateQueries({
                  queryKey: workspaceKey(workspaceId, 'project', job.project_id ?? ''),
                })
              }
              // Vidéo finale prête (ou échec) : historique des exports et étape validée.
              if (job.kind === 'render.assemble' && !isActive(job)) {
                void refreshMontage(queryClient, workspaceId)
                void queryClient.invalidateQueries({
                  queryKey: workspaceKey(workspaceId, 'project', job.project_id ?? ''),
                })
              }
              // Portrait ou fiche d'un personnage : bibliothèque et casting à relire.
              if (/^talent\./.test(job.kind) && !isActive(job)) {
                void refreshTalents(queryClient, workspaceId)
              }
              // Fiche de référence prête (produit, décor…) ou lieux proposés : l'étape Références se relit.
              if (/^refs\./.test(job.kind) && !isActive(job)) {
                void refreshCasting(queryClient, workspaceId)
              }
            } else if (type === 'credits.updated') {
              void refreshCredits(queryClient, workspaceId)
            }
          })
        } catch {
          // Coupure, API en redémarrage ou session expirée : on réessaie plus tard.
        }
        if (stopped()) return
        useLiveStore.setState({ connected: false })
        await wait(retry, stop.signal)
        retry = Math.min(retry * 2, MAX_RETRY_MS)
      }
    }
    void listen()

    return () => {
      stop.abort()
      useLiveStore.setState({ connected: false })
    }
  }, [queryClient, workspaceId])
}
