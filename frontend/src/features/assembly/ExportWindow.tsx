import { useIsMutating } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'

import { Button } from '@/components/ui/Button'
import { Icon } from '@/components/ui/Icon'
import { Modal } from '@/components/ui/Modal'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { toast } from '@/components/ui/toastStore'
import { isActive } from '@/features/jobs/api'
import { useMedia } from '@/features/media/api'
import type { Project } from '@/features/projects/api'
import { clock } from '@/lib/clock'

import {
  downloadSubtitles,
  downloadVideo,
  readyRender,
  renderKey,
  useRender,
  type Montage,
  type Render,
} from './api'
import { describe, useDownload, useRenderJob } from './useExport'

const running = (montage: Montage) => montage.renders.find(({ job }) => isActive(job))

/** L'export, du récapitulatif au téléchargement. On peut la fermer : il continue, et le bouton du
 *  bas de la page montre où il en est. `flush` enregistre d'abord les derniers réglages. */
export function ExportWindow({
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
  const launch = useRender(project.id, flush)
  const [followed, setFollowed] = useState(() => running(montage)?.id)
  const item = montage.renders.find(({ id }) => id === followed)
  const { settings } = montage

  const onExport = () => {
    launch.mutate(undefined, {
      onSuccess: (made) => {
        setFollowed((running(made) ?? readyRender(made))?.id)
      },
      onError: (error) => {
        onClose()
        toast(error.message, 'err')
      },
    })
  }

  let content: ReactNode
  if (launch.isPending) content = <Progress value={0} label="Lancement de l’export…" />
  else if (item) content = <Followed project={project} item={item} onRetry={onExport} />
  else {
    const rows = [
      ['Fichier', `MP4 · ${montage.ratio} · ${settings.quality}`],
      ['Durée', clock(montage.duration_ms)],
      [
        'Sous-titres',
        settings.subtitles ? 'Sur la vidéo + fichier .srt' : 'Fichier .srt seulement',
      ],
      ['Bandeau', settings.cta ? settings.cta_text : 'Aucun'],
      ['Musique', settings.music?.title ?? 'Aucune'],
    ]
    content = (
      <>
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
          <Button icon="download" onClick={onExport}>
            Exporter
          </Button>
        </div>
      </>
    )
  }
  return (
    <Modal title="Exporter la vidéo" onClose={onClose}>
      <div className="flex flex-col gap-4">{content}</div>
    </Modal>
  )
}

function Progress({ value, label }: { value: number; label: string }) {
  return (
    <>
      <p aria-hidden="true" className="text-4xl font-semibold tracking-tight tabular-nums">
        {Math.round(value)} %
      </p>
      <ProgressBar value={value} label={label} />
      <p className="text-xs text-t3">
        Vous pouvez fermer cette fenêtre ou quitter la page : l’export continue.
      </p>
    </>
  )
}

function Followed({
  project,
  item,
  onRetry,
}: {
  project: Project
  item: Render
  onRetry: () => void
}) {
  const { job, waiting, label } = useRenderJob(item)
  const { busy, download } = useDownload()
  const { media_id } = item
  const { data: files } = useMedia(media_id ? [media_id] : [])
  const name = item.file_name ?? project.name

  if (waiting) return <Progress value={job.progress} label={label} />
  if (!media_id)
    return (
      <>
        <p role="alert" className="flex items-center gap-2 text-sm text-err">
          <Icon name="warn" size={18} className="shrink-0" />
          {job.error_message ?? 'L’export a échoué.'}
        </p>
        <Button icon="refresh" className="self-end" onClick={onRetry}>
          Réessayer
        </Button>
      </>
    )
  return (
    <>
      <div>
        <p role="status" className="flex items-center gap-2 text-lg font-semibold">
          <Icon name="check" size={18} className="text-ok" />
          Votre vidéo est prête
        </p>
        <p className="mt-1 text-xs text-t3">{describe(files?.[0])}</p>
      </div>
      <Button
        size="lg"
        icon="download"
        disabled={busy}
        onClick={() => void download(() => downloadVideo(media_id, name))}
      >
        {busy ? 'Téléchargement…' : 'Télécharger la vidéo'}
      </Button>
      {item.has_subtitles && (
        <Button
          variant="ghost"
          icon="type"
          disabled={busy}
          onClick={() => void download(() => downloadSubtitles(project.id, item.id, name))}
        >
          Sous-titres .srt
        </Button>
      )}
    </>
  )
}

/** Le bouton du bas de la page : exporter, puis où en est l'export, puis télécharger. */
export function ExportButton({
  project,
  montage,
  canExport,
  onOpen,
}: {
  project: Project
  montage: Montage | undefined
  canExport: boolean
  onOpen: () => void
}) {
  const launching = useIsMutating({ mutationKey: renderKey(project.id) }) > 0
  const item = montage && running(montage)
  const ready = readyRender(montage)
  if (item) return <RunningButton item={item} onOpen={onOpen} />
  if (launching)
    return (
      <Button variant="ghost" disabled>
        Export en cours · 0 %
      </Button>
    )
  if (ready?.media_id)
    return (
      <DownloadButton
        mediaId={ready.media_id}
        name={ready.file_name ?? project.name}
        // « Terminer » est alors le bouton principal.
        variant={canExport ? 'ghost' : 'primary'}
      />
    )
  return canExport ? (
    <Button icon="download" disabled={!montage || montage.problem !== null} onClick={onOpen}>
      Exporter
    </Button>
  ) : null
}

function RunningButton({ item, onOpen }: { item: Render; onOpen: () => void }) {
  const { job } = useRenderJob(item)
  const done = String(Math.round(job.progress))
  return (
    <Button
      variant="ghost"
      title="Voir où en est l’export"
      className="relative overflow-hidden"
      onClick={onOpen}
    >
      <span
        aria-hidden="true"
        className="absolute inset-y-0 left-0 bg-mark/30 transition-[width] duration-300"
        style={{ width: `${done}%` }}
      />
      <span className="relative tabular-nums">{`Export en cours · ${done} %`}</span>
    </Button>
  )
}

function DownloadButton({
  mediaId,
  name,
  variant,
}: {
  mediaId: string
  name: string
  variant: 'primary' | 'ghost'
}) {
  const { busy, download } = useDownload()
  return (
    <Button
      variant={variant}
      icon="download"
      disabled={busy}
      onClick={() => void download(() => downloadVideo(mediaId, name))}
    >
      {busy ? 'Téléchargement…' : 'Télécharger la vidéo'}
    </Button>
  )
}
