import { useState } from 'react'

import { Icon } from '@/components/ui/Icon'
import { Skeleton } from '@/components/ui/Skeleton'

/** Visuel public du catalogue : chargement différé, squelette, repli sobre si absent. */
export function CatalogImage({
  src,
  className = '',
  zoomOnHover = false,
}: {
  src: string | null
  className?: string
  zoomOnHover?: boolean
}) {
  const [state, setState] = useState<{ src: string | null; status: 'loading' | 'ok' | 'error' }>({
    src,
    status: 'loading',
  })
  const status = state.src === src ? state.status : 'loading'
  if (!src || status === 'error')
    return (
      <div
        aria-hidden="true"
        className={`grid place-items-center bg-[linear-gradient(135deg,var(--s3),var(--s1))] text-t3 ${className}`}
      >
        <Icon name="image" size={22} />
      </div>
    )
  return (
    <div className={`relative overflow-hidden bg-s2 ${className}`}>
      {status === 'loading' && <Skeleton className="absolute inset-0 size-full rounded-none" />}
      <img
        src={src}
        alt=""
        loading="lazy"
        decoding="async"
        onLoad={() => {
          setState({ src, status: 'ok' })
        }}
        onError={() => {
          setState({ src, status: 'error' })
        }}
        className={`size-full object-cover transition-[opacity,transform] duration-500 ease-neem ${status === 'ok' ? 'opacity-100' : 'opacity-0'} ${zoomOnHover ? 'group-hover:scale-[1.045]' : ''}`}
      />
    </div>
  )
}
