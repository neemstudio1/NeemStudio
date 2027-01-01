import { useEffect, useRef, useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Modal } from '@/components/ui/Modal'
import { Notice } from '@/components/ui/Notice'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { Select } from '@/components/ui/Select'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { costLabel } from '@/features/catalog/labels'
import { ModelPicker } from '@/features/catalog/ModelPicker'
import { handleInsufficientCredits } from '@/features/credits/insufficient'
import { isActive, useJobs, type Job } from '@/features/jobs/api'
import { useUpdateProject, useVideoEstimate, type Project } from '@/features/projects/api'
import { qualityLabel } from '@/features/projects/quality'

import {
  useBoardAction,
  useStartBreakdown,
  useStoryboard,
  type BoardAction,
  type Storyboard,
} from './api'
import { ShotAssistant } from './ShotAssistant'
import { ShotFilm } from './ShotFilm'
import { ShotStage } from './ShotStage'
import { useVideoModels } from './useVideoModels'

function fail(error: Error) {
  if (!handleInsufficientCredits(error)) toast(error.message, 'err')
}

/** Dernière préparation des plans, tenue à jour en direct. */
function useBreakdownJob(board: Storyboard | undefined): Job | null {
  const { data: live = [] } = useJobs()
  const last = board?.breakdown.job
  return last ? (live.find(({ id }) => id === last.id) ?? last) : null
}

/** Étape « Storyboard » : une vidéo par partie du script, à vérifier et approuver avant la génération. */
export function StoryboardStep({ project, readOnly }: { project: Project; readOnly: boolean }) {
  const { data: board, isPending, isError } = useStoryboard(project.id)
  const job = useBreakdownJob(board)

  if (isPending) return <Skeleton className="h-[560px] w-full rounded-card" />
  if (isError) return <p className="text-t2">Le storyboard n’a pas pu être chargé.</p>
  if (job && isActive(job)) {
    return (
      <Card className="flex min-h-64 flex-col justify-center gap-4">
        <h2 className="font-semibold">L’IA prépare vos vidéos</h2>
        <ProgressBar
          value={job.progress}
          label={job.progress_message ?? 'Préparation des vidéos…'}
        />
        <p className="text-sm text-t3">Quelques secondes suffisent. Vous pouvez quitter la page.</p>
      </Card>
    )
  }
  if (board.shots.length === 0) {
    return <NoShots project={project} board={board} job={job} readOnly={readOnly} />
  }
  return <Shots project={project} board={board} job={job} readOnly={readOnly} />
}

/** Projet arrivé ici sans plans : leur préparation se lance toute seule, une fois. */
function NoShots({
  project,
  board,
  job,
  readOnly,
}: {
  project: Project
  board: Storyboard
  job: Job | null
  readOnly: boolean
}) {
  const start = useStartBreakdown(project.id)
  const started = useRef(false)
  const auto = !readOnly && board.breakdown.needed && job === null
  const { mutate } = start

  useEffect(() => {
    if (!auto || started.current) return
    started.current = true
    mutate(false, { onError: fail })
  }, [auto, mutate])

  return (
    <Card className="flex min-h-64 flex-col items-start justify-center gap-3">
      <h2 className="font-semibold">Pas encore de plans</h2>
      <p className="text-sm text-t2">
        L’IA prépare une vidéo par partie du script (Hook, Body et CTA) d’après vos références :
        gestes, caméra et durée.
      </p>
      {job?.status === 'failed' && (
        <Notice tone="error">{job.error_message ?? 'La préparation des plans a échoué.'}</Notice>
      )}
      {!readOnly && (
        <Button
          icon="spark"
          disabled={start.isPending}
          onClick={() => {
            mutate(false, { onError: fail })
          }}
        >
          Préparer les plans · {costLabel(board.breakdown.credits)}
        </Button>
      )}
    </Card>
  )
}

/** Les flèches gauche et droite changent de plan, sauf quand elles servent déjà à autre chose. */
function usesArrows(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLElement &&
    target.closest('input, textarea, select, dialog, [role="menu"], [aria-pressed="true"]') !== null
  )
}

function Shots({
  project,
  board,
  job,
  readOnly,
}: {
  project: Project
  board: Storyboard
  job: Job | null
  readOnly: boolean
}) {
  const { shots } = board
  const [selected, setSelected] = useState(shots[0]?.id ?? '')
  const action = useBoardAction(project.id)
  const found = shots.findIndex(({ id }) => id === selected)
  const [last, setLast] = useState(0)
  if (found >= 0 && found !== last) setLast(found)
  // Le plan choisi vient d'être supprimé : celui qui a pris sa place.
  const index = found >= 0 ? found : Math.min(last, shots.length - 1)
  const shot = shots[index]

  const run = (request: BoardAction, onDone?: (board: Storyboard) => void) => {
    action.mutate(request, {
      onSuccess: (next) => {
        for (const notice of next.notices) toast(notice)
        onDone?.(next)
      },
      onError: fail,
    })
  }
  const move = (step: -1 | 1) => {
    const next = shots[index + step]
    if (next) setSelected(next.id)
  }

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
      if (event.defaultPrevented || usesArrows(event.target)) return
      const step = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : 0
      const next = step === 0 ? undefined : shots[index + step]
      if (!next) return
      event.preventDefault()
      setSelected(next.id)
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
    }
  }, [shots, index])

  if (!shot) return null
  const shared = {
    board,
    shot,
    ratio: project.ratio,
    readOnly,
    update: (changes: Extract<BoardAction, { type: 'update' }>['changes']) => {
      run({ type: 'update', shotId: shot.id, changes })
    },
  }
  return (
    <div className="flex min-w-0 flex-col gap-4">
      {job?.status === 'failed' && !readOnly && (
        <Notice tone="error">{job.error_message ?? 'La préparation des plans a échoué.'}</Notice>
      )}
      {!readOnly && <BoardBar project={project} board={board} run={run} />}
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="flex min-w-0 flex-col gap-4">
          <ShotStage
            key={shot.id}
            {...shared}
            onMove={move}
            onApprove={() => {
              run({ type: 'approve', shotId: shot.id })
            }}
            onDelete={() => {
              run({ type: 'delete', shotId: shot.id })
            }}
          />
          <ShotFilm
            shots={shots}
            sheets={board.sheets}
            duration={board.duration_s}
            target={project.target_duration_s}
            selected={shot.id}
            readOnly={readOnly}
            onSelect={setSelected}
            onReorder={(ids) => {
              run({ type: 'reorder', ids })
            }}
            onInsert={(after) => {
              run({ type: 'insert', after }, (next) => {
                setSelected(next.shots[after + 1]?.id ?? '')
              })
            }}
          />
        </div>
        <ShotAssistant key={shot.id} {...shared} />
      </div>
    </div>
  )
}

/** Réglages communs à tous les plans : qualité, modèle, « Refaire les plans », « Tout approuver ». */
function BoardBar({
  project,
  board,
  run,
}: {
  project: Project
  board: Storyboard
  run: (request: BoardAction) => void
}) {
  const [redo, setRedo] = useState(false)
  const update = useUpdateProject(project.id)
  const breakdown = useStartBreakdown(project.id)
  const { data: offered } = useVideoEstimate(board.duration_s, project.ratio)
  const first = board.shots[0]?.model.id ?? null
  const same = board.shots.every(({ model }) => model.id === first)
  const models = useVideoModels(
    board.quality,
    board.shots.map(({ duration_s }) => duration_s),
    same ? first : null,
    (modelId) => {
      run({ type: 'model', modelId })
    },
  )
  // Celle du projet reste affichée même si plus aucun modèle ne la fait : elle est à changer.
  const offers = offered?.qualities.map(({ quality }) => quality) ?? []
  const qualities = offers.includes(board.quality) ? offers : [board.quality, ...offers]

  return (
    <div className="flex flex-wrap items-end gap-3">
      {board.breakdown.outdated && (
        <div
          role="status"
          className="flex w-full flex-wrap items-center gap-3 rounded-tile border border-mark bg-panel px-4 py-3"
        >
          <p className="min-w-52 flex-1 text-sm">
            <b className="font-semibold">Ces plans sont à refaire.</b>{' '}
            <span className="text-t2">
              Le personnage, le produit ou le décor a changé depuis leur préparation.
            </span>
          </p>
          <Button
            icon="spark"
            onClick={() => {
              setRedo(true)
            }}
          >
            Refaire en {board.breakdown.videos} vidéos · {costLabel(board.breakdown.credits)}
          </Button>
        </div>
      )}
      <div className="flex flex-col gap-1.5">
        <span aria-hidden="true" className="text-[13px] font-medium text-t2">
          Qualité de la vidéo
        </span>
        <Select
          aria-label="Qualité de la vidéo"
          disabled={!project.can_change_quality || update.isPending}
          value={board.quality}
          onChange={(event) => {
            const quality = qualities.find((item) => item === event.target.value)
            if (quality) update.mutate({ video_quality: quality }, { onError: fail })
          }}
          options={qualities.map((value) => ({ value, label: qualityLabel(value) }))}
        />
      </div>
      <div className="flex min-w-60 flex-1 flex-col gap-1.5 sm:max-w-md">
        <span aria-hidden="true" className="text-[13px] font-medium text-t2">
          Modèle pour toute la vidéo
        </span>
        <ModelPicker
          choice={models}
          label="Modèle pour toute la vidéo"
          placeholder={same ? 'Choisir un modèle' : 'Plusieurs modèles : en choisir un pour tous'}
          className="w-full"
        />
      </div>
      <div className="ml-auto flex flex-wrap gap-2">
        <Button
          variant="ghost"
          icon="refresh"
          onClick={() => {
            setRedo(true)
          }}
        >
          Refaire les plans
        </Button>
        <Button
          variant="white"
          icon="check"
          disabled={board.approved === board.shots.length}
          onClick={() => {
            run({ type: 'approve-all' })
          }}
        >
          Tout approuver
        </Button>
      </div>
      {redo && (
        <Modal
          title="Refaire les plans ?"
          onClose={() => {
            setRedo(false)
          }}
        >
          <p className="text-sm text-t2">
            L’IA prépare de nouveau une vidéo par partie du script. Les plans actuels et vos
            modifications de caméra, de durée et de déroulé seront remplacés ; le texte du script ne
            change pas.
          </p>
          <div className="mt-5 flex justify-end gap-2">
            <Button
              variant="ghost"
              onClick={() => {
                setRedo(false)
              }}
            >
              Annuler
            </Button>
            <Button
              icon="spark"
              onClick={() => {
                setRedo(false)
                breakdown.mutate(true, { onError: fail })
              }}
            >
              Refaire · {costLabel(board.breakdown.credits)}
            </Button>
          </div>
        </Modal>
      )}
    </div>
  )
}
