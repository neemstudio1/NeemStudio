import { Link } from 'react-router-dom'

import { useActiveWorkspace, useMe } from '@/features/accounts/api'
import { roleLabel } from '@/features/accounts/roles'
import { HealthStatus } from '@/features/health/HealthStatus'

export function HomePage() {
  const { data: me } = useMe()
  const workspace = useActiveWorkspace()
  return (
    <div className="flex flex-col items-start gap-6">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">
          Bonjour{me?.display_name ? ` ${me.display_name}` : ''}
        </h1>
        {workspace && (
          <p className="mt-2 text-ink-2">
            Espace <strong className="text-ink">{workspace.name}</strong> ·{' '}
            {roleLabel(workspace.role)}
          </p>
        )}
      </div>
      <Link to="/parametres/equipe" className="font-semibold text-accent">
        Voir l’équipe
      </Link>
      <HealthStatus />
    </div>
  )
}
