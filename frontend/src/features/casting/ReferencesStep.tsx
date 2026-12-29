import type { ReactNode } from 'react'

import { Button } from '@/components/ui/Button'
import { Icon } from '@/components/ui/Icon'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { CatalogImage } from '@/features/catalog/CatalogImage'
import { isActive, useJobs, type Job } from '@/features/jobs/api'
import type { Project } from '@/features/projects/api'
import { SheetPicture } from '@/features/talents/CreateTalentModal'
import { Gallery } from '@/features/talents/TalentDrawer'

import {
  useApproveBlock,
  useGenerateRef,
  useRefs,
  type RefBlock,
  type RefBlockState,
  type RefImage,
  type RefJobKind,
  type RefsStep,
  type RefTarget,
} from './api'

function failMessage(error: Error) {
  toast(error.message, 'err')
}

/** Dernière génération de cette cible (type, et place du décor), tenue à jour en direct. */
function useRefJobs(step: RefsStep | undefined) {
  const { data: live = [] } = useJobs()
  return (kind: RefJobKind, position: number | null = null): Job | null => {
    const last = step?.jobs.find((item) => item.kind === kind && item.position === position)
    if (!last) return null
    return live.find((job) => job.id === last.job.id) ?? last.job
  }
}

function Section({
  n,
  title,
  hint,
  state,
  readOnly,
  onApprove,
  children,
}: {
  n: number
  title: string
  hint: string
  state: RefBlockState
  readOnly: boolean
  onApprove: (approved: boolean) => void
  children: ReactNode
}) {
  return (
    <section aria-label={state.label} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-baseline gap-2">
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

function Images({ images, columns = 3 }: { images: RefImage[]; columns?: 2 | 3 }) {
  return (
    <ul className={`grid gap-2 ${columns === 2 ? 'grid-cols-2' : 'grid-cols-3'}`}>
      {images.map((image) => (
        <li key={image.media_id}>
          <figure className="flex flex-col gap-1">
            <CatalogImage src={image.url} className="aspect-[4/5] w-full rounded-tile" />
            <figcaption className="text-center text-xs text-t3">{image.label}</figcaption>
          </figure>
        </li>
      ))}
    </ul>
  )
}

function Running({ job, label }: { job: Job | null; label: string }) {
  if (!job) return null
  if (isActive(job))
    return <ProgressBar value={job.progress} label={job.progress_message ?? label} />
  if (job.status === 'failed') {
    return (
      <p role="alert" className="text-xs text-err">
        {job.error_message ?? 'La génération a échoué.'} Rien n’a été débité.
      </p>
    )
  }
  return null
}

/** Étape « Références » : personnage(s), produit, décors, chacun à approuver avant les plans. */
export function ReferencesStep({ project, readOnly }: { project: Project; readOnly: boolean }) {
  const { data: step, isPending, isError } = useRefs(project.id)
  const approve = useApproveBlock(project.id)
  const generate = useGenerateRef(project.id)
  const jobOf = useRefJobs(step)

  if (isPending) return <Skeleton className="h-96 w-full rounded-card" />
  if (isError) return <p className="text-t2">Les références n’ont pas pu être chargées.</p>

  const state = (block: RefBlock) => step.blocks.find((b) => b.block === block)
  const onApprove = (block: RefBlock) => (approved: boolean) => {
    approve.mutate({ block, approved }, { onError: failMessage })
  }
  const run = (target: RefTarget) => {
    generate.mutate(target, { onError: failMessage })
  }
  const character = state('character')
  const product = state('product')
  const sets = state('set')
  const blocks = [character, product, sets].filter((b) => b?.required)
  const number = (block: RefBlockState | undefined) => (block ? blocks.indexOf(block) + 1 : 0)

  const talentJob = jobOf('refs.talent_product')
  const packshotJob = jobOf('refs.packshot')
  const busy = (job: Job | null) => job !== null && isActive(job)
  const main = step.characters[0]

  return (
    <div className="flex flex-col gap-7">
      {character?.required && (
        <Section
          n={number(character)}
          title={
            step.characters.length > 1
              ? 'Fiches des personnages'
              : `Fiche du personnage${main ? ` — ${main.talent.name}` : ''}`
          }
          hint="Le visage et la tenue seront identiques dans tous les plans"
          state={character}
          readOnly={readOnly}
          onApprove={onApprove('character')}
        >
          {step.characters.length === 0 && (
            <p className="text-sm text-t2">Attribuez d’abord un talent à chaque rôle.</p>
          )}
          {step.characters.map((item) => (
            <div key={item.role_key} className="flex flex-col gap-2">
              {step.characters.length > 1 && (
                <h3 className="text-sm font-semibold">
                  {item.role_label} · {item.talent.name}
                </h3>
              )}
              {item.sheet_url ? (
                <SheetPicture url={item.sheet_url} name={item.talent.name} />
              ) : item.views.length > 0 ? (
                <Gallery images={item.views} tall />
              ) : (
                <CatalogImage
                  src={item.talent.portrait_url}
                  className="aspect-[4/5] w-40 rounded-tile"
                />
              )}
              {item.expressions.length > 0 && (
                <>
                  <span className="text-xs text-t3">Expressions</span>
                  <Gallery images={item.expressions} />
                </>
              )}
              <p className="flex items-center gap-1.5 text-xs text-t3">
                <Icon name="lock" size={12} />
                Seed verrouillée · {item.seed}
              </p>
            </div>
          ))}
          {main && (
            <div className="flex flex-col gap-2 rounded-tile bg-panel-2 p-3">
              <span className="text-xs font-semibold text-t2">
                {main.talent.name.split(' ')[0]} avec le produit
              </span>
              {step.talent_product.length > 0 && <Images images={step.talent_product} />}
              <Running job={talentJob} label="Génération de l’image…" />
              {!readOnly && (
                <Button
                  variant="ghost"
                  size="sm"
                  icon="spark"
                  className="self-start"
                  disabled={busy(talentJob) || generate.isPending || step.product.length === 0}
                  onClick={() => {
                    run({ kind: 'refs.talent_product' })
                  }}
                >
                  Générer · {step.costs['refs.talent_product']} cr
                </Button>
              )}
            </div>
          )}
        </Section>
      )}

      {product?.required && (
        <Section
          n={number(product)}
          title="Produit"
          hint="Étiquette et emballage verrouillés"
          state={product}
          readOnly={readOnly}
          onApprove={onApprove('product')}
        >
          {step.product.length > 0 ? (
            <Images images={step.product} />
          ) : (
            <p className="text-sm text-t2">Ajoutez une photo du produit à l’étape Produit.</p>
          )}
          <Running job={packshotJob} label="Génération du packshot…" />
          {!readOnly && (
            <Button
              variant="ghost"
              size="sm"
              icon="spark"
              className="self-start"
              disabled={busy(packshotJob) || generate.isPending || step.product.length === 0}
              onClick={() => {
                run({ kind: 'refs.packshot' })
              }}
            >
              Générer un packshot propre · {step.costs['refs.packshot']} cr
            </Button>
          )}
        </Section>
      )}

      {sets?.required && (
        <Section
          n={number(sets)}
          title="Décors"
          hint="Une image par décor du Studio"
          state={sets}
          readOnly={readOnly}
          onApprove={onApprove('set')}
        >
          <ul className="grid gap-3 sm:grid-cols-2">
            {step.sets.map((item) => {
              const job = jobOf('refs.set', item.position)
              return (
                <li key={item.position} className="flex flex-col gap-2">
                  <figure className="relative">
                    <CatalogImage
                      src={item.image?.url ?? item.placeholder_url}
                      className={`aspect-[4/5] w-full rounded-tile ${item.image ? '' : 'opacity-50'}`}
                    />
                    <figcaption className="absolute inset-x-2 bottom-2 rounded-md bg-black/60 px-2 py-1 text-xs text-white">
                      {item.label}
                      {!item.image && ' · exemple'}
                    </figcaption>
                  </figure>
                  <Running job={job} label="Génération du décor…" />
                  {!readOnly && (
                    <Button
                      variant={item.image ? 'ghost' : 'white'}
                      size="sm"
                      icon={item.image ? 'refresh' : 'spark'}
                      disabled={busy(job) || generate.isPending}
                      onClick={() => {
                        run({ kind: 'refs.set', position: item.position })
                      }}
                    >
                      {item.image ? 'Générer une variante' : 'Générer le décor'} ·{' '}
                      {step.costs['refs.set']} cr
                    </Button>
                  )}
                </li>
              )
            })}
          </ul>
        </Section>
      )}
    </div>
  )
}
