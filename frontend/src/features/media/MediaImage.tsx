import { useState } from 'react'

import { Skeleton } from '@/components/ui/Skeleton'

import type { Media } from './api'
import { useDataSaverStore } from './dataSaver'
import { MediaFailed, MediaFrame } from './MediaFrame'
import { useRenewOnError } from './useRenewOnError'

interface MediaImageProps {
  media: Media | undefined
  alt: string
  /** « thumb » : toujours la miniature 480 px. « full » : l'original, sauf en économie de données. */
  variant?: 'thumb' | 'full'
  /** Taille et forme du cadre (le cadre garde sa place pendant le chargement). */
  className?: string
  fit?: 'cover' | 'contain'
}

/** Image d'un média : chargement différé, squelette jusqu'à l'affichage, URL renouvelée. */
export function MediaImage({
  media,
  alt,
  variant = 'full',
  className = 'aspect-square w-full rounded-tile',
  fit = 'cover',
}: MediaImageProps) {
  const dataSaver = useDataSaverStore((state) => state.enabled)
  const preferThumb = variant === 'thumb' || dataSaver
  const src = media ? (preferThumb ? (media.thumbnail_url ?? media.url) : media.url) : null
  const [loadedSrc, setLoadedSrc] = useState<string | null>(null)
  const [failedSrc, setFailedSrc] = useState<string | null>(null)
  const renew = useRenewOnError(src)

  if (media?.status === 'failed') {
    return (
      <MediaFrame className={className}>
        <MediaFailed />
      </MediaFrame>
    )
  }
  return (
    <MediaFrame className={className}>
      {(!src || loadedSrc !== src) && (
        <Skeleton className="absolute inset-0 size-full rounded-none" />
      )}
      {src && failedSrc !== src && (
        <img
          src={src}
          alt={alt}
          loading="lazy"
          decoding="async"
          width={media?.width ?? undefined}
          height={media?.height ?? undefined}
          onLoad={() => {
            setLoadedSrc(src)
          }}
          onError={() => {
            setFailedSrc(src)
            renew()
          }}
          className={`relative size-full transition-opacity duration-300 ${fit === 'cover' ? 'object-cover' : 'object-contain'} ${loadedSrc === src ? 'opacity-100' : 'opacity-0'}`}
        />
      )}
    </MediaFrame>
  )
}
