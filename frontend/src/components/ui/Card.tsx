import type { HTMLAttributes } from 'react'

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  /** « panel » : carte standard ; « inset » : sous-zone de réglages, plus claire, sans bordure. */
  tone?: 'panel' | 'inset'
  padding?: 'none' | 'sm' | 'md' | 'lg'
}

const PADDING = { none: '', sm: 'p-3', md: 'p-5', lg: 'p-6' }

/** Surface pleine (jamais de verre) : les zones de travail. */
export function Card({ tone = 'panel', padding = 'md', className = '', ...props }: CardProps) {
  const toneClass =
    tone === 'panel'
      ? 'rounded-card border border-(--card-line) bg-panel'
      : 'rounded-tile bg-panel-2'
  return <div className={`${toneClass} ${PADDING[padding]} ${className}`} {...props} />
}
