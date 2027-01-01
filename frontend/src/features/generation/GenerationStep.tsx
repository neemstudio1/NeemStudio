import { Button } from '@/components/ui/Button'
import { Icon } from '@/components/ui/Icon'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { costLabel } from '@/features/catalog/labels'
import { handleInsufficientCredits } from '@/features/credits/insufficient'
import { useJobs } from '@/features/jobs/api'
import type { Project } from '@/features/projects/api'

import { useGeneration, useGenerationAction, type GenerationAction, type Take } from './api'
import { TakeCard } from './TakeCard'

/** Étape « Génération » : une vidéo par plan, lancée seulement au clic. */
export function GenerationStep({ project, readOnly }: { project: Project; readOnly: boolean }) {
  const { data: generation, isPending, isError } = useGeneration(project.id)
  const { data: live = [] } = useJobs()
  const action = useGenerationAction(project.id)

  if (isPending) return <Skeleton className="h-[480px] w-full rounded-card" />
  if (isError) return <p className="text-t2">Les vidéos n’ont pas pu être chargées.</p>

  const run = (request: GenerationAction) => {
    action.mutate(request, {
      onError: (error) => {
        if (!handleInsufficientCredits(error)) toast(error.message, 'err')
      },
    })
  }
  // L'avancement arrive en direct ; l'état final, avec la relecture de l'étape.
  const takes = generation.shots.map((take): Take => {
    const job = live.find(({ id }) => id === take.job?.id) ?? take.job
    const started = take.state === 'pending' && job?.status === 'running'
    return { ...take, job, state: started ? 'running' : take.state }
  })
  const count = (...states: Take['state'][]) => takes.filter((t) => states.includes(t.state)).length
  const active = count('pending', 'running')
  const failed = count('failed')
  const blocked = takes.some(
    (t) => t.problem !== null && !['done', 'pending', 'running'].includes(t.state),
  )
  const { to_launch: waiting, budget, spent, done } = generation

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <dl className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
        <Figure label="Terminés">
          {done}
          <span className="text-t3">/{takes.length}</span>
        </Figure>
        <Figure label="En cours">{active}</Figure>
        <Figure label="Erreurs" tone={failed > 0 ? 'text-err' : ''}>
          {failed}
        </Figure>
        <Figure label="Crédits consommés">{spent.toLocaleString('fr-FR')}</Figure>
      </dl>

      {waiting > 0 && (
        <div className="flex flex-wrap items-center gap-3 rounded-card border border-(--card-line) bg-panel p-4">
          <Icon name="shield" size={18} className="shrink-0 text-acc" />
          <p className="min-w-60 flex-1 text-sm text-t2">
            Budget plafonné à <b className="text-t1">{costLabel(budget)}</b>. Rien n’est lancé sans
            votre clic sur « Lancer ». Les plans échoués ne sont pas débités.
          </p>
          {!readOnly && (
            <Button
              icon="spark"
              disabled={action.isPending || blocked}
              onClick={() => {
                run({ type: 'launch' })
              }}
            >
              Lancer {waiting} plan{waiting > 1 ? 's' : ''} · {costLabel(budget)}
            </Button>
          )}
        </div>
      )}
      {active > 0 && (
        <p role="status" className="text-sm text-t2">
          Chaque vidéo prend quelques minutes. Vous pouvez quitter la page : la génération continue.
        </p>
      )}

      <ul
        aria-label="Plans"
        className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,240px),1fr))] gap-3"
      >
        {takes.map((take) => (
          <TakeCard
            key={take.id}
            take={take}
            quality={generation.quality}
            ratio={generation.ratio}
            readOnly={readOnly}
            busy={action.isPending}
            run={run}
          />
        ))}
      </ul>
    </div>
  )
}

function Figure({
  label,
  tone = '',
  children,
}: {
  label: string
  tone?: string
  children: React.ReactNode
}) {
  return (
    <div className="rounded-tile border border-(--card-line) bg-panel p-3.5">
      <dt className="text-xs text-t3">{label}</dt>
      <dd className={`font-mono text-2xl leading-tight font-semibold tracking-tight ${tone}`}>
        {children}
      </dd>
    </div>
  )
}
