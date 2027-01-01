import { useState } from 'react'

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

import { draftOf, useMontage, type Montage, type MontageDraft } from './api'
import { Exports } from './Exports'
import { Inspector } from './Inspector'
import { PathChoice } from './PathChoice'
import { Preview } from './Preview'
import { QuickMontage } from './QuickMontage'
import { Timeline } from './Timeline'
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
  const { clips, settings, layout, ratio } = montage
  const draft = draftOf(data)
  const [safe, setSafe] = useState(false)
  const [library, setLibrary] = useState(false)
  const musicId = draft.music_id ?? null
  const sound = useSoundtrack(montage, draft, musicId)
  const { playback, medias } = sound
  const musicTitle =
    sound.chosen?.title ?? (settings.music?.id === musicId ? settings.music.title : null)

  const change = (changes: Partial<MontageDraft>) => {
    onChange({ ...data, ...changes })
  }
  const closeLibrary = () => {
    playback.pause()
    sound.forget()
    setLibrary(false)
  }
  const subtitles = draft.subtitles ?? settings.subtitles
  const cta = (draft.cta_text ?? '').trim() || settings.default_cta

  return (
    <>
      <Exports project={project} montage={montage} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="flex min-w-0 flex-col gap-4">
          <Preview
            clips={clips}
            ratio={ratio}
            layout={layout}
            medias={medias}
            music={sound.music}
            onMusicError={sound.onMusicError}
            playback={playback}
            subtitles={subtitles ? (draft.subtitle_style ?? settings.subtitle_style) : null}
            cta={(draft.cta ?? settings.cta) ? cta : null}
            safe={safe}
            onSafe={setSafe}
          />
          <Timeline
            clips={clips}
            medias={medias}
            playback={playback}
            subtitles={subtitles}
            musicName={musicTitle}
          />
        </div>
        <div className="flex min-w-0 flex-col gap-2">
          {library ? (
            <Card className="flex flex-col gap-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-semibold">Musique</h2>
                <Button variant="quiet" size="sm" icon="left" onClick={closeLibrary}>
                  Réglages
                </Button>
              </div>
              <MusicLibrary
                video={sound.listening}
                chosen={musicId}
                onUse={(music_id) => {
                  change({ music_id })
                  closeLibrary()
                }}
              />
            </Card>
          ) : (
            <Inspector
              montage={montage}
              draft={draft}
              change={change}
              clip={clips[playback.index]}
              index={playback.index}
              onLine={(start) => {
                playback.pause()
                playback.seek((playback.starts[playback.index] ?? 0) + start)
              }}
              music={musicTitle}
              onLibrary={() => {
                setLibrary(true)
              }}
              readOnly={readOnly}
            />
          )}
          {!readOnly && !library && (
            <Button
              variant="quiet"
              size="sm"
              icon="left"
              className="self-start"
              onClick={() => {
                change({ path: null })
              }}
            >
              Changer de méthode
            </Button>
          )}
        </div>
      </div>
    </>
  )
}
