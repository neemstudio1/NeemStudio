import { useEffect, useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Icon } from '@/components/ui/Icon'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { MusicLibrary } from '@/features/music/MusicLibrary'
import {
  useStepAction,
  type Project,
  type ProjectStepState,
  type StepData,
} from '@/features/projects/api'

import { draftOf, useMontage, type Clip, type Montage, type MontageDraft } from './api'
import { Exports } from './Exports'
import { Inspector } from './Inspector'
import { PathChoice } from './PathChoice'
import { Preview } from './Preview'
import { QuickMontage } from './QuickMontage'
import type { Selection } from './selection'
import { SIDE } from './side'
import { spanOf } from './span'
import { Timeline } from './Timeline'
import { useEdits } from './useEdits'
import { useSoundtrack } from './useSoundtrack'

interface MontageStepProps {
  project: Project
  step: ProjectStepState
  /** Réglages en cours de saisie, enregistrés tout seuls par l'étape. */
  data: StepData
  onChange: (data: StepData) => void
  /** Enregistre tout de suite ce qui reste ; faux en cas d'échec. */
  flush: () => Promise<boolean>
  canWrite: boolean
}

/** Étape « Aperçu & Export » : finir vite avec une musique, ou tout régler, puis exporter. */
export function MontageStep({ project, step, data, onChange, flush, canWrite }: MontageStepProps) {
  const { data: montage, isPending, isError } = useMontage(project, step)
  const reopen = useStepAction(project.id, 'reopen')
  if (isPending) return <Skeleton className="h-[560px] w-full rounded-card" />
  if (isError) return <p className="text-t2">Le montage n’a pas pu être chargé.</p>

  const draft = draftOf(data)
  const done = step.status === 'done'
  const choose = (path: MontageDraft['path']) => {
    onChange({ ...data, path })
  }
  const edit = async () => {
    try {
      // Une étape validée n'accepte plus de réglage.
      if (done) await reopen.mutateAsync(step.key)
      choose('editor')
    } catch (error) {
      toast(error instanceof Error ? error.message : 'Le montage n’a pas pu être ouvert.', 'err')
    }
  }

  const ready = montage.renders.some(({ current, media_id }) => current && media_id !== null)
  let screen
  if (montage.clips.length === 0) screen = <Exports project={project} montage={montage} />
  else if (draft.path === 'quick' && (canWrite || ready))
    screen = (
      <QuickMontage
        project={project}
        montage={montage}
        draft={draft}
        canWrite={canWrite}
        flush={flush}
        onEdit={() => void edit()}
        onBack={() => {
          choose(null)
        }}
      />
    )
  else if (!draft.path && canWrite && !done)
    screen = (
      <>
        <PathChoice montage={montage} draft={draft} onChoose={choose} />
        <Exports project={project} montage={montage} />
      </>
    )
  else
    screen = (
      <Editor
        project={project}
        montage={montage}
        data={data}
        onChange={onChange}
        readOnly={!canWrite || done}
      />
    )

  return (
    <div className="flex min-w-0 flex-col gap-4">
      {montage.problem && (
        <p
          role="alert"
          className="flex items-center gap-2.5 rounded-tile bg-warn/12 px-4 py-3 text-sm text-warn"
        >
          <Icon name="warn" size={16} className="shrink-0" />
          {montage.problem}
        </p>
      )}
      {screen}
    </div>
  )
}

function Editor({
  project,
  montage,
  data,
  onChange,
  readOnly,
}: {
  project: Project
  montage: Montage
  data: StepData
  onChange: (data: StepData) => void
  readOnly: boolean
}) {
  const { clips, settings } = montage
  const draft = draftOf(data)
  const [safe, setSafe] = useState(false)
  const [selection, setSelection] = useState<Selection | null>(null)
  const [changing, setChanging] = useState(false)
  const musicId = draft.music_id ?? null
  const sound = useSoundtrack(montage, draft, musicId)
  const { playback, medias } = sound
  const { starts, index } = playback
  const musicTitle =
    sound.chosen?.title ?? (settings.music?.id === musicId ? settings.music.title : null)
  const edits = useEdits(montage, draft, (changes) => {
    onChange({ ...data, ...changes })
  })
  // Sans musique, la choisir est tout ce qu'il y a à faire.
  const library = selection?.kind === 'music' && !readOnly && (changing || !musicTitle)

  const choose = (chosen: Selection | null) => {
    if (library) {
      playback.pause()
      sound.forget()
    }
    setChanging(false)
    setSelection(chosen)
  }
  /** Amène l'aperçu sur ce plan, à cet instant. */
  const show = (clip: Clip | undefined, start: number) => {
    playback.pause()
    if (clip) playback.seek((starts[clips.indexOf(clip)] ?? 0) + start)
  }
  /** Choisi dans la ligne de temps : l'aperçu le montre, sans bouger s'il est déjà à l'écran. */
  const pick = (chosen: Selection) => {
    choose(chosen)
    const shown = clips[index]
    if (!('shot' in chosen)) {
      if (chosen.kind === 'music') return
      const span = spanOf(clips, draft.cta_time)
      if (span && (playback.time < span.start || playback.time >= span.end)) {
        playback.pause()
        playback.seek(span.start)
      }
      return
    }
    const clip = clips.find(({ shot_id }) => shot_id === chosen.shot)
    if (clip !== shown)
      show(clip, chosen.kind === 'subtitles' ? (clip?.lines[0]?.start_ms ?? 0) : 0)
  }

  // Comme dans les logiciels de montage : Suppr retire l'élément choisi, Échap le lâche.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!selection || (event.target as Element).closest('input, textarea, dialog')) return
      if (event.key === 'Escape') choose(null)
      if ((event.key === 'Delete' || event.key === 'Backspace') && !readOnly)
        edits.remove(selection)
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
    }
  })

  return (
    <>
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[minmax(0,1fr)_300px] xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="flex min-w-0 flex-col gap-4">
          <Exports project={project} montage={montage} />
          <Preview
            montage={montage}
            draft={draft}
            medias={medias}
            music={sound.music}
            onMusicError={sound.onMusicError}
            playback={playback}
            safe={safe}
            onSafe={setSafe}
            selection={selection}
            onSelect={(chosen) => {
              // Un texte attrapé ne doit pas disparaître sous le doigt.
              if (chosen.kind !== 'video') playback.pause()
              choose(chosen)
            }}
            onMove={
              readOnly
                ? undefined
                : (kind, spot) => {
                    const clip = clips[index]
                    if (kind === 'cta') edits.change({ cta_place: spot })
                    else if (clip) edits.setShot(clip.shot_id, { place: spot })
                  }
            }
          />
          <Timeline
            montage={montage}
            draft={draft}
            medias={medias}
            playback={playback}
            musicName={musicTitle}
            selection={selection}
            onSelect={pick}
            onStretch={
              readOnly
                ? undefined
                : (cta_time) => {
                    edits.change({ cta_time })
                  }
            }
          />
        </div>
        <div className={`min-w-0 ${SIDE}`}>
          {library ? (
            <Card className="flex flex-col gap-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-semibold">Musique</h2>
                <Button
                  variant="quiet"
                  size="sm"
                  icon="left"
                  onClick={() => {
                    choose(musicTitle ? { kind: 'music' } : null)
                  }}
                >
                  Réglages
                </Button>
              </div>
              <MusicLibrary
                video={sound.listening}
                chosen={musicId}
                onUse={(music_id) => {
                  edits.change({ music_id })
                  choose(music_id ? { kind: 'music' } : null)
                }}
              />
            </Card>
          ) : (
            <Inspector
              // Un autre élément : champs et volumes repartent de ses valeurs.
              key={JSON.stringify(selection)}
              montage={montage}
              draft={draft}
              edits={edits}
              readOnly={readOnly}
              selection={selection}
              music={musicTitle}
              onLibrary={() => {
                setChanging(true)
              }}
              onClose={() => {
                choose(null)
              }}
              onMethod={() => {
                edits.change({ path: null })
              }}
            />
          )}
        </div>
      </div>
    </>
  )
}
