import { create } from 'zustand'

/** État du direct. Sans lui, useJobs relit l'API régulièrement. */
export const useLiveStore = create<{ connected: boolean }>(() => ({ connected: false }))

/** Jobs affichés en ce moment par un <JobRow>, avec leur nombre d'affichages. */
const shown = new Map<string, number>()

export function showJob(id: string): () => void {
  shown.set(id, (shown.get(id) ?? 0) + 1)
  return () => {
    const left = (shown.get(id) ?? 1) - 1
    if (left > 0) shown.set(id, left)
    else shown.delete(id)
  }
}

export function isShown(id: string): boolean {
  return shown.has(id)
}
