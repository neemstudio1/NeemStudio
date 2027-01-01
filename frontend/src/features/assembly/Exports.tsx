import { useState } from 'react'

import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Icon } from '@/components/ui/Icon'
import { Modal } from '@/components/ui/Modal'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { toast } from '@/components/ui/toastStore'
import { useMedia, type Media } from '@/features/media/api'
import { humanSize } from '@/features/media/rules'
import type { Project } from '@/features/projects/api'

import { downloadSubtitles, downloadVideo, useRender, type Montage, type Render } from './api'
import { clock } from './time'
import { useDownload, useRenderJob } from './useExport'

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })

/** Toutes les vidéos exportées de ce projet, à télécharger autant de fois qu'on veut. `except` :
 *  celle que l'écran montre déjà. */
export function Exports({
  project,
  montage,
  except,
}: {
  project: Project
  montage: Montage
  except?: string
}) {
  const renders = montage.renders.filter(({ id }) => id !== except)
  const ids = renders.flatMap(({ media_id }) => (media_id ? [media_id] : []))
  const { data: medias = [] } = useMedia(ids)
  if (renders.length === 0) return null
  return (
    <Card padding="sm" className="flex flex-col gap-2">
      <h2 className="px-1 text-sm font-semibold">Vidéos exportées</h2>
      <ul className="flex flex-col divide-y divide-(--card-line)">
        {renders.map((item) => (
          <ExportRow
            key={item.id}
            project={project}
            item={item}
            media={medias.find(({ id }) => id === item.media_id)}
          />
        ))}
      </ul>
    </Card>
  )
}

function ExportRow({
  project,
  item,
  media,
}: {
  project: Project
  item: Render
  media: Media | undefined
}) {
  const { job, waiting } = useRenderJob(item)
  const { busy, download } = useDownload()
  const { media_id, file_name } = item
  const name = file_name ?? project.name
  return (
    <li className="flex flex-wrap items-center gap-3 px-1 py-2.5">
      {waiting ? (
        <div className="min-w-0 flex-1">
          <ProgressBar
            value={job.progress}
            label={job.progress_message ?? 'En file d’attente'}
            showValue
          />
          <p className="mt-1.5 text-xs text-t3">Vous pouvez quitter la page : l’export continue.</p>
        </div>
      ) : (
        <>
          {media?.thumbnail_url ? (
            <img
              src={media.thumbnail_url}
              alt=""
              className="size-11 shrink-0 rounded-control bg-s3 object-cover object-[50%_35%]"
            />
          ) : (
            <Icon
              name={media_id ? 'film' : 'warn'}
              size={18}
              className={media_id ? 'text-t3' : 'text-err'}
            />
          )}
          <div className="min-w-0 flex-[1_1_220px]">
            <p className="flex flex-wrap items-center gap-2 text-sm">
              {item.version && <b className="font-semibold">Version {item.version}</b>}
              {DATE.format(new Date(item.created_at))}
              {item.media_id && item.current && <Badge variant="ok">À jour</Badge>}
              {item.media_id && !item.current && <Badge>Ancien montage</Badge>}
            </p>
            <p className={`text-xs ${item.media_id ? 'text-t3' : 'text-err'}`}>
              {item.media_id
                ? media
                  ? `MP4 · ${String(media.width ?? 0)} × ${String(media.height ?? 0)} · ${clock(media.duration_ms ?? 0)} · ${humanSize(media.size_bytes)}`
                  : 'MP4'
                : job.status === 'failed'
                  ? (job.error_message ?? 'L’export a échoué.')
                  : 'Ce fichier n’existe plus.'}
            </p>
          </div>
          {media_id && (
            <div className="ml-auto flex flex-wrap gap-1.5">
              {item.has_subtitles && (
                <Button
                  variant="ghost"
                  size="sm"
                  icon="type"
                  disabled={busy}
                  onClick={() => void download(() => downloadSubtitles(project.id, item.id, name))}
                >
                  Sous-titres .srt
                </Button>
              )}
              <Button
                variant={item.current ? 'primary' : 'ghost'}
                size="sm"
                icon="download"
                disabled={busy}
                onClick={() => void download(() => downloadVideo(media_id, name))}
              >
                {busy ? 'Téléchargement…' : 'Télécharger'}
              </Button>
            </div>
          )}
        </>
      )}
    </li>
  )
}

/** Récapitulatif avant l’export. `flush` enregistre d'abord les derniers réglages. */
export function ExportModal({
  project,
  montage,
  flush,
  onClose,
}: {
  project: Project
  montage: Montage
  flush: () => Promise<boolean>
  onClose: () => void
}) {
  const launch = useRender(project.id)
  const [saving, setSaving] = useState(false)
  const { settings } = montage
  const busy = saving || launch.isPending

  const onExport = async () => {
    setSaving(true)
    const saved = await flush()
    setSaving(false)
    if (!saved) {
      toast('Vos réglages n’ont pas pu être enregistrés. Réessayez.', 'err')
      return
    }
    launch.mutate(undefined, {
      onSuccess: onClose,
      onError: (error) => {
        onClose()
        toast(error.message, 'err')
      },
    })
  }

  const rows = [
    ['Fichier', `MP4 · ${montage.ratio} · ${settings.quality}`],
    ['Durée', clock(montage.duration_ms)],
    ['Sous-titres', settings.subtitles ? 'Sur la vidéo + fichier .srt' : 'Fichier .srt seulement'],
    ['Bandeau final', settings.cta ? settings.cta_text : 'Aucun'],
    ['Musique', settings.music?.title ?? 'Aucune'],
  ]
  return (
    <Modal title="Exporter la vidéo" onClose={onClose}>
      <div className="flex flex-col gap-4">
        <dl className="flex flex-col divide-y divide-(--card-line) text-sm">
          {rows.map(([label, value]) => (
            <div key={label} className="flex justify-between gap-4 py-2">
              <dt className="text-t3">{label}</dt>
              <dd className="min-w-0 text-right">{value}</dd>
            </div>
          ))}
        </dl>
        <p className="text-xs text-t3">
          L’export est gratuit. Vous pourrez télécharger la vidéo autant de fois que vous voulez.
        </p>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button icon="download" disabled={busy} onClick={() => void onExport()}>
            Exporter
          </Button>
        </div>
      </div>
    </Modal>
  )
}
