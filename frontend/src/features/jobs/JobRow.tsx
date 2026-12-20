import { useEffect } from 'react'

import { Badge, type BadgeVariant } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Icon, type IconName } from '@/components/ui/Icon'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { toast } from '@/components/ui/toastStore'
import { useActiveWorkspace } from '@/features/accounts/api'
import { canWriteProjects } from '@/features/accounts/roles'
import { useMedia } from '@/features/media/api'
import { MediaImage } from '@/features/media/MediaImage'

import { isActive, useJobAction, type Job, type JobStatus } from './api'
import { showJob } from './liveStore'

const STATUS: Record<JobStatus, { label: string; variant: BadgeVariant; icon: IconName }> = {
  pending: { label: 'En file', variant: 'neutral', icon: 'clock' },
  running: { label: 'En cours', variant: 'warn', icon: 'spark' },
  succeeded: { label: 'Terminé', variant: 'ok', icon: 'check' },
  failed: { label: 'Échec', variant: 'err', icon: 'warn' },
  cancelled: { label: 'Annulé', variant: 'neutral', icon: 'x' },
}

function costOf(job: Job): string | null {
  const charged = Number(job.credits_charged)
  const cost = charged || Number(job.credits_estimated)
  if (cost === 0) return null
  // Un job raté ou annulé ne montre que ce qui a vraiment été débité.
  if (!charged && (job.status === 'failed' || job.status === 'cancelled')) {
    return 'Aucun crédit débité'
  }
  return `${cost.toLocaleString('fr-FR', { maximumFractionDigits: 2 })} cr`
}

function Thumbnail({ job }: { job: Job }) {
  const { data } = useMedia(job.media_ids.slice(0, 1))
  const className = 'size-14 shrink-0 rounded-tile'
  if (job.media_ids.length > 0) {
    return <MediaImage media={data?.[0]} alt="" variant="thumb" className={className} />
  }
  return (
    <div className={`grid place-items-center bg-s2 text-t3 ${className}`}>
      <Icon name={STATUS[job.status].icon} size={18} />
    </div>
  )
}

/** Une génération : où elle en est, ce qu'elle coûte, et quoi faire si elle échoue. */
export function JobRow({ job }: { job: Job }) {
  const workspace = useActiveWorkspace()
  const retry = useJobAction('retry')
  const cancel = useJobAction('cancel')
  const status = STATUS[job.status]
  const cost = costOf(job)
  const canAct = workspace !== undefined && canWriteProjects(workspace.role)

  // Affiché ici : pas de message « Génération terminée » en plus.
  useEffect(() => showJob(job.id), [job.id])

  const onError = (error: Error) => {
    toast(error.message, 'err')
  }

  return (
    <Card padding="sm" className="flex items-center gap-3 max-[560px]:flex-wrap">
      <Thumbnail job={job} />
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex items-center gap-2">
          <b className="truncate text-sm font-semibold">{job.title}</b>
          <Badge variant={status.variant}>{status.label}</Badge>
          {cost && <span className="ml-auto shrink-0 font-mono text-[11px] text-t3">{cost}</span>}
        </div>
        {isActive(job) && (
          <ProgressBar
            value={job.progress}
            label={
              job.progress_message ?? (job.status === 'pending' ? 'En file d’attente' : 'En cours')
            }
            showValue
          />
        )}
        {job.status === 'failed' && job.error_message && (
          <p className="text-xs text-err">{job.error_message}</p>
        )}
      </div>
      {canAct && job.status === 'failed' && (
        <Button
          variant="ghost"
          size="sm"
          icon="refresh"
          disabled={retry.isPending}
          onClick={() => {
            retry.mutate(job.id, { onError })
          }}
        >
          Relancer
        </Button>
      )}
      {canAct && isActive(job) && (
        <Button
          variant="quiet"
          size="sm"
          icon="x"
          disabled={cancel.isPending}
          onClick={() => {
            cancel.mutate(job.id, { onError })
          }}
        >
          Annuler
        </Button>
      )}
    </Card>
  )
}
