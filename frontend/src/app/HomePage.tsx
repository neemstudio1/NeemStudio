import { HealthStatus } from '@/features/health/HealthStatus'

export function HomePage() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-6 px-6 text-center">
      <h1 className="text-4xl font-semibold tracking-tight">NEEM STUDIO</h1>
      <p className="max-w-md text-neutral-400">Socle technique — page provisoire.</p>
      <HealthStatus />
    </main>
  )
}
