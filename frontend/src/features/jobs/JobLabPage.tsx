import { useEffect } from 'react'

import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { toast } from '@/components/ui/toastStore'
import { missingCredits } from '@/features/credits/api'

import { useCreateDemoJob, useJobs, type DemoJob } from './api'
import { JobRow } from './JobRow'
import { useLiveStore } from './liveStore'

const DEMOS: readonly { label: string; job: DemoJob }[] = [
  { label: 'Job de 10 s', job: { seconds: 10 } },
  { label: '3 montages de 10 s', job: { seconds: 10, ffmpeg: true, count: 3 } },
  { label: 'Service saturé', job: { seconds: 1, fail: 'rate_limited' } },
  { label: 'Demande refusée', job: { seconds: 1, fail: 'invalid_input' } },
  { label: 'Job à 6 crédits', job: { seconds: 10, credits: 6 } },
  { label: 'Job à 6 crédits qui échoue', job: { seconds: 5, credits: 6, fail: 'invalid_input' } },
  { label: '6 plans à 6 crédits', job: { seconds: 10, credits: 6, count: 6 } },
]

/** Banc d'essai des tâches de fond (développement uniquement), sans IA. Les jobs payants
 *  utilisent les vrais crédits de l'espace. */
export default function JobLabPage() {
  const { data: jobs = [] } = useJobs()
  const live = useLiveStore((state) => state.connected)
  const create = useCreateDemoJob()

  useEffect(() => {
    document.title = 'Tâches de fond (essai) · NEEM STUDIO'
  }, [])

  return (
    <div className="mx-auto flex w-full max-w-[860px] flex-col gap-6">
      <PageHeader title="Tâches de fond" eyebrow="Banc d’essai · développement" />
      <div className="flex flex-wrap items-center gap-2">
        {DEMOS.map(({ label, job }) => (
          <Button
            key={label}
            variant="ghost"
            size="sm"
            onClick={() => {
              create.mutate(job, {
                onError: (error) => {
                  // Faute de crédits, la fenêtre « Crédits insuffisants » s'ouvre déjà.
                  if (!missingCredits(error)) toast(error.message, 'err')
                },
              })
            }}
          >
            {label}
          </Button>
        ))}
        <Badge variant={live ? 'ok' : 'warn'} className="ml-auto">
          {live ? 'En direct' : 'Reconnexion…'}
        </Badge>
      </div>
      <ul className="flex flex-col gap-2">
        {jobs.map((job) => (
          <li key={job.id}>
            <JobRow job={job} />
          </li>
        ))}
      </ul>
    </div>
  )
}
