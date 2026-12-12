import { useEffect, useRef, useState } from 'react'

import { Skeleton } from '@/components/ui/Skeleton'

import type { Media } from './api'
import { useDataSaverStore } from './dataSaver'
import { MediaFailed, MediaFrame } from './MediaFrame'
import { useRenewOnError } from './useRenewOnError'

/** Vrai dès que l'élément approche de l'écran (une seule fois). */
function useNearViewport<T extends Element>() {
  const ref = useRef<T>(null)
  const [near, setNear] = useState(() => typeof IntersectionObserver === 'undefined')
  useEffect(() => {
    const element = ref.current
    if (near || !element) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) setNear(true)
      },
      { rootMargin: '200px' },
    )
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [near])
  return [ref, near] as const
}

interface MediaVideoProps {
  media: Media | undefined
  /** Description pour les lecteurs d'écran. */
  label: string
  className?: string
  controls?: boolean
}

/**
 * Vidéo d'un média : rien n'est téléchargé avant qu'elle approche de l'écran ; en économie de
 * données, seule l'affiche (miniature) l'est, la vidéo attend qu'on lance la lecture.
 */
export function MediaVideo({
  media,
  label,
  className = 'aspect-video w-full rounded-tile',
  controls = true,
}: MediaVideoProps) {
  const dataSaver = useDataSaverStore((state) => state.enabled)
  const [frameRef, near] = useNearViewport<HTMLDivElement>()
  const [readySrc, setReadySrc] = useState<string | null>(null)
  const [failedSrc, setFailedSrc] = useState<string | null>(null)
  const src = media?.url ?? null
  const renew = useRenewOnError(src)

  if (media?.status === 'failed') {
    return (
      <MediaFrame className={className}>
        <MediaFailed label="Vidéo illisible" />
      </MediaFrame>
    )
  }
  const shown = src !== null && near && failedSrc !== src
  const poster = media?.thumbnail_url ?? undefined
  return (
    <div ref={frameRef} className={`relative overflow-hidden bg-s2 ${className}`}>
      {(!shown || (readySrc !== src && !poster)) && (
        <Skeleton className="absolute inset-0 size-full rounded-none" />
      )}
      {shown && (
        <video
          src={src}
          poster={poster}
          aria-label={label}
          controls={controls}
          playsInline
          preload={dataSaver ? 'none' : 'metadata'}
          onLoadedMetadata={() => {
            setReadySrc(src)
          }}
          onError={() => {
            setFailedSrc(src)
            renew()
          }}
          className="relative size-full bg-black object-contain"
        />
      )}
    </div>
  )
}
