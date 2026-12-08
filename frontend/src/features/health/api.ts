import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'

export interface Health {
  status: 'ok'
  version: string
}

export const healthQueryKey = ['health'] as const

export function useHealth() {
  return useQuery({
    queryKey: healthQueryKey,
    queryFn: () => apiFetch<Health>('/health'),
  })
}
