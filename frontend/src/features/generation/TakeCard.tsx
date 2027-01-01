import { useEffect, useState } from 'react'

import { Badge, type BadgeVariant } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Icon } from '@/components/ui/Icon'
import { Modal } from '@/components/ui/Modal'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { toast } from '@/components/ui/toastStore'
import type { VideoQuality } from '@/features/catalog/api'
import { costLabel } from '@/features/catalog/labels'
import { ModelPicker } from '@/features/catalog/ModelPicker'
import { useJobAction } from '@/features/jobs/api'
import { showJob } from '@/features/jobs/liveStore'
import { useMedia } from '@/features/media/api'
import { MediaVideo } from '@/features/media/MediaVideo'
import { useVideoModels } from '@/features/storyboard/useVideoModels'

import type { GenerationAction, Take, TakeState } from './api'

const STATE: Record<TakeState, { label: string; variant: BadgeVariant }> = {
  ready: { label: 'Prêt à lancer', variant: 'neutral' },
  pending: { label: 'En file', variant: 'neutral' },
  running: { label: 'Génération…', variant: 'warn' },
  done: { label: 'Terminé', variant: 'ok' },
  outdated: { label: 'À refaire', variant: 'warn' },
  failed: { label: 'Échec', variant: 'err' },
}

interface TakeCardProps {
  take: Take
  quality: VideoQuality
  ratio: string
  readOnly: boolean
  busy: boolean
  run: (action: GenerationAction) => void
}

/** Un plan : sa vidéo ou son avancement, son prix, ses essais. */
export function TakeCard({ take, quality, ratio, readOnly, busy, run }: TakeCardProps) {
  const [viewedId, setViewedId] = useState<string | null>(null)
  const [redo, setRedo] = useState(false)
  const cancel = useJobAction('cancel')
  const { job, state, attempts } = take
  const active = state === 'pending' || state === 'running'
  const viewed =
    attempts.find(({ id }) => id === viewedId) ??
    attempts.find(({ is_selected }) => is_selected) ??
    attempts[0]
  const { data: medias } = useMedia(viewed && !active ? [viewed.media_id] : [])
  const number = String(take.position + 1).padStart(2, '0')
  const jobId = job?.id

  // Suivi ici : pas de message « Génération terminée » en plus.
  useEffect(() => (jobId ? showJob(jobId) : undefined), [jobId])

  const failed = !active && job?.status === 'failed'
  const model = viewed && !active ? viewed.model : take.model
  const cost = active ? (job?.credits_estimated ?? 0) : viewed ? viewed.credits : take.credits

  return (
    <li
      aria-label={`Plan ${number}, ${take.title}`}
      className="flex min-w-0 flex-col overflow-hidden rounded-card border border-(--card-line) bg-panel"
    >
      <div
        className={`relative overflow-hidden bg-black ${ratio === '16:9' ? 'aspect-video' : ratio === '1:1' ? 'aspect-square' : 'aspect-[3/4]'}`}
      >
        {viewed && !active ? (
          <MediaVideo
            media={medias?.[0]}
            label={`Vidéo du plan ${number}, ${take.title}`}
            className="size-full"
          />
        ) : (
          <>
            {take.poster_url && (
              <img
                src={take.poster_url}
                alt=""
                className={`size-full object-cover transition duration-500 ${
                  state === 'failed'
                    ? 'brightness-[.35] grayscale'
                    : active
                      ? 'scale-110 blur-[18px] brightness-50 grayscale-[.6]'
                      : 'brightness-75'
                }`}
              />
            )}
            <div className="absolute inset-0 grid place-items-center p-4 text-center text-xs text-white/80">
              {state === 'failed' ? (
                <span className="flex flex-col items-center gap-1.5">
                  <Icon name="warn" size={20} className="text-err" />
                  Aucun crédit débité
                </span>
              ) : active ? (
                <span className="flex flex-col items-center gap-2">
                  {state === 'running' && (
                    <span
                      aria-hidden="true"
                      className="size-[22px] animate-spin rounded-full border-2 border-white/15 border-t-mark"
                    />
                  )}
                  {state === 'running'
                    ? `${String(Math.round(job?.progress ?? 0))} %`
                    : 'En file d’attente'}
                </span>
              ) : null}
            </div>
          </>
        )}
        <Badge variant="code" className="pointer-events-none absolute top-2 left-2">
          {number} · {viewed && !active ? viewed.duration_s : take.duration_s} s
        </Badge>
      </div>

      <div className="flex flex-1 flex-col gap-2 p-3">
        <div className="flex items-center justify-between gap-2">
          <b className="truncate text-sm font-semibold">{take.title}</b>
          <Badge variant={STATE[state].variant}>{STATE[state].label}</Badge>
        </div>
        <p className="truncate font-mono text-[11px] text-t3">
          {model.name} · {costLabel(cost)}
        </p>
        {active && (
          <ProgressBar
            value={job?.progress ?? 0}
            label={
              job?.progress_message ?? (state === 'pending' ? 'En file d’attente' : 'En cours')
            }
          />
        )}
        {failed && !take.needed_s && (
          <p className="text-xs text-err">{job.error_message ?? 'La génération a échoué.'}</p>
        )}
        {state === 'outdated' && (
          <p className="text-xs text-warn">Le plan a changé depuis cette vidéo.</p>
        )}
        {take.problem && !active && <p className="text-xs text-warn">{take.problem}</p>}
        {take.voice_over && (
          <p className="text-xs text-t3">Voix off : elle sera ajoutée au montage.</p>
        )}

        {attempts.length > 1 && !active && (
          <div role="group" aria-label="Essais" className="flex flex-wrap gap-1.5">
            {[...attempts].reverse().map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={item.id === viewed?.id}
                title={`${item.model.name} · ${costLabel(item.credits)}`}
                onClick={() => {
                  setViewedId(item.id)
                }}
                className="inline-flex h-7 items-center gap-1 rounded-full border border-(--card-line) px-2.5 text-xs text-t2 hover:border-line-2 aria-pressed:border-mark aria-pressed:text-t1"
              >
                Essai {item.attempt}
                {item.is_selected && (
                  <>
                    <Icon name="check" size={11} className="text-ok" />
                    <span className="sr-only"> : gardé</span>
                  </>
                )}
              </button>
            ))}
          </div>
        )}

        {!readOnly && (
          <div className="mt-auto flex flex-wrap justify-end gap-1.5 pt-1 empty:hidden">
            {viewed && !active && !viewed.is_selected && !viewed.outdated && (
              <Button
                variant="white"
                size="sm"
                icon="check"
                disabled={busy}
                onClick={() => {
                  run({ type: 'select', shotId: take.id, attemptId: viewed.id })
                }}
              >
                Garder celle-ci
              </Button>
            )}
            {!active && state !== 'ready' && (
              <Button
                variant="ghost"
                size="sm"
                icon="refresh"
                disabled={busy}
                onClick={() => {
                  setRedo(true)
                }}
              >
                {take.needed_s
                  ? `Passer à ${String(take.needed_s)} s`
                  : failed
                    ? 'Relancer'
                    : 'Régénérer'}
              </Button>
            )}
            {state === 'pending' && job && (
              <Button
                variant="quiet"
                size="sm"
                icon="x"
                disabled={cancel.isPending}
                onClick={() => {
                  cancel.mutate(job.id, {
                    onError: (error) => {
                      toast(error.message, 'err')
                    },
                  })
                }}
              >
                Annuler
              </Button>
            )}
          </div>
        )}
      </div>

      {redo && (
        <RedoModal
          take={take}
          quality={quality}
          onClose={() => {
            setRedo(false)
          }}
          onConfirm={(modelId) => {
            setRedo(false)
            setViewedId(null)
            run({
              type: 'regenerate',
              shotId: take.id,
              modelId,
              ...(take.needed_s ? { durationS: take.needed_s } : {}),
            })
          }}
        />
      )}
    </li>
  )
}

/** Nouvel essai : le modèle et le prix exact, avant de payer. */
function RedoModal({
  take,
  quality,
  onClose,
  onConfirm,
}: {
  take: Take
  quality: VideoQuality
  onClose: () => void
  onConfirm: (modelId: string) => void
}) {
  const [modelId, setModelId] = useState(take.model.id)
  const longer = take.needed_s
  const seconds = longer ?? take.duration_s
  const offered = useVideoModels(quality, [seconds], modelId, setModelId)
  // Seulement ceux qui font cette durée en une fois.
  const models = offered.models.filter(
    ({ durations_s }) => !durations_s?.length || Math.max(...durations_s) >= seconds,
  )
  const model = models.find(({ id }) => id === modelId)
  const choice = { ...offered, models, model }
  const kept = take.attempts.length > 0
  return (
    <Modal title={`Refaire « ${take.title} » ?`} onClose={onClose}>
      <div className="flex flex-col gap-4 text-sm text-t2">
        <p>
          {longer
            ? `La voix est plus longue que prévu : la vidéo passera de ${String(take.duration_s)} à ${String(longer)} s. La voix déjà enregistrée est gardée.`
            : kept
              ? 'Une nouvelle vidéo sera faite pour ce plan. Les précédentes restent consultables.'
              : 'La vidéo de ce plan sera relancée. Un échec n’est pas débité.'}
        </p>
        <ModelPicker
          choice={choice}
          label="Modèle de la vidéo"
          placeholder="Choisir un modèle"
          className="w-full"
        />
        {take.voice_credits > 0 && (
          <p className="text-xs text-t3">
            Plus {costLabel(take.voice_credits)} pour enregistrer la voix.
          </p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button
            icon="refresh"
            disabled={!model}
            onClick={() => {
              if (model) onConfirm(model.id)
            }}
          >
            {model ? `Refaire · ${costLabel(model.credits + take.voice_credits)}` : 'Refaire'}
          </Button>
        </div>
      </div>
    </Modal>
  )
}
