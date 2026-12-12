import { useQuery } from '@tanstack/react-query'

import { workspaceKey } from '@/features/accounts/api'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'
import { apiFetch } from '@/lib/api/client'

import type { MediaKind } from './rules'

export type MediaStatus = 'uploading' | 'ready' | 'failed'

export interface Media {
  id: string
  kind: MediaKind
  status: MediaStatus
  source: 'upload' | 'generated' | 'import'
  original_name: string | null
  mime_type: string
  size_bytes: number
  width: number | null
  height: number | null
  duration_ms: number | null
  created_at: string
  /** URL signées (1 h), présentes quand le média est prêt. */
  url: string | null
  thumbnail_url: string | null
  urls_expire_at: string | null
}

interface UploadTicket {
  media: Media
  upload: { url: string; method: string; headers: Record<string, string> }
}

/** Erreur réseau ou de stockage pendant l'envoi du fichier lui-même. */
export class UploadError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'UploadError'
  }
}

/** Envoi direct au stockage (pas via l'API) avec XHR : fetch ne donne pas la progression. */
function putFile(
  target: UploadTicket['upload'],
  file: File,
  onProgress: (fraction: number) => void,
  signal?: AbortSignal,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open(target.method, target.url)
    for (const [name, value] of Object.entries(target.headers)) xhr.setRequestHeader(name, value)
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total)
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve()
      else reject(new UploadError(`Le stockage a refusé le fichier (HTTP ${String(xhr.status)}).`))
    }
    xhr.onerror = () => {
      reject(new UploadError('Connexion perdue pendant l’envoi. Réessayez.'))
    }
    xhr.onabort = () => {
      reject(new DOMException('Envoi annulé', 'AbortError'))
    }
    signal?.addEventListener('abort', () => {
      xhr.abort()
    })
    xhr.send(file)
  })
}

interface UploadOptions {
  kind: MediaKind
  mime: string
  onProgress?: (fraction: number) => void
  signal?: AbortSignal
}

/** Les trois temps : billet d'upload → envoi au stockage → vérification par l'API. */
export async function uploadMedia(
  file: File,
  { kind, mime, onProgress = () => undefined, signal }: UploadOptions,
): Promise<Media> {
  const init = signal ? { signal } : {}
  const ticket = await apiFetch<UploadTicket>('/media/upload-url', {
    method: 'POST',
    json: { kind, mime, size: file.size, filename: file.name },
    ...init,
  })
  await putFile(ticket.upload, file, onProgress, signal)
  return apiFetch<Media>(`/media/${ticket.media.id}/complete`, { method: 'POST', ...init })
}

export function deleteMedia(id: string): Promise<void> {
  return apiFetch<undefined>(`/media/${id}`, { method: 'DELETE' })
}

const MAX_IDS = 100
/** Renouvellement des URL signées 5 min avant leur expiration. */
const RENEW_BEFORE_MS = 5 * 60 * 1000
/** Miniature en préparation : on redemande vite, pendant 2 min au plus. */
const THUMBNAIL_POLL_MS = 1500
const THUMBNAIL_WAIT_MS = 2 * 60 * 1000

async function fetchMedia(ids: readonly string[]): Promise<Media[]> {
  const chunks: string[][] = []
  for (let start = 0; start < ids.length; start += MAX_IDS) {
    chunks.push(ids.slice(start, start + MAX_IDS))
  }
  const pages = await Promise.all(
    chunks.map((chunk) => apiFetch<Media[]>(`/media?ids=${chunk.join(',')}`)),
  )
  return pages.flat()
}

function waitsForThumbnail(media: Media, now: number): boolean {
  if (media.kind === 'audio' || media.status === 'failed') return false
  if (media.status === 'ready' && media.thumbnail_url) return false
  return now - Date.parse(media.created_at) < THUMBNAIL_WAIT_MS
}

/** Délai avant de redemander les médias : miniature attendue, ou URL bientôt expirées. */
export function nextRefreshIn(medias: readonly Media[], now = Date.now()): number | false {
  if (medias.some((media) => waitsForThumbnail(media, now))) return THUMBNAIL_POLL_MS
  const expiries = medias.flatMap((media) =>
    media.urls_expire_at ? [Date.parse(media.urls_expire_at)] : [],
  )
  if (expiries.length === 0) return false
  return Math.max(Math.min(...expiries) - RENEW_BEFORE_MS - now, 10_000)
}

/**
 * Médias de l'espace actif, dans l'ordre demandé. Les URL signées sont renouvelées avant leur
 * expiration ; un média d'un autre espace est simplement absent du résultat.
 */
export function useMedia(ids: readonly string[]) {
  const workspaceId = useActiveWorkspaceStore((state) => state.workspaceId)
  return useQuery({
    queryKey: workspaceKey(workspaceId ?? '', 'media', ids.join(',')),
    queryFn: () => fetchMedia(ids),
    enabled: workspaceId !== null && ids.length > 0,
    staleTime: (query) => {
      const delay = query.state.data ? nextRefreshIn(query.state.data) : false
      return delay === false ? Infinity : delay
    },
    refetchInterval: (query) => (query.state.data ? nextRefreshIn(query.state.data) : false),
    refetchIntervalInBackground: false,
  })
}
