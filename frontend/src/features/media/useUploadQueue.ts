import { useCallback, useEffect, useRef, useState } from 'react'

import { ApiError } from '@/lib/api/client'

import { uploadMedia, UploadError, type Media } from './api'
import { checkFile, type MediaKind } from './rules'

export interface UploadItem {
  key: string
  name: string
  kind: MediaKind | null
  /** Aperçu local (object URL) des images, affiché avant même la fin de l'envoi. */
  preview: string | null
  /** De 0 à 1. */
  progress: number
  state: 'queued' | 'uploading' | 'done' | 'error'
  error: string | null
  media: Media | null
}

/** Envois simultanés : au-delà, une connexion mobile se partage mal. */
const CONCURRENCY = 3

function errorMessage(error: unknown): string {
  if (error instanceof ApiError || error instanceof UploadError) return error.message
  return 'L’envoi a échoué. Réessayez.'
}

let counter = 0

/** File d'envoi : contrôle local, puis jusqu'à 3 envois en parallèle avec progression. */
export function useUploadQueue(kinds: readonly MediaKind[], onUploaded?: (media: Media) => void) {
  const [items, setItems] = useState<UploadItem[]>([])
  const files = useRef(new Map<string, { file: File; mime: string }>())
  const running = useRef(new Map<string, AbortController>())
  const previews = useRef(new Set<string>())
  const onUploadedRef = useRef(onUploaded)
  useEffect(() => {
    onUploadedRef.current = onUploaded
  }, [onUploaded])

  const update = useCallback((key: string, patch: Partial<UploadItem>) => {
    setItems((current) => current.map((item) => (item.key === key ? { ...item, ...patch } : item)))
  }, [])

  const start = useCallback(
    (item: UploadItem) => {
      const entry = files.current.get(item.key)
      if (!entry || !item.kind) return
      const controller = new AbortController()
      running.current.set(item.key, controller)
      update(item.key, { state: 'uploading' })
      uploadMedia(entry.file, {
        kind: item.kind,
        mime: entry.mime,
        signal: controller.signal,
        onProgress: (progress) => {
          update(item.key, { progress })
        },
      })
        .then((media) => {
          update(item.key, { state: 'done', progress: 1, media })
          onUploadedRef.current?.(media)
        })
        .catch((error: unknown) => {
          if (controller.signal.aborted) return
          update(item.key, { state: 'error', error: errorMessage(error) })
        })
        .finally(() => {
          running.current.delete(item.key)
          files.current.delete(item.key)
          // Libère une place : le suivant de la file démarre (voir l'effet ci-dessous).
          setItems((current) => [...current])
        })
    },
    [update],
  )

  // Démarre les fichiers en attente tant qu'il reste des places.
  useEffect(() => {
    const free = CONCURRENCY - running.current.size
    if (free <= 0) return
    items
      .filter((item) => item.state === 'queued' && !running.current.has(item.key))
      .slice(0, free)
      .forEach(start)
  }, [items, start])

  const previewOf = (file: File) => {
    const url = URL.createObjectURL(file)
    previews.current.add(url)
    return url
  }

  const add = useCallback(
    (list: Iterable<File>) => {
      const added: UploadItem[] = []
      for (const file of list) {
        counter += 1
        const key = `upload-${String(counter)}`
        const check = checkFile(file, kinds)
        const base = { key, name: file.name, progress: 0, media: null }
        if (!check.ok) {
          added.push({ ...base, kind: null, preview: null, state: 'error', error: check.message })
          continue
        }
        files.current.set(key, { file, mime: check.mime })
        added.push({
          ...base,
          kind: check.kind,
          preview: check.kind === 'image' ? previewOf(file) : null,
          state: 'queued',
          error: null,
        })
      }
      setItems((current) => [...current, ...added])
    },
    [kinds],
  )

  const remove = useCallback((key: string) => {
    running.current.get(key)?.abort()
    running.current.delete(key)
    files.current.delete(key)
    setItems((current) => {
      const item = current.find((candidate) => candidate.key === key)
      if (item?.preview) {
        URL.revokeObjectURL(item.preview)
        previews.current.delete(item.preview)
      }
      return current.filter((candidate) => candidate.key !== key)
    })
  }, [])

  // Au démontage : envois annulés, aperçus libérés.
  useEffect(() => {
    const controllers = running.current
    const urls = previews.current
    return () => {
      for (const controller of controllers.values()) controller.abort()
      for (const url of urls) URL.revokeObjectURL(url)
      urls.clear()
    }
  }, [])

  return { items, add, remove }
}
