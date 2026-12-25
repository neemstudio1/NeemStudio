import { Link } from 'react-router-dom'

import { Badge } from '@/components/ui/Badge'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { CatalogImage } from '@/features/catalog/CatalogImage'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import type { ProjectSummary } from './api'
import { timeAgo } from './dates'
import { ProjectMenu } from './ProjectMenu'
import { projectUrl } from './steps'

/** Où en est le projet : son étape, ou son état s'il est terminé. */
function stateLabel(project: ProjectSummary): string {
  if (project.status === 'ready') return 'Prêt'
  if (project.status === 'exported') return 'Exporté'
  if (project.status === 'archived') return 'Archivé'
  return project.current_step_label
}

interface ProjectCardProps {
  project: ProjectSummary
  /** Affiche le menu Ouvrir / Dupliquer / Supprimer. */
  canWrite?: boolean
  /** Espace du projet (section « Reprendre ») : affiché, et activé à l'ouverture. */
  workspace?: { id: string; name: string } | undefined
}

export function ProjectCard({ project, canWrite = false, workspace }: ProjectCardProps) {
  const setWorkspaceId = useActiveWorkspaceStore((state) => state.setWorkspaceId)
  return (
    <article className="relative flex flex-col gap-2.5 rounded-card border border-(--card-line) bg-panel p-2.5 transition-colors focus-within:z-10 hover:bg-(--ctl-h)">
      <div className="relative">
        <CatalogImage
          src={project.cover_url ?? project.studio.image_url}
          className="aspect-[4/3] w-full rounded-tile"
        />
        <Badge variant="code" className="absolute top-2 left-2">
          {project.studio.name}
        </Badge>
        {workspace && (
          <Badge variant="code" className="absolute top-2 right-2 max-w-[60%] truncate">
            {workspace.name}
          </Badge>
        )}
      </div>
      <div className="flex items-start gap-2 px-1">
        <h3 className="min-w-0 flex-1 text-sm font-semibold break-words">
          {/* Toute la carte est cliquable ; le menu reste au-dessus. */}
          <Link
            to={projectUrl(project.id, project.current_step)}
            // Projet d'un autre espace : on bascule dans cet espace avant de l'ouvrir.
            onClick={() => {
              if (workspace) setWorkspaceId(workspace.id)
            }}
            className="after:absolute after:inset-0 after:rounded-card"
          >
            {project.name}
          </Link>
        </h3>
        {canWrite && <ProjectMenu project={project} />}
      </div>
      <div className="px-1 pb-1">
        <ProgressBar value={project.progress} label={stateLabel(project)} showValue />
        <p className="mt-2 text-xs text-t3">
          Modifié{' '}
          <time
            dateTime={project.updated_at}
            title={new Date(project.updated_at).toLocaleString('fr')}
          >
            {timeAgo(project.updated_at)}
          </time>
        </p>
      </div>
    </article>
  )
}
