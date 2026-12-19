import { Link, Navigate, useParams } from 'react-router-dom'

import { PageHeader } from '@/components/layout/PageHeader'
import { Skeleton } from '@/components/ui/Skeleton'
import { ApiError } from '@/lib/api/client'

import { useProject } from './api'
import { ProjectsError } from './ProjectsError'
import { projectUrl, stepFromPath } from './steps'
import { StepShell } from './StepShell'

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/** /projets/:id/:etape : une étape du projet ; /projets/:id ouvre celle où l'on s'était arrêté. */
export function ProjectStepPage() {
  const { id = '', etape } = useParams()
  const valid = UUID.test(id)
  const { data: project, isPending, error, refetch } = useProject(valid ? id : '')

  if (!valid || (error instanceof ApiError && error.status === 404)) return <ProjectNotFound />
  if (!project)
    return isPending ? <LoadingShell /> : <ProjectsError onRetry={() => void refetch()} />

  const key = etape === undefined ? undefined : stepFromPath(etape)
  const step = project.steps.find((item) => item.key === key)
  if (!step) return <Navigate to={projectUrl(project.id, project.current_step)} replace />
  return <StepShell key={`${project.id}/${step.key}`} project={project} step={step} />
}

function LoadingShell() {
  return (
    <div aria-busy="true" className="grid gap-5 lg:grid-cols-[220px_minmax(0,1fr)]">
      <Skeleton className="h-11 w-full lg:h-96" />
      <div className="flex flex-col gap-4">
        <Skeleton className="h-9 w-1/3" />
        <Skeleton className="h-80 w-full rounded-card" />
      </div>
    </div>
  )
}

function ProjectNotFound() {
  return (
    <div className="mx-auto flex w-full max-w-[1120px] flex-col gap-4">
      <PageHeader title="Projet introuvable" eyebrow="Projets" />
      <p className="text-t2">
        Ce projet n’existe pas, a été supprimé, ou appartient à un autre espace.
      </p>
      <Link to="/projets" className="font-semibold text-acc">
        Voir les projets de cet espace
      </Link>
    </div>
  )
}
