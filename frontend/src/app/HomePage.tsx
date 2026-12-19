import { Link } from 'react-router-dom'

import { useActiveWorkspace, useMe } from '@/features/accounts/api'
import { roleLabel } from '@/features/accounts/roles'
import { HealthStatus } from '@/features/health/HealthStatus'
import { ResumeSection } from '@/features/projects/ResumeSection'

export function HomePage() {
  const { data: me } = useMe()
  const workspace = useActiveWorkspace()
  return (
    <div className="mx-auto flex w-full max-w-[1120px] flex-col items-start gap-6">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">
          Bonjour{me?.display_name ? ` ${me.display_name}` : ''}
        </h1>
        {workspace && (
          <p className="mt-2 text-t2">
            Espace <strong className="text-t1">{workspace.name}</strong> ·{' '}
            {roleLabel(workspace.role)}
          </p>
        )}
      </div>
      <ResumeSection />
      <Link to="/parametres/equipe" className="font-semibold text-acc">
        Voir l’équipe
      </Link>
      <HealthStatus />
    </div>
  )
}
