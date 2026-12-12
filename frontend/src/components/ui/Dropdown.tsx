import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

import { Icon, type IconName } from './Icon'

interface DropdownProps {
  /** Nom accessible du bouton (utile si le déclencheur n'a pas de texte). */
  label?: string
  trigger: ReactNode
  align?: 'left' | 'right'
  triggerClassName?: string | ((open: boolean) => string)
  panelClassName?: string
  children: (close: () => void) => ReactNode
}

/**
 * Bouton qui ouvre un panneau en verre (menus, sélecteurs) ; se ferme au clic extérieur,
 * avec Échap (le focus revient au bouton) et quand le focus quitte le menu.
 */
export function Dropdown({
  label,
  trigger,
  align = 'left',
  triggerClassName = 'flex items-center gap-2 rounded-full',
  panelClassName = 'w-64',
  children,
}: DropdownProps) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    const onPointer = (event: PointerEvent) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      setOpen(false)
      button.current?.focus()
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const close = () => {
    setOpen(false)
  }

  return (
    <div
      ref={root}
      className="relative"
      onBlur={(event) => {
        if (!(event.relatedTarget instanceof Node) || !root.current?.contains(event.relatedTarget))
          setOpen(false)
      }}
    >
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={() => {
          setOpen((value) => !value)
        }}
        className={
          typeof triggerClassName === 'function' ? triggerClassName(open) : triggerClassName
        }
      >
        {trigger}
      </button>
      {open && (
        <div
          className={`glass absolute top-full z-50 mt-2 max-h-[min(480px,75vh)] animate-pop overflow-auto rounded-tile p-1.5 ${align === 'right' ? 'right-0' : 'left-0'} ${panelClassName}`}
        >
          {children(close)}
        </div>
      )}
    </div>
  )
}

const itemClass =
  'flex min-h-9 w-full items-center gap-2.5 rounded-control px-2.5 py-1.5 text-left text-sm text-t1 transition-colors hover:bg-hover aria-[current]:bg-hover'

interface DropdownItemProps {
  icon?: IconName
  children: ReactNode
  description?: string | undefined
  onSelect?: () => void
  /** Lien interne : rend un <Link>. */
  to?: string
  current?: boolean
}

export function DropdownItem({
  icon,
  children,
  description,
  onSelect,
  to,
  current,
}: DropdownItemProps) {
  const content = (
    <>
      {icon && <Icon name={icon} size={17} className="shrink-0 text-t3" />}
      <span className="flex min-w-0 flex-col">
        <span className="truncate">{children}</span>
        {description && <span className="text-xs text-t3">{description}</span>}
      </span>
    </>
  )
  if (to)
    return (
      <Link
        to={to}
        onClick={onSelect}
        aria-current={current ? 'page' : undefined}
        className={itemClass}
      >
        {content}
      </Link>
    )
  return (
    <button type="button" onClick={onSelect} className={itemClass}>
      {content}
    </button>
  )
}
