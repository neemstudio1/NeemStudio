import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Icon } from '@/components/ui/Icon'
import { toast } from '@/components/ui/toastStore'
import { useActiveWorkspace } from '@/features/accounts/api'
import { canWriteProjects } from '@/features/accounts/roles'
import { useCast, useRefs } from '@/features/casting/api'
import { CastingPanel, CastingStep } from '@/features/casting/CastingStep'
import { ReferencesStep } from '@/features/casting/ReferencesStep'
import { CatalogImage } from '@/features/catalog/CatalogImage'
import { costLabel } from '@/features/catalog/labels'
import { handleInsufficientCredits } from '@/features/credits/insufficient'
import { isActive } from '@/features/jobs/api'
import { useGeneration } from '@/features/generation/api'
import { GenerationStep } from '@/features/generation/GenerationStep'
import { draftOf, readyRender, useMontage } from '@/features/assembly/api'
import { ExportModal } from '@/features/assembly/Exports'
import { MontageStep } from '@/features/assembly/MontageStep'
import { useProduct } from '@/features/products/api'
import { ProductStep } from '@/features/products/ProductStep'
import { TargetPanel } from '@/features/products/TargetPanel'
import { useScriptStep } from '@/features/scripts/api'
import { ScriptAssistant } from '@/features/scripts/ScriptAssistant'
import { ScriptStep } from '@/features/scripts/ScriptStep'
import { useStoryboard } from '@/features/storyboard/api'
import { StoryboardStep } from '@/features/storyboard/StoryboardStep'

import { useStepAction, type Project, type ProjectStepState } from './api'
import {
  boardChecklist,
  castChecklist,
  generationChecklist,
  previewChecklist,
  productChecklist,
  refsChecklist,
  scriptChecklist,
} from './checklist'
import { ProjectSettings } from './ProjectSettings'
import { ProjectStepper } from './ProjectStepper'
import { ReopenModal } from './ReopenModal'
import { projectUrl, STEP_TEXT } from './steps'
import { useStepDraft, type SaveStatus } from './useStepDraft'

/** Cadre commun à toutes les étapes : stepper, en-tête, zone de travail, réglages, pied. */
export function StepShell({ project, step }: { project: Project; step: ProjectStepState }) {
  const workspace = useActiveWorkspace()
  const canWrite = workspace !== undefined && canWriteProjects(workspace.role)
  const navigate = useNavigate()
  const draft = useStepDraft(workspace?.id ?? '', project.id, step)
  const validate = useStepAction(project.id, 'validate')
  const [busy, setBusy] = useState(false)
  const [reopening, setReopening] = useState(false)
  const [exporting, setExporting] = useState(false)

  const index = project.steps.indexOf(step)
  const previous = project.steps[index - 1]
  const next = project.steps[index + 1]
  const done = step.status === 'done'
  const text = STEP_TEXT[step.key]
  const isProduct = step.key === 'product'
  const { data: product } = useProduct(isProduct ? project.product_id : null)
  const isScript = step.key === 'script'
  const { data: script } = useScriptStep(project.id, isScript && step.is_open)
  const isCast = step.key === 'cast'
  const { data: cast } = useCast(project.id, isCast && step.is_open)
  const isRefs = step.key === 'refs'
  const { data: refs } = useRefs(project.id, isRefs && step.is_open)
  const isBoard = step.key === 'board'
  // Juste avant le storyboard : pour afficher le prix des plans, que la validation fait préparer.
  const beforeBoard = next?.key === 'board'
  const { data: board } = useStoryboard(project.id, (isBoard || beforeBoard) && step.is_open)
  const isGen = step.key === 'gen'
  const { data: generation } = useGeneration(project.id, isGen && step.is_open)
  const isPreview = step.key === 'preview'
  const { data: montage } = useMontage(project, step, isPreview && step.is_open)
  // Hors du montage complet, l'écran a ses propres boutons.
  const path = isPreview ? draftOf(draft.data).path : undefined
  const ownActions = isPreview && path !== 'editor'
  // Le montage affiché est déjà exporté : il ne reste qu'à terminer.
  const exported = readyRender(montage) !== undefined
  const exportRunning = montage?.renders.some(({ job }) => isActive(job)) ?? false
  const breakdownCost =
    beforeBoard && board?.breakdown.on_validate ? ` · ${costLabel(board.breakdown.credits)}` : ''
  const checklist = isProduct
    ? productChecklist(project, product)
    : isScript
      ? scriptChecklist(script)
      : isCast
        ? castChecklist(cast)
        : isRefs
          ? refsChecklist(refs)
          : isBoard
            ? boardChecklist(board)
            : isGen
              ? generationChecklist(generation)
              : previewChecklist(montage)
  const blocked = (isBoard || isGen) && checklist.some((item) => !item.done)
  // Le prix de la vidéo se connaît à partir du storyboard ; il reste alors visible sur mobile.
  const estimate = isGen
    ? generation?.budget
    : isBoard && board && board.shots.length > 0
      ? board.estimate.total
      : undefined
  const priced = estimate !== undefined

  const onValidate = async () => {
    setBusy(true)
    try {
      // D'abord la saisie en attente : l'instantané doit la contenir.
      if (!(await draft.flush())) {
        toast('Votre saisie n’a pas pu être enregistrée. Réessayez.', 'err')
        return
      }
      await validate.mutateAsync(step.key)
      toast(`Étape « ${step.label} » validée`, 'ok')
      if (next) void navigate(projectUrl(project.id, next.key))
    } catch (error) {
      if (handleInsufficientCredits(error)) return
      toast(error instanceof Error ? error.message : 'La validation a échoué.', 'err')
    } finally {
      setBusy(false)
    }
  }

  const validated = done && canWrite && (
    <div className="flex flex-wrap items-center gap-3 rounded-tile bg-panel-2 px-3 py-2.5 text-sm text-t2">
      <Icon name="check" size={15} className="text-ok" />
      <span className="flex-1">Étape validée.</span>
      <Button
        variant="ghost"
        size="sm"
        icon="edit"
        onClick={() => {
          setReopening(true)
        }}
      >
        Modifier cette étape
      </Button>
    </div>
  )

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[220px_minmax(0,1fr)]">
      <aside className="flex min-w-0 flex-col gap-4 lg:sticky lg:top-20 lg:self-start">
        <div className="flex items-center gap-3">
          <CatalogImage
            src={project.cover_url ?? project.studio.image_url}
            className="size-11 shrink-0 rounded-control"
          />
          <div className="min-w-0">
            <b className="line-clamp-2 text-sm font-semibold">{project.name}</b>
            <span className="text-xs text-t3">{project.studio.name}</span>
          </div>
        </div>
        <ProjectStepper project={project} active={step.key} />
      </aside>

      {/* Au moins la hauteur de l'écran : le pied reste en bas même si l'étape est courte. */}
      <section className="flex min-w-0 flex-col gap-5 lg:min-h-[calc(100dvh-5.5rem)]">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <PageHeader
            title={step.label}
            eyebrow={`Étape ${String(index + 1)} sur ${String(project.steps.length)} · ${project.studio.name}`}
            description={text.instruction}
          />
          {step.is_open && <Checklist items={checklist} />}
        </div>

        {step.is_open && isBoard ? (
          // Le storyboard occupe toute la largeur : il a son propre panneau de droite.
          <div className="flex min-w-0 flex-col gap-4">
            {validated}
            <StoryboardStep project={project} readOnly={!canWrite || done} />
          </div>
        ) : step.is_open && isGen ? (
          // Refaire une vidéo reste possible une fois l'étape validée.
          <GenerationStep project={project} readOnly={!canWrite} />
        ) : step.is_open && isPreview ? (
          <div className="flex min-w-0 flex-col gap-4">
            {/* Chemin rapide : changer de musique rouvre l'étape tout seul. */}
            {path !== 'quick' && validated}
            <MontageStep
              project={project}
              step={step}
              data={draft.data}
              onChange={draft.change}
              flush={draft.flush}
              canWrite={canWrite}
            />
          </div>
        ) : step.is_open ? (
          <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
            <Card className="flex flex-col gap-4">
              {validated}
              {isProduct ? (
                <ProductStep project={project} readOnly={!canWrite || done} />
              ) : isScript ? (
                <ScriptStep project={project} readOnly={!canWrite || done} />
              ) : isCast ? (
                <CastingStep project={project} readOnly={!canWrite} done={done} />
              ) : (
                <ReferencesStep project={project} readOnly={!canWrite || done} />
              )}
            </Card>
            {/* Reste en place quand on descend dans l'étape ; plus haute que l'écran, elle défile
                à part (hauteur : sous la barre du haut, au-dessus du pied). */}
            <div className="flex flex-col gap-4 xl:sticky xl:top-20 xl:-mx-1 xl:max-h-[calc(100dvh-9.5rem)] xl:overflow-y-auto xl:px-1 xl:[scrollbar-width:thin]">
              <ProjectSettings project={project} readOnly={!canWrite} />
              {isScript && <ScriptAssistant project={project} readOnly={!canWrite || done} />}
              {isCast && <CastingPanel project={project} />}
              {isProduct && (
                <TargetPanel
                  project={project}
                  audienceHint={product?.audience ?? null}
                  readOnly={!canWrite || done}
                />
              )}
            </div>
          </div>
        ) : (
          <LockedStep project={project} />
        )}

        <footer className="sticky bottom-0 z-20 -mx-[clamp(12px,1.6vw,24px)] mt-auto flex flex-wrap items-center gap-3 border-t border-hair bg-bg px-[clamp(12px,1.6vw,24px)] pt-3 lg:ml-0 lg:pl-0 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
          <Button
            variant="ghost"
            icon="left"
            onClick={() =>
              void navigate(previous ? projectUrl(project.id, previous.key) : '/projets')
            }
          >
            Retour
          </Button>
          {canWrite && !done && step.is_open && !isGen && (
            <SaveIndicator status={draft.status} onRetry={() => void draft.flush()} />
          )}
          {/* Génération : plus rien à lancer, plus de prix à annoncer. Export : gratuit. */}
          {isPreview || (isGen && !estimate) ? (
            <span className="ml-auto" />
          ) : (
            <span
              className={`ml-auto text-[13px] text-t3 ${priced ? 'max-sm:order-first max-sm:w-full' : 'max-sm:hidden'}`}
            >
              Estimation :{' '}
              {priced ? (
                <b className="font-mono text-t1">{costLabel(estimate)}</b>
              ) : (
                <>
                  <b className="font-mono">—</b> crédits
                </>
              )}
            </span>
          )}
          {ownActions ? null : isPreview && step.is_open && canWrite && !done && !exported ? (
            <Button
              icon="download"
              disabled={exportRunning || !montage || montage.problem !== null}
              className="max-sm:ml-auto"
              onClick={() => {
                setExporting(true)
              }}
            >
              {exportRunning ? 'Export en cours…' : 'Exporter'}
            </Button>
          ) : step.is_open && canWrite && !done ? (
            <Button
              disabled={busy || blocked}
              className="max-sm:ml-auto"
              onClick={() => void onValidate()}
            >
              {text.validate}
              {breakdownCost}
              {next && <span className="max-sm:hidden">· {next.label}</span>}
              <Icon name={next ? 'arrowR' : 'check'} size={15} />
            </Button>
          ) : (
            next?.is_open && (
              <Button
                className="max-sm:ml-auto"
                onClick={() => void navigate(projectUrl(project.id, next.key))}
              >
                Continuer · {next.label}
              </Button>
            )
          )}
        </footer>
      </section>

      {exporting && montage && (
        <ExportModal
          project={project}
          montage={montage}
          flush={draft.flush}
          onClose={() => {
            setExporting(false)
          }}
        />
      )}

      {reopening && (
        <ReopenModal
          project={project}
          step={step}
          onClose={() => {
            setReopening(false)
          }}
        />
      )}
    </div>
  )
}

function Checklist({ items }: { items: { label: string; done: boolean }[] }) {
  return (
    <ul aria-label="À faire" className="flex flex-wrap gap-1.5">
      {items.map((item) => (
        <li
          key={item.label}
          className={`inline-flex h-7 items-center gap-1.5 rounded-full border px-3 text-xs ${
            item.done ? 'border-ok/30 bg-ok/10 text-ok' : 'border-(--card-line) bg-panel text-t2'
          }`}
        >
          {item.done ? (
            <Icon name="check" size={12} />
          ) : (
            <span aria-hidden="true" className="size-2.5 rounded-full border border-t3" />
          )}
          {item.label}
          {item.done && <span className="sr-only"> : fait</span>}
        </li>
      ))}
    </ul>
  )
}

const SAVE_LABEL: Record<SaveStatus, string> = {
  idle: '',
  dirty: 'Modifications en cours…',
  saving: 'Enregistrement…',
  saved: 'Enregistré',
  error: 'Non enregistré',
}

function SaveIndicator({ status, onRetry }: { status: SaveStatus; onRetry: () => void }) {
  return (
    <span className="flex items-center gap-2">
      <span
        role="status"
        aria-label="Sauvegarde"
        className={`inline-flex items-center gap-1.5 text-[13px] ${status === 'error' ? 'text-err' : 'text-t3'}`}
      >
        {status === 'saved' && <Icon name="check" size={13} className="text-ok" />}
        {SAVE_LABEL[status]}
      </span>
      {status === 'error' && (
        <Button variant="quiet" size="sm" onClick={onRetry}>
          Réessayer
        </Button>
      )}
    </span>
  )
}

function LockedStep({ project }: { project: Project }) {
  const blocking = project.steps.find((item) => item.status === 'todo')
  return (
    <Card className="flex flex-wrap items-center gap-3 text-t2">
      <Icon name="lock" size={18} className="text-t3" />
      <p className="flex-1">
        Cette étape est verrouillée. Validez d’abord « {blocking?.label ?? ''} ».
      </p>
      {blocking && (
        <Link to={projectUrl(project.id, blocking.key)} className="font-semibold text-acc">
          Ouvrir « {blocking.label} »
        </Link>
      )}
    </Card>
  )
}
