/** Client HTTP de l'API. Toutes les erreurs suivent le format {"error": {"code", "message"}}. */

import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'
import { supabase } from '@/lib/supabase'

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  /** Données utiles à l'écran, ex. crédits manquants (402). */
  readonly details: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

interface ErrorBody {
  error?: { code?: string; message?: string; details?: unknown }
}

interface ApiOptions extends Omit<RequestInit, 'body'> {
  /** Corps de la requête, envoyé en JSON. */
  json?: unknown
}

/** Requête authentifiée, dans l'espace actif. Lève une ApiError si l'API refuse. */
export async function apiRequest(
  path: string,
  { json, ...init }: ApiOptions = {},
): Promise<Response> {
  const headers = new Headers(init.headers)
  if (!headers.has('Accept')) headers.set('Accept', 'application/json')

  const { data } = await supabase.auth.getSession()
  const token = data.session?.access_token
  if (token) headers.set('Authorization', `Bearer ${token}`)

  const { workspaceId } = useActiveWorkspaceStore.getState()
  if (workspaceId && !headers.has('X-Workspace-Id')) headers.set('X-Workspace-Id', workspaceId)

  const request: RequestInit = { ...init, headers }
  if (json !== undefined) {
    headers.set('Content-Type', 'application/json')
    request.body = JSON.stringify(json)
  }
  const response = await fetch(`/api${path}`, request)

  if (!response.ok) {
    // Session refusée par l'API : on l'oublie, et ProtectedRoute redirige vers /connexion.
    if (response.status === 401 && token) await supabase.auth.signOut({ scope: 'local' })
    const body = (await response.json().catch(() => ({}))) as ErrorBody
    throw new ApiError(
      response.status,
      body.error?.code ?? 'http_error',
      body.error?.message ?? `Erreur HTTP ${String(response.status)}`,
      body.error?.details,
    )
  }

  return response
}

export async function apiFetch<T>(path: string, options?: ApiOptions): Promise<T> {
  const response = await apiRequest(path, options)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}
