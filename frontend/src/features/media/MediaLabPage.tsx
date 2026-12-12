import { useEffect, useState } from 'react'

import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Card } from '@/components/ui/Card'

import { useMedia, type Media } from './api'
import { useDataSaverStore } from './dataSaver'
import { MediaDropzone } from './MediaDropzone'
import { MediaImage } from './MediaImage'
import { MediaVideo } from './MediaVideo'
import { humanSize } from './rules'

function describe(media: Media): string {
  const parts = [humanSize(media.size_bytes)]
  if (media.width && media.height) parts.push(`${String(media.width)}×${String(media.height)}`)
  if (media.duration_ms) parts.push(`${(media.duration_ms / 1000).toFixed(1).replace('.', ',')} s`)
  return parts.join(' · ')
}

/** Banc d'essai des médias (développement uniquement) : envoi réel dans l'espace actif. */
export default function MediaLabPage() {
  const [ids, setIds] = useState<string[]>([])
  const { data: medias = [], isFetching } = useMedia(ids)
  const dataSaver = useDataSaverStore((state) => state.enabled)

  useEffect(() => {
    document.title = 'Médias (essai) · NEEM STUDIO'
  }, [])

  return (
    <div className="mx-auto flex w-full max-w-[1120px] flex-col gap-8">
      <PageHeader title="Médias" eyebrow="Banc d’essai · développement" />
      <MediaDropzone
        kinds={['image', 'video', 'audio']}
        onUploaded={(media) => {
          setIds((current) => [...current, media.id])
        }}
      />
      {ids.length > 0 && (
        <Card className="flex flex-col gap-4">
          <div className="flex items-center gap-2 text-sm text-t2">
            <b className="text-t1">Relus depuis l’API</b>
            {dataSaver && <Badge variant="neutral">Économie de données</Badge>}
            {isFetching && <span className="text-xs text-t3">actualisation…</span>}
          </div>
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(180px,1fr))] gap-3">
            {medias.map((media) => (
              <li key={media.id} className="flex flex-col gap-1.5">
                {media.kind === 'image' && (
                  <MediaImage media={media} alt={media.original_name ?? 'Image'} variant="thumb" />
                )}
                {media.kind === 'video' && (
                  <MediaVideo
                    media={media}
                    label={media.original_name ?? 'Vidéo'}
                    className="aspect-square w-full rounded-tile"
                  />
                )}
                {media.kind === 'audio' && media.url && (
                  <audio
                    src={media.url}
                    controls
                    preload={dataSaver ? 'none' : 'metadata'}
                    className="w-full"
                  />
                )}
                <span className="truncate text-xs text-t1">{media.original_name}</span>
                <span className="font-mono text-[11px] text-t3">
                  {describe(media)}
                  {media.kind !== 'audio' && !media.thumbnail_url && ' · miniature en cours'}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  )
}
