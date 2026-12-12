import { useQueryClient } from '@tanstack/react-query'
import { useRef } from 'react'

import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

/** URL signée refusée (expirée) : on redemande les médias, une fois par URL. */
export function useRenewOnError(src: string | null) {
  const queryClient = useQueryClient()
  const workspaceId = useActiveWorkspaceStore((state) => state.workspaceId)
  const renewed = useRef<string | null>(null)
  return () => {
    if (!src || renewed.current === src) return
    renewed.current = src
    void queryClient.invalidateQueries({ queryKey: ['workspace', workspaceId, 'media'] })
  }
}
