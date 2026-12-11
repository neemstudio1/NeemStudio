import { useMe } from '@/features/accounts/api'
import { HealthStatus } from '@/features/health/HealthStatus'

export function HomePage() {
  const { data: me } = useMe()
  return (
    <div className="flex flex-col items-start gap-6">
      <h1 className="text-3xl font-semibold tracking-tight">
        Bonjour{me?.display_name ? ` ${me.display_name}` : ''}
      </h1>
      <section className="flex flex-col gap-2">
        <h2 className="text-sm font-medium text-ink-2">Vos espaces</h2>
        <ul className="flex flex-col gap-1">
          {me?.workspaces.map((workspace) => (
            <li key={workspace.id}>{workspace.name}</li>
          ))}
        </ul>
      </section>
      <HealthStatus />
    </div>
  )
}
