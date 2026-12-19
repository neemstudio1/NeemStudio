import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'

import { toast } from '@/components/ui/toastStore'

import { projectKey, saveStep, type Project, type ProjectStepState, type StepData } from './api'

export const AUTOSAVE_MS = 800

export type SaveStatus = 'idle' | 'dirty' | 'saving' | 'saved' | 'error'

/**
 * Saisie d'une étape, enregistrée toute seule 800 ms après la dernière frappe.
 *
 * Les envois se suivent (jamais deux à la fois) ; quitter l'étape envoie ce qui reste.
 * À monter avec une key propre au projet et à l'étape.
 */
export function useStepDraft(workspaceId: string, projectId: string, step: ProjectStepState) {
  const queryClient = useQueryClient()
  const stepKey = step.key
  const [draft, setDraft] = useState({ data: step.data, base: step.updated_at })
  const [status, setStatus] = useState<SaveStatus>('idle')

  const pending = useRef<StepData | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const queue = useRef<Promise<boolean>>(Promise.resolve(true))
  const mounted = useRef(false)

  // Version plus récente venue du serveur, et rien à enregistrer ici : on l'affiche.
  if ((status === 'idle' || status === 'saved') && step.updated_at !== draft.base)
    setDraft({ data: step.data, base: step.updated_at })

  // Relu après chaque envoi : on a pu taper entre-temps.
  const hasPending = useCallback(() => pending.current !== null, [])

  const patchCache = useCallback(
    (changes: Partial<ProjectStepState>) => {
      queryClient.setQueryData<Project>(
        projectKey(workspaceId, projectId),
        (old) =>
          old && {
            ...old,
            steps: old.steps.map((s) => (s.key === stepKey ? { ...s, ...changes } : s)),
          },
      )
    },
    [queryClient, workspaceId, projectId, stepKey],
  )

  /** Enregistre tout de suite ce qui reste ; faux si l'enregistrement a échoué. */
  const flush = useCallback((): Promise<boolean> => {
    clearTimeout(timer.current)
    queue.current = queue.current.then(async () => {
      const data = pending.current
      if (!data) return true
      pending.current = null
      setStatus('saving')
      // Avant l'envoi : revenir aussitôt sur l'étape doit montrer la dernière saisie.
      patchCache({ data })
      try {
        const saved = await saveStep(workspaceId, projectId, stepKey, data)
        patchCache({ updated_at: saved.updated_at })
        setStatus(hasPending() ? 'dirty' : 'saved')
        return true
      } catch (error) {
        // Une frappe plus récente remplace celle qui a échoué.
        pending.current ??= data
        setStatus('error')
        if (!mounted.current)
          toast(
            `Dernière saisie non enregistrée : ${error instanceof Error ? error.message : 'erreur'}`,
            'err',
          )
        return false
      }
    })
    return queue.current
  }, [patchCache, hasPending, workspaceId, projectId, stepKey])

  const change = useCallback(
    (data: StepData) => {
      setDraft((old) => ({ ...old, data }))
      pending.current = data
      setStatus('dirty')
      clearTimeout(timer.current)
      timer.current = setTimeout(() => void flush(), AUTOSAVE_MS)
    },
    [flush],
  )

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      void flush()
    }
  }, [flush])

  // Fermer l'onglet avec une saisie non enregistrée : le navigateur demande confirmation.
  const unsaved = status === 'dirty' || status === 'saving' || status === 'error'
  useEffect(() => {
    if (!unsaved) return
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => {
      window.removeEventListener('beforeunload', warn)
    }
  }, [unsaved])

  return { data: draft.data, change, flush, status }
}
