import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'
import { apiFetch } from '@/lib/api/client'

/** Rôles que l'on peut donner ; « owner » est réservé au créateur de l'espace. */
export type AssignableRole = 'admin' | 'creative' | 'media_buyer' | 'client_viewer'
export type Role = 'owner' | AssignableRole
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

export interface Member {
  user_id: string
  email: string
  display_name: string | null
  avatar_url: string | null
  role: Role
  joined_at: string
}

export interface Invitation {
  id: string
  email: string
  role: Role
  expires_at: string
  created_at: string
}

export interface SentInvitation extends Invitation {
  email_sent: boolean
}

export interface InvitationPreview {
  workspace_name: string
  inviter_name: string | null
  role: Role
}

export const meQueryKey = ['me'] as const

/** Clé de toute donnée d'un espace : changer d'espace change la clé, donc les données affichées. */
export const workspaceKey = (workspaceId: string, ...rest: string[]) =>
  ['workspace', workspaceId, ...rest] as const

export function useMe() {
  return useQuery({ queryKey: meQueryKey, queryFn: () => apiFetch<Me>('/me') })
}

/** Espace actif : celui mémorisé s'il est toujours accessible, sinon le premier. */
export function useActiveWorkspace(): WorkspaceSummary | undefined {
  const { data: me } = useMe()
  const workspaceId = useActiveWorkspaceStore((state) => state.workspaceId)
  return me?.workspaces.find(({ id }) => id === workspaceId) ?? me?.workspaces[0]
}

/** Recharge la liste des espaces, puis active celui qui vient d'être créé ou rejoint. */
function useEnterWorkspace() {
  const queryClient = useQueryClient()
  return async (workspace: WorkspaceSummary) => {
    await queryClient.invalidateQueries({ queryKey: meQueryKey })
    useActiveWorkspaceStore.getState().setWorkspaceId(workspace.id)
  }
}

export function useCreateWorkspace() {
  return useMutation({
    mutationFn: (json: { name: string; kind: 'brand' | 'agency' }) =>
      apiFetch<WorkspaceSummary>('/workspaces', { method: 'POST', json }),
    onSuccess: useEnterWorkspace(),
  })
}

/** Réservé au propriétaire. L'espace disparaît de la liste : un autre devient actif. */
export function useDeleteWorkspace(workspaceId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<undefined>(`/workspaces/${workspaceId}`, { method: 'DELETE' }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: meQueryKey })
      queryClient.removeQueries({ queryKey: workspaceKey(workspaceId) })
    },
  })
}

export function useDeleteAccount() {
  return useMutation({ mutationFn: () => apiFetch<undefined>('/me', { method: 'DELETE' }) })
}

export function useMembers(workspaceId: string) {
  return useQuery({
    queryKey: workspaceKey(workspaceId, 'members'),
    queryFn: () => apiFetch<Member[]>(`/workspaces/${workspaceId}/members`),
  })
}

export function useInvitations(workspaceId: string, enabled: boolean) {
  return useQuery({
    queryKey: workspaceKey(workspaceId, 'invitations'),
    queryFn: () => apiFetch<Invitation[]>(`/workspaces/${workspaceId}/invitations`),
    enabled,
  })
}

function useTeamMutation<Input, Output>(
  workspaceId: string,
  mutationFn: (input: Input) => Promise<Output>,
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    // Même en cas d'échec : la liste affichée n'était peut-être plus à jour.
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: workspaceKey(workspaceId) }),
        // Mon propre rôle a pu changer.
        queryClient.invalidateQueries({ queryKey: meQueryKey }),
      ]),
  })
}

export function useChangeRole(workspaceId: string) {
  return useTeamMutation(
    workspaceId,
    ({ userId, role }: { userId: string; role: AssignableRole }) =>
      apiFetch<Member>(`/workspaces/${workspaceId}/members/${userId}`, {
        method: 'PATCH',
        json: { role },
      }),
  )
}

export function useRemoveMember(workspaceId: string) {
  return useTeamMutation(workspaceId, (userId: string) =>
    apiFetch<undefined>(`/workspaces/${workspaceId}/members/${userId}`, { method: 'DELETE' }),
  )
}

export function useInvite(workspaceId: string) {
  return useTeamMutation(workspaceId, (json: { email: string; role: AssignableRole }) =>
    apiFetch<SentInvitation>(`/workspaces/${workspaceId}/invitations`, { method: 'POST', json }),
  )
}

export function useResendInvitation(workspaceId: string) {
  return useTeamMutation(workspaceId, (id: string) =>
    apiFetch<SentInvitation>(`/workspaces/${workspaceId}/invitations/${id}/resend`, {
      method: 'POST',
    }),
  )
}

export function useRevokeInvitation(workspaceId: string) {
  return useTeamMutation(workspaceId, (id: string) =>
    apiFetch<undefined>(`/workspaces/${workspaceId}/invitations/${id}`, { method: 'DELETE' }),
  )
}

export function useInvitationPreview(token: string) {
  return useQuery({
    queryKey: ['invitation', token],
    queryFn: () => apiFetch<InvitationPreview>(`/invitations/${encodeURIComponent(token)}`),
    staleTime: Infinity,
  })
}

export function useAcceptInvitation(token: string) {
  return useMutation({
    mutationFn: () =>
      apiFetch<WorkspaceSummary>(`/invitations/${encodeURIComponent(token)}/accept`, {
        method: 'POST',
      }),
    onSuccess: useEnterWorkspace(),
  })
}
