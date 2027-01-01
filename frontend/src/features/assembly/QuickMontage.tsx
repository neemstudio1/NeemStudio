import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Icon } from '@/components/ui/Icon'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { toast } from '@/components/ui/toastStore'
import { useMedia } from '@/features/media/api'
import { MediaVideo } from '@/features/media/MediaVideo'
import { humanSize } from '@/features/media/rules'
import { MusicLibrary } from '@/features/music/MusicLibrary'
import type { Project } from '@/features/projects/api'

import { downloadVideo, useQuickRender, type Montage, type MontageDraft, type Render } from './api'
import { Exports } from './Exports'
import { Preview } from './Preview'
import { clock } from './time'
import { useDownload, useRenderJob } from './useExport'
import { useSoundtrack } from './useSoundtrack'

interface QuickMontageProps {
  project: Project
  montage: Montage
  draft: MontageDraft
  canWrite: boolean
  /** Enregistre d'abord la saisie en attente ; faux si c'est impossible. */
  flush: () => Promise<boolean>
  /** Passe au montage complet. */
  onEdit: () => void
  /** Retour au choix entre les deux façons. */
  onBack: () => void
}

/** Chemin rapide : choisir la musique, attendre, exporter. */
export function QuickMontage({
  project,
  montage,
  draft,
  canWrite,
  flush,
  onEdit,
  onBack,
}: QuickMontageProps) {
  const quick = useQuickRender(project.id)
  const [choosing, setChoosing] = useState(false)
  const [saving, setSaving] = useState(false)
  // L'assemblage des réglages affichés ; un fichier supprimé ne compte plus.
  const made = montage.renders.find(
    ({ current, media_id, job }) => current && (media_id !== null || job.status !== 'succeeded'),
  )

  const use = async (musicId: string | null) => {
    setSaving(true)
    const saved = await flush()
    setSaving(false)
    if (!saved) {
      toast('Vos réglages n’ont pas pu être enregistrés. Réessayez.', 'err')
      return
    }
    quick.mutate(musicId, {
      onSuccess: () => {
        setChoosing(false)
      },
      onError: (error) => {
        toast(error.message, 'err')
      },
    })
  }

  const busy = saving || quick.isPending
  return (
    <>
      {made && !choosing ? (
        <Made
          key={made.id}
          project={project}
          montage={montage}
          item={made}
          canWrite={canWrite}
          busy={busy}
          onRetry={() => void use(montage.settings.music?.id ?? null)}
          onMusic={() => {
            setChoosing(true)
          }}
          onEdit={onEdit}
        />
      ) : (
        <MusicChoice
          montage={montage}
          draft={draft}
          chosen={made ? (montage.settings.music?.id ?? null) : undefined}
          busy={busy || montage.problem !== null}
          onUse={(musicId) => void use(musicId)}
          onBack={() => {
            if (made) setChoosing(false)
            else onBack()
          }}
        />
      )}
      <Exports project={project} montage={montage} {...(made && { except: made.id })} />
    </>
  )
}

function MusicChoice({
  montage,
  draft,
  chosen,
  busy,
  onUse,
  onBack,
}: {
  montage: Montage
  draft: MontageDraft
  chosen: string | null | undefined
  busy: boolean
  onUse: (musicId: string | null) => void
  onBack: () => void
}) {
  const { settings } = montage
  const [safe, setSafe] = useState(false)
  // Le chemin rapide remet le volume automatique.
  const sound = useSoundtrack(montage, { ...draft, music_volume: null }, chosen ?? null)
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
      <Preview
        clips={montage.clips}
        ratio={montage.ratio}
        layout={montage.layout}
        medias={sound.medias}
        music={sound.music}
        onMusicError={sound.onMusicError}
        playback={sound.playback}
        subtitles={settings.subtitles ? settings.subtitle_style : null}
        cta={settings.cta ? settings.cta_text : null}
        safe={safe}
        onSafe={setSafe}
      />
      <Card className="flex flex-col gap-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 className="font-semibold">Choisissez la musique</h2>
            <p className="text-xs text-t3">Ensuite, votre vidéo se prépare toute seule.</p>
          </div>
          <Button variant="quiet" size="sm" icon="left" onClick={onBack}>
            {chosen === undefined ? 'Changer de méthode' : 'Ma vidéo'}
          </Button>
        </div>
        <MusicLibrary video={sound.listening} chosen={chosen} disabled={busy} onUse={onUse} />
      </Card>
    </div>
  )
}

function Made({
  project,
  montage,
  item,
  canWrite,
  busy,
  onRetry,
  onMusic,
  onEdit,
}: {
  project: Project
  montage: Montage
  item: Render
  canWrite: boolean
  busy: boolean
  onRetry: () => void
  onMusic: () => void
  onEdit: () => void
}) {
  const { job, waiting } = useRenderJob(item)
  const { busy: downloading, download } = useDownload()
  const { media_id } = item
  const { data: files } = useMedia(media_id ? [media_id] : [])
  const file = files?.[0]
  const music = montage.settings.music?.title ?? 'Sans musique'

  const actions = canWrite && (
    <>
      <Button variant="ghost" icon="music" disabled={busy} onClick={onMusic}>
        Changer de musique
      </Button>
      <Button variant="ghost" icon="sliders" disabled={busy || waiting} onClick={onEdit}>
        Ouvrir dans le montage
      </Button>
    </>
  )

  if (waiting)
    return (
      <Card className="mx-auto flex w-full max-w-xl flex-col gap-4">
        <h2 className="text-lg font-semibold">Votre vidéo se prépare</h2>
        <ProgressBar
          value={job.progress}
          label={job.progress_message ?? 'En file d’attente'}
          showValue
        />
        <p className="text-sm text-t3">
          {music}. Vous pouvez quitter la page : la préparation continue.
        </p>
        <div className="flex flex-wrap gap-2">{actions}</div>
      </Card>
    )

  if (!media_id)
    return (
      <Card className="mx-auto flex w-full max-w-xl flex-col gap-4">
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <Icon name="warn" size={18} className="text-err" />
          La vidéo n’a pas pu être préparée
        </h2>
        <p className="text-sm text-t2">{job.error_message ?? 'Réessayez dans un instant.'}</p>
        <div className="flex flex-wrap gap-2">
          {canWrite && (
            <Button icon="refresh" disabled={busy} onClick={onRetry}>
              Réessayer
            </Button>
          )}
          {actions}
        </div>
      </Card>
    )

  const [across = 9, down = 16] = montage.ratio.split(':').map(Number)
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
      <div className="grid place-items-center overflow-hidden rounded-card border border-(--card-line) bg-[radial-gradient(ellipse_at_50%_40%,#151515,#050505_70%)] p-3.5">
        <div
          style={{
            aspectRatio: `${String(across)} / ${String(down)}`,
            width: `min(100%, calc(min(64dvh, 640px) * ${String(across / down)}))`,
          }}
        >
          <MediaVideo media={file} label="Vidéo finale" className="size-full rounded-xl" />
        </div>
      </div>
      <Card className="flex flex-col gap-4">
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <Icon name="check" size={18} className="text-ok" />
            Vidéo prête
          </h2>
          <p className="mt-1 text-sm break-words text-t2">{music}</p>
          <p className="text-xs text-t3">
            {file
              ? `MP4 · ${String(file.width ?? 0)} × ${String(file.height ?? 0)} · ${clock(file.duration_ms ?? 0)} · ${humanSize(file.size_bytes)}`
              : 'MP4'}
          </p>
        </div>
        <div className="flex flex-col gap-2">
          <Button
            size="lg"
            icon="download"
            disabled={downloading}
            onClick={() =>
              void download(() => downloadVideo(media_id, item.file_name ?? project.name))
            }
          >
            {downloading ? 'Téléchargement…' : 'Exporter'}
          </Button>
          <p className="text-center text-xs text-t3">Export gratuit</p>
          {actions}
        </div>
      </Card>
    </div>
  )
}
