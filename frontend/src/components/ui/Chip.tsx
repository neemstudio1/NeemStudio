import type { ButtonHTMLAttributes } from 'react'

import { Icon, type IconName } from './Icon'

interface ChipProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  selected?: boolean
  icon?: IconName
}

/** Puce de filtre ou de choix ; sélection = contour fin de la couleur de repère. */
export function Chip({ selected = false, icon, className = '', children, ...props }: ChipProps) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      className={`inline-flex h-[30px] shrink-0 items-center gap-1.5 rounded-lg border px-3 text-[13px] font-medium whitespace-nowrap transition-colors ${
        selected
          ? 'border-mark bg-(--chip-on) text-t1 shadow-[inset_0_0_0_1px_var(--mark)]'
          : 'border-(--chip-line) bg-(--chip) text-t2 hover:border-(--chip-h-line) hover:bg-(--chip-h) hover:text-t1'
      } ${className}`}
      {...props}
    >
      {icon && <Icon name={icon} size={14} />}
      {children}
    </button>
  )
}
