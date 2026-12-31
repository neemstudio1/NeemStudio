import type { ReactNode } from 'react'

import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { ModelPicker } from '@/features/catalog/ModelPicker'
import type { ModelChoice } from '@/features/catalog/useModelChoice'
import { isActive, type Job } from '@/features/jobs/api'
import { SheetPicture } from '@/features/talents/CreateTalentModal'

import { busy, type RefBlockState, type RefSheet } from './api'

/** Un bloc à approuver : titre numéroté, « Approuver », puis ses fiches. */
export function RefSection({
  n,
  title,
  hint,
  state,
  readOnly,
  onApprove,
  muted = false,
  children,
}: {
  n: number
  title: string
  hint: string
  state: RefBlockState
  readOnly: boolean
  onApprove: (approved: boolean) => void
  /** Bloc pas encore possible : grisé. */
  muted?: boolean
  children: ReactNode
}) {
  return (
    <section aria-label={state.label} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className={`flex flex-wrap items-baseline gap-2 ${muted ? 'opacity-60' : ''}`}>
          <span className="grid size-6 shrink-0 place-items-center rounded-full bg-s3 text-xs font-bold">
            {n}
          </span>
          <h2 className="font-semibold">{title}</h2>
          <span className="text-xs text-t3">{hint}</span>
        </div>
        {state.approved ? (
          <Button
            variant="ghost"
            size="sm"
            icon="check"
            disabled={readOnly}
            aria-label={`${state.label} : approuvé (retirer l’approbation)`}
            onClick={() => {
              onApprove(false)
            }}
          >
            Approuvé
          </Button>
        ) : (
          <Button
            variant="white"
            size="sm"
            icon="check"
            disabled={readOnly || !state.can_approve}
            aria-label={`Approuver : ${state.label}`}
            onClick={() => {
              onApprove(true)
            }}
          >
            Approuver
          </Button>
        )}
      </div>
      {children}
    </section>
  )
}

/** Où en est une fiche : à générer, en cours, à approuver ou approuvée. */
export function SheetState({
  sheet,
  job,
  outdated = false,
}: {
  sheet: RefSheet | null
  job: Job | null
  outdated?: boolean
}) {
  if (busy(job)) return <Badge>En cours</Badge>
  if (!sheet) return <Badge>À générer</Badge>
  if (outdated) return <Badge variant="warn">À régénérer</Badge>
  return sheet.approved ? (
    <Badge variant="ok">Approuvée</Badge>
  ) : (
    <Badge variant="warn">À approuver</Badge>
  )
}

/** La fiche en grand (un clic l'ouvre en taille réelle), ou une place vide. */
export function SheetView({
  sheet,
  name,
  children,
}: {
  sheet: RefSheet | null
  name: string
  /** Ce qu'on montre tant que la fiche n'est pas faite. */
  children?: ReactNode
}) {
  if (sheet) return <SheetPicture url={sheet.url} name={name} />
  return (
    <div className="grid min-h-32 w-full place-items-center overflow-hidden rounded-tile border border-dashed border-line-2 bg-panel-2 p-4 text-center text-sm text-t3">
      {children}
    </div>
  )
}

/** Progression, ou échec de la dernière génération. */
export function Running({ job, label }: { job: Job | null; label: string }) {
  if (!job) return null
  if (isActive(job)) {
    return <ProgressBar value={job.progress} label={job.progress_message ?? label} />
  }
  if (job.status !== 'failed') return null
  return (
    <p role="alert" className="text-xs text-err">
      {job.error_message ?? 'La génération a échoué.'}
      {job.credits_estimated > 0 && ' Rien n’a été débité.'}
    </p>
  )
}

/** Choix du modèle d'IA et bouton de génération, avec son prix. */
export function GenerateRow({
  choice,
  action,
  label,
  primary,
  disabled,
  onGenerate,
}: {
  choice: ModelChoice
  action: string
  /** Nom de la fiche, pour les lecteurs d'écran. */
  label: string
  primary: boolean
  disabled: boolean
  onGenerate: (modelId: string | undefined) => void
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <ModelPicker
        choice={choice}
        disabled={disabled}
        label={`Modèle d’IA — ${label}`}
        className="min-w-52 flex-1"
      />
      <Button
        variant={primary ? 'white' : 'ghost'}
        icon={primary ? 'spark' : 'refresh'}
        disabled={disabled || !choice.model}
        onClick={() => {
          onGenerate(choice.model?.id)
        }}
      >
        {choice.withCost(action)}
      </Button>
    </div>
  )
}
