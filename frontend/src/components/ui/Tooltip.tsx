import { cloneElement, useId, useState, type ReactElement } from 'react'

interface TooltipProps {
  label: string
  /** Un seul élément focalisable (bouton, lien). */
  children: ReactElement<{ 'aria-describedby'?: string }>
  side?: 'top' | 'bottom'
}

/**
 * Info-bulle au survol et au focus clavier ; Échap la masque.
 * Complète un libellé, ne le remplace jamais (l'élément garde son propre nom accessible).
 */
export function Tooltip({ label, children, side = 'bottom' }: TooltipProps) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const show = () => {
    setOpen(true)
  }
  const hide = () => {
    setOpen(false)
  }

  return (
    <span
      className="relative inline-flex"
      onPointerEnter={show}
      onPointerLeave={hide}
      onFocus={show}
      onBlur={hide}
      onKeyDown={(event) => {
        if (event.key === 'Escape') hide()
      }}
    >
      {cloneElement(children, { 'aria-describedby': id })}
      <span
        id={id}
        role="tooltip"
        hidden={!open}
        className={`pointer-events-none absolute left-1/2 z-50 -translate-x-1/2 rounded-lg bg-(--tip) px-2 py-1 text-xs font-medium whitespace-nowrap text-white shadow-lg ${
          side === 'top' ? 'bottom-full mb-2' : 'top-full mt-2'
        } animate-fade`}
      >
        {label}
      </span>
    </span>
  )
}
