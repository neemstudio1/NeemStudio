import { Link } from 'react-router-dom'

import { useRecentProjects } from './api'
import { ProjectCard } from './ProjectCard'

/** « Reprendre » sur l'accueil : les 4 derniers projets en cours ; rien s'il n'y en a pas. */
export function ResumeSection() {
  const { data } = useRecentProjects(4)
  if (!data || data.items.length === 0) return null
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
        {data.items.map((project) => (
          <li key={project.id}>
            <ProjectCard project={project} />
          </li>
        ))}
      </ul>
    </section>
  )
}
