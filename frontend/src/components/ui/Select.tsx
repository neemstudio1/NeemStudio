import type { SelectHTMLAttributes } from 'react'

import { Icon } from './Icon'
import { fieldClass } from './Input'

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  options: readonly { value: string; label: string }[]
}

/** Liste native (clavier, mobile et lecteurs d'écran gérés par le navigateur), habillée. */
export function Select({ options, className = '', ...props }: SelectProps) {
  return (
    <span className={`relative inline-flex ${className}`}>
      <select className={`h-10 appearance-none pr-9 ${fieldClass}`} {...props}>
        {options.map(({ value, label }) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>
      <Icon
        name="chev"
        size={14}
        className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-t3"
      />
    </span>
  )
}
