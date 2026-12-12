import type { ReactNode } from 'react'

export type BadgeVariant = 'new' | 'top' | 'demo' | 'code' | 'ok' | 'warn' | 'err' | 'neutral'

const VARIANTS: Record<BadgeVariant, string> = {
  // « New » : jaune la nuit, violet pâle le jour
  new: 'bg-(--badge-new) text-(--badge-new-ink) font-bold',
  top: 'bg-(--badge-top) text-t1',
  // « Démo » : pointillés — signale une donnée fictive (règle d'honnêteté produit)
  demo: 'border border-dashed border-t3/60 text-t3',
  code: 'font-mono border border-white/14 bg-black/55 text-white backdrop-blur-sm',
  ok: 'bg-ok/12 text-ok',
  warn: 'bg-warn/12 text-warn',
  err: 'bg-err/12 text-err',
  neutral: 'bg-s3 text-t2',
}

export function Badge({
  variant = 'neutral',
  children,
  className = '',
}: {
  variant?: BadgeVariant
  children: ReactNode
  className?: string
}) {
  return (
    <span
      className={`inline-flex h-[18px] shrink-0 items-center gap-1 rounded-badge px-1.5 text-[11px] leading-none font-semibold whitespace-nowrap ${VARIANTS[variant]} ${className}`}
    >
      {children}
    </span>
  )
}
