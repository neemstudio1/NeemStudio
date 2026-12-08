import type { ReactNode } from 'react'

type Tone = 'ok' | 'error' | 'pending'

const TONES: Record<Tone, string> = {
  ok: 'bg-emerald-500/10 text-emerald-400 ring-emerald-500/30',
  error: 'bg-red-500/10 text-red-400 ring-red-500/30',
  pending: 'bg-neutral-500/10 text-neutral-400 ring-neutral-500/30',
}

export function StatusBadge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span
      role="status"
      className={`inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-sm font-medium ring-1 ${TONES[tone]}`}
    >
      <span className="size-2 rounded-full bg-current" aria-hidden="true" />
      {children}
    </span>
  )
}
