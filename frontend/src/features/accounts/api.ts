import { useQuery } from '@tanstack/react-query'

import { apiFetch } from '@/lib/api/client'

export type Role = 'admin' | 'creative' | 'media_buyer' | 'client_viewer'
export type WorkspaceKind = 'personal' | 'brand' | 'agency'

export interface WorkspaceSummary {
  id: string
  name: string
  kind: WorkspaceKind
  role: Role
}

export interface Me {
  id: string
  email: string
  display_name: string | null
  avatar_url: string | null
  is_platform_admin: boolean
  workspaces: WorkspaceSummary[]
}

export const meQueryKey = ['me'] as const

export function useMe() {
  return useQuery({ queryKey: meQueryKey, queryFn: () => apiFetch<Me>('/me') })
}
