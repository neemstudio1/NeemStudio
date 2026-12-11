import { useState } from 'react'

interface AvatarProps {
  name: string
  url: string | null
}

/** Photo de profil, ou initiale si elle est absente ou ne se charge pas. */
export function Avatar({ name, url }: AvatarProps) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null)
  if (url && url !== failedUrl) {
    return (
      <img
        src={url}
        alt=""
        // Google refuse parfois ses avatars quand un referrer est envoyé.
        referrerPolicy="no-referrer"
        onError={() => {
          setFailedUrl(url)
        }}
        className="size-9 shrink-0 rounded-full object-cover"
      />
    )
  }
  return (
    <span
      aria-hidden="true"
      className="flex size-9 shrink-0 items-center justify-center rounded-full bg-panel-3 text-sm font-semibold text-ink"
    >
      {(name.trim().charAt(0) || '?').toUpperCase()}
    </span>
  )
}
