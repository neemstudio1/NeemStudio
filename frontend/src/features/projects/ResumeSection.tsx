import { Link } from 'react-router-dom'

import { useMe } from '@/features/accounts/api'

import { useMyRecentProjects } from './api'
import { ProjectCard } from './ProjectCard'

/** « Reprendre » sur l'accueil : mes 4 derniers projets en cours, dans tous mes espaces ; rien
 * s'il n'y en a pas. Ouvrir un projet d'un autre espace bascule dans cet espace. */
export function ResumeSection() {
  const { data } = useMyRecentProjects(4)
  const { data: me } = useMe()
  // Le nom de l'espace n'est utile que si l'utilisateur en a plusieurs.
  const manySpaces = (me?.workspaces.length ?? 0) > 1
  if (!data || data.length === 0) return null
  return (
    <section aria-labelledby="reprendre" className="flex w-full flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 id="reprendre" className="text-xl font-semibold tracking-tight">
          Reprendre
        </h2>
        <Link to="/projets" className="text-sm font-semibold text-acc">
          Tous les projets
        </Link>
      </div>
      <ul className="grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 lg:grid-cols-4">
        {data.map((project) => (
          <li key={project.id}>
            <ProjectCard project={project} workspace={manySpaces ? project.workspace : undefined} />
          </li>
        ))}
      </ul>
    </section>
  )
}
