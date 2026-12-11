import { create } from 'zustand'
import { persist } from 'zustand/middleware'

interface ActiveWorkspaceState {
  workspaceId: string | null
  setWorkspaceId: (id: string | null) => void
}

/** Espace actif, mémorisé dans le navigateur et envoyé à l'API dans X-Workspace-Id. */
export const useActiveWorkspaceStore = create<ActiveWorkspaceState>()(
  persist(
    (set) => ({
      workspaceId: null,
      setWorkspaceId: (workspaceId) => {
        set({ workspaceId })
      },
    }),
    { name: 'neem-workspace' },
  ),
)
