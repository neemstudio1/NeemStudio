import { StatusBadge } from '@/components/ui/StatusBadge'

import { useHealth } from './api'

export function HealthStatus() {
  const { data, error, isPending } = useHealth()

  if (isPending) return <StatusBadge tone="pending">Connexion à l’API…</StatusBadge>
  if (error) return <StatusBadge tone="error">API injoignable — {error.message}</StatusBadge>
  return <StatusBadge tone="ok">API OK · v{data.version}</StatusBadge>
}
