import { useEffect } from 'react'

import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { toast } from '@/components/ui/toastStore'

import { useCreateDemoJob, useJobs, type DemoJob } from './api'
import { JobRow } from './JobRow'
import { useLiveStore } from './liveStore'

const DEMOS: readonly { label: string; job: DemoJob; count?: number }[] = [
  { label: 'Job de 10 s', job: { seconds: 10 } },
  { label: '3 montages de 10 s', job: { seconds: 10, ffmpeg: true }, count: 3 },
  { label: 'Service saturé', job: { seconds: 1, fail: 'rate_limited' } },
  { label: 'Demande refusée', job: { seconds: 1, fail: 'invalid_input' } },
]

/** Banc d'essai des tâches de fond (développement uniquement) : sans IA ni crédit. */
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
        {DEMOS.map(({ label, job, count = 1 }) => (
          <Button
            key={label}
            variant="ghost"
            size="sm"
            onClick={() => {
              for (let i = 0; i < count; i++) {
                create.mutate(job, {
                  onError: (error) => {
                    toast(error.message, 'err')
                  },
                })
              }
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
