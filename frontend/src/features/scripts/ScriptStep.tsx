import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Icon } from '@/components/ui/Icon'
import { Modal } from '@/components/ui/Modal'
import { Notice } from '@/components/ui/Notice'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { Select } from '@/components/ui/Select'
import { toast } from '@/components/ui/toastStore'
import { ModelPicker } from '@/features/catalog/ModelPicker'
import { useModelChoice } from '@/features/catalog/useModelChoice'
import { handleInsufficientCredits } from '@/features/credits/insufficient'
import { isActive, useJobs, type Job } from '@/features/jobs/api'
import type { Project } from '@/features/projects/api'

import {
  countWords,
  durationOf,
  isTooLong,
  PARTS,
  selectedOf,
  speakerLabel,
  toInput,
  useGenerateScript,
  useScriptStep,
  useSelectScript,
  useUpdateScript,
  type BeatInput,
  type ScriptPart,
  type Script,
  type ScriptStep as Step,
} from './api'

function failMessage(error: unknown) {
  // Crédits insuffisants : une fenêtre l'explique, pas de message en plus.
  if (handleInsufficientCredits(error)) return
  toast(error instanceof Error ? error.message : 'L’action a échoué.', 'err')
}

const PART_HINT: Record<ScriptPart, string> = {
  Hook: 'Arrête le défilement, en 3 secondes',
  Body: 'Raconte : le problème, le produit, la preuve',
  CTA: 'Dit quoi faire maintenant',
}

/** Génération en cours ou dernière génération, tenue à jour en direct. */
function useScriptJob(step: Step | undefined): Job | null {
  const { data: jobs = [] } = useJobs()
  const last = step?.job ?? null
  return jobs.find(({ id }) => id === last?.id) ?? last
}

function ZoneTitle({ n, title, hint }: { n: number; title: string; hint?: string }) {
  return (
    <div className="flex flex-wrap items-baseline gap-2">
      <span className="grid size-6 shrink-0 place-items-center rounded-full bg-s3 text-xs font-bold">
        {n}
      </span>
      <h2 className="font-semibold">{title}</h2>
      {hint && <span className="text-xs text-t3">{hint}</span>}
    </div>
  )
}

/** Étape « Script » : ① choisir une version, ② relire et corriger chaque réplique. */
export function ScriptStep({ project, readOnly }: { project: Project; readOnly: boolean }) {
  const { data: step, isPending, error } = useScriptStep(project.id)
  const job = useScriptJob(step)
  const running = job !== null && isActive(job)
  const generate = useGenerateScript(project.id)
  const select = useSelectScript(project.id)
  const [confirming, setConfirming] = useState(false)
  const choice = useModelChoice('llm', project.steps.find(({ key }) => key === 'script')?.data)

  if (isPending) return <p className="text-sm text-t3">Chargement du script…</p>
  if (error) return <Notice tone="error">{error.message}</Notice>

  const start = (replace: boolean) => {
    generate.mutate({ replace, model_id: choice.model?.id }, { onError: failMessage })
  }
  const chosen = selectedOf(step)
  const failed = !running && job?.status === 'failed'
  const busy = running || generate.isPending

  return (
    <div className="flex flex-col gap-5">
      {running && (
        <ProgressBar value={job.progress} label={job.progress_message ?? 'Écriture du script…'} />
      )}
      {failed && (
        <Notice tone="error">{job.error_message ?? 'La génération du script a échoué.'}</Notice>
      )}

      {step.versions.length === 0 ? (
        <section className="flex flex-col items-start gap-3" aria-label="Écrire le script">
          <p className="text-sm text-t2">
            NEEM écrit 3 versions « {step.kind_label} » en 3 parties (Hook, Body, CTA) à partir de
            la fiche validée à l’étape Produit, et 4 phrases d’ouverture. Seules les informations
            vérifiées sont utilisées.
          </p>
          {!readOnly && (
            <div className="flex flex-wrap items-center gap-2">
              <ModelPicker choice={choice} disabled={busy} />
              <Button
                icon="spark"
                disabled={busy || !choice.model}
                onClick={() => {
                  start(false)
                }}
              >
                {running ? 'Écriture…' : choice.withCost('Écrire le script')}
              </Button>
            </div>
          )}
        </section>
      ) : (
        <>
          <section className="flex flex-col gap-3" aria-label="Versions">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <ZoneTitle
                n={1}
                title="Choisissez une version"
                hint="NEEM a écrit plusieurs scripts à partir de la fiche"
              />
              {!readOnly && (
                <div className="flex flex-wrap items-center gap-2">
                  <ModelPicker choice={choice} disabled={busy} />
                  <Button
                    variant="ghost"
                    size="sm"
                    icon="refresh"
                    disabled={busy || !choice.model}
                    onClick={() => {
                      setConfirming(true)
                    }}
                  >
                    {choice.withCost('Nouvelle proposition')}
                  </Button>
                </div>
              )}
            </div>
            <div role="radiogroup" aria-label="Version du script" className="grid gap-2">
              {step.versions.map((version) => (
                <label
                  key={version.id}
                  className={`flex cursor-pointer items-start gap-3 rounded-tile border px-3 py-2.5 ${
                    version.is_selected ? 'border-acc bg-panel-2' : 'border-(--card-line)'
                  }`}
                >
                  <input
                    type="radio"
                    name="script-version"
                    className="mt-1"
                    checked={version.is_selected}
                    disabled={readOnly || select.isPending}
                    onChange={() => {
                      select.mutate(version.id, { onError: failMessage })
                    }}
                  />
                  <span className="flex min-w-0 flex-1 flex-col">
                    <b className="text-sm">{version.name}</b>
                    {version.summary && (
                      <small className="text-xs text-t3">{version.summary}</small>
                    )}
                  </span>
                  <span className="font-mono text-xs text-t3">
                    ≈ {Math.round(version.duration_s)} s
                  </span>
                </label>
              ))}
            </div>
          </section>

          {chosen && (
            <BeatEditor
              key={chosen.id}
              project={project}
              step={step}
              version={chosen}
              readOnly={readOnly}
            />
          )}
        </>
      )}

      {confirming && (
        <Modal
          title="Remplacer les versions ?"
          onClose={() => {
            setConfirming(false)
          }}
        >
          <p className="text-sm text-t2">
            NEEM va écrire de nouvelles versions et de nouveaux hooks. Les versions actuelles, et
            vos corrections, seront remplacées.
          </p>
          <div className="mt-5 flex justify-end gap-2">
            <Button
              variant="ghost"
              onClick={() => {
                setConfirming(false)
              }}
            >
              Annuler
            </Button>
            <Button
              icon="spark"
              onClick={() => {
                setConfirming(false)
                start(true)
              }}
            >
              {choice.withCost('Remplacer')}
            </Button>
          </div>
        </Modal>
      )}
    </div>
  )
}

// ── ② Relire et corriger ────────────────────────────────────────────────────

interface EditorProps {
  project: Project
  step: Step
  version: Script
  readOnly: boolean
}

function same(a: BeatInput[], b: BeatInput[]) {
  return JSON.stringify(a) === JSON.stringify(b)
}

function BeatEditor({ project, step, version, readOnly }: EditorProps) {
  const update = useUpdateScript(project.id)
  const [beats, setBeats] = useState(() => version.beats.map(toInput))
  const [editing, setEditing] = useState<number | null>(null)
  // Version changée ailleurs (choix d'un hook) : on reprend celle du serveur.
  const [seen, setSeen] = useState(version.updated_at)
  if (seen !== version.updated_at) {
    setSeen(version.updated_at)
    setBeats(version.beats.map(toInput))
  }

  const saved = version.beats.map(toInput)
  const save = (next: BeatInput[] = beats) => {
    if (readOnly || same(next, saved)) return
    update.mutate({ scriptId: version.id, beats: next }, { onError: failMessage })
  }
  const change = (index: number, changes: Partial<BeatInput>) => {
    setBeats((old) => old.map((beat, i) => (i === index ? { ...beat, ...changes } : beat)))
  }

  const seconds = Math.round(durationOf(beats))
  const target = step.target_duration_s
  const over = isTooLong(seconds, target)
  // Répliques de chaque partie, avec leur place dans le script.
  const parts = PARTS.map((part) => ({
    part,
    lines: beats.flatMap((beat, index) => (beat.key === part ? [{ beat, index }] : [])),
  })).filter(({ lines }) => lines.length > 0)
  const isChat = step.kind === 'voice'
  const roleOptions = [
    ...step.roles.map(({ key, label }) => ({ value: key, label })),
    ...(step.kind === 'dialogue' ? [] : [{ value: '', label: 'Voix off' }]),
  ]

  return (
    <section className="flex flex-col gap-3" aria-label="Répliques">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ZoneTitle
          n={2}
          title="Relisez et corrigez"
          hint="Hook, Body, CTA : les 3 parties de la vidéo"
        />
        <span
          role="status"
          aria-label="Durée estimée"
          className={`font-mono text-sm ${over ? 'font-semibold text-err' : 'text-t2'}`}
        >
          ≈ {seconds} s / {target} s
        </span>
      </div>
      {over && (
        <Notice tone="error">
          Trop long : environ {seconds - target} s de plus que la durée prévue. Raccourcissez
          quelques répliques.
        </Notice>
      )}
      {beats[0] && countWords(beats[0].text) / 2.6 > 3 && (
        <p className="flex items-center gap-1.5 text-xs text-warn">
          <Icon name="warn" size={13} />
          La phrase d’ouverture dépasse 3 secondes : 7 mots au plus.
        </p>
      )}

      <div aria-hidden="true" className="flex h-6 gap-0.5 overflow-hidden rounded-control">
        {parts.map(({ part, lines }) => (
          <i
            key={part}
            style={{
              flexGrow: lines.reduce((total, { beat }) => total + countWords(beat.text), 1),
            }}
            className={`grid min-w-10 basis-0 place-items-center text-[10px] font-semibold not-italic ${
              part === 'Hook' ? 'bg-mark/70 text-bg' : 'bg-s3 text-t2'
            }`}
          >
            {part}
          </i>
        ))}
      </div>

      {parts.map(({ part, lines }) => (
        <section
          key={part}
          aria-label={part}
          className="flex flex-col gap-1 rounded-tile border border-(--card-line) px-3 py-2.5"
        >
          <div className="flex items-baseline gap-2">
            <h3 className="text-sm font-semibold">{part}</h3>
            <span className="min-w-0 flex-1 text-xs text-t3">{PART_HINT[part]}</span>
            <span className="font-mono text-xs text-t3">
              ≈ {Math.round(durationOf(lines.map(({ beat }) => beat)))} s
            </span>
          </div>
          <ol className={isChat ? 'flex flex-col gap-2' : 'flex flex-col divide-y divide-hair'}>
            {lines.map(({ beat, index }, line) => {
              const name = lines.length > 1 ? `${part}, réplique ${String(line + 1)}` : part
              const who = speakerLabel(step, beat.speaker_role)
              const empty = beat.text.trim() === ''
              const text = (
                <textarea
                  aria-label={name}
                  rows={Math.min(Math.max(Math.ceil(beat.text.length / 75), 2), 12)}
                  maxLength={4000}
                  readOnly={readOnly}
                  value={beat.text}
                  onChange={(event) => {
                    change(index, { text: event.target.value })
                  }}
                  onBlur={() => {
                    save()
                  }}
                  className={`field-sizing-content min-h-13 w-full resize-y rounded-control border bg-transparent px-2 py-1.5 text-sm ${
                    empty ? 'border-err' : 'border-transparent hover:border-hair focus:border-hair'
                  }`}
                />
              )
              if (isChat) {
                const mine = beat.speaker_role === 'moi'
                return (
                  <li
                    key={beat.id ?? `nouvelle-${String(index)}`}
                    className={`flex max-w-[85%] flex-col gap-1 rounded-tile px-3 py-2 ${
                      mine ? 'self-end bg-acc/15' : 'self-start bg-panel-2'
                    }`}
                  >
                    <small className="text-xs text-t3">
                      {[who, beat.direction].filter(Boolean).join(' · ')}
                    </small>
                    {text}
                    {empty && <span className="text-xs text-err">Réplique vide</span>}
                  </li>
                )
              }
              return (
                <li key={beat.id ?? `nouvelle-${String(index)}`} className="flex gap-3 py-3">
                  <div className="flex min-w-0 flex-1 flex-col gap-1">
                    <div className="flex min-h-8 items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-xs text-t2">
                        {beat.speaker_role === null ? (
                          <Icon name="mic" size={12} />
                        ) : (
                          <span
                            aria-hidden="true"
                            className="grid size-5 place-items-center rounded-full bg-s4 text-[10px] font-semibold"
                          >
                            {who.charAt(0).toUpperCase()}
                          </span>
                        )}
                        {who}
                      </span>
                      {!readOnly && (
                        <Button
                          variant="ghost"
                          size="sm"
                          icon="wand"
                          aria-label={`Modifier ${name}`}
                          aria-expanded={editing === index}
                          onClick={() => {
                            setEditing(editing === index ? null : index)
                          }}
                        >
                          Modifier
                        </Button>
                      )}
                    </div>
                    {text}
                    {empty && <span className="text-xs text-err">Réplique vide</span>}
                    {beat.direction && (
                      <small className="inline-flex items-center gap-1.5 text-xs text-t3">
                        <Icon name="camera" size={12} className="shrink-0" />
                        {beat.direction}
                      </small>
                    )}
                    {editing === index && !readOnly && (
                      <div className="mt-2 grid gap-2 sm:grid-cols-2">
                        <label className="flex flex-col gap-1.5 text-[13px] font-medium text-t2">
                          Qui parle
                          <Select
                            options={roleOptions}
                            value={beat.speaker_role ?? ''}
                            onChange={(event) => {
                              const next = beats.map((b, i) =>
                                i === index
                                  ? { ...b, speaker_role: event.target.value || null }
                                  : b,
                              )
                              setBeats(next)
                              save(next)
                            }}
                          />
                        </label>
                        <Field
                          label="Ce qu’on voit"
                          value={beat.direction ?? ''}
                          maxLength={300}
                          onChange={(event) => {
                            change(index, { direction: event.target.value || null })
                          }}
                          onBlur={() => {
                            save()
                          }}
                        />
                      </div>
                    )}
                  </div>
                </li>
              )
            })}
          </ol>
        </section>
      ))}
    </section>
  )
}
