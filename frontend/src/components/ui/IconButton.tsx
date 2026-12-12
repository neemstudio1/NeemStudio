import type { ButtonHTMLAttributes } from 'react'

import { Icon, type IconName } from './Icon'

type Size = 'sm' | 'md' | 'lg'

const SIZES: Record<Size, { box: string; icon: number }> = {
  sm: { box: 'size-[30px] rounded-[9px]', icon: 15 },
  md: { box: 'size-9 rounded-control', icon: 17 },
  lg: { box: 'size-11 rounded-xl', icon: 19 },
}

interface IconButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'aria-label'> {
  icon: IconName
  /** Libellé lu par les lecteurs d'écran et affiché au survol : obligatoire. */
  label: string
  size?: Size
  /** « framed » : bouton bordé de la barre du haut ; « quiet » : sans fond. */
  tone?: 'framed' | 'quiet'
}

export function IconButton({
  icon,
  label,
  size = 'md',
  tone = 'framed',
  type = 'button',
  className = '',
  children,
  ...props
}: IconButtonProps) {
  const toneClass =
    tone === 'framed'
      ? 'border border-(--card-line) bg-(--ctl) hover:bg-(--ctl-h)'
      : 'hover:bg-hover'
  return (
    <button
      type={type}
      aria-label={label}
      title={label}
      className={`relative inline-flex shrink-0 items-center justify-center text-t2 transition-colors hover:text-t1 disabled:pointer-events-none disabled:opacity-50 ${SIZES[size].box} ${toneClass} ${className}`}
      {...props}
    >
      <Icon name={icon} size={SIZES[size].icon} />
      {children}
    </button>
  )
}
