import { useEffect, useRef, useState, type ReactNode } from 'react'

interface MenuProps {
  label: string
  trigger: ReactNode
  align?: 'left' | 'right'
  children: (close: () => void) => ReactNode
}

/** Bouton qui ouvre un panneau ; se ferme au clic extérieur et avec Échap. */
export function Menu({ label, trigger, align = 'left', children }: MenuProps) {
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
    <div ref={root} className="relative">
      <button
        ref={button}
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={() => {
          setOpen((value) => !value)
        }}
        className="flex items-center gap-2 rounded-full"
      >
        {trigger}
      </button>
      {open && (
        <div
          className={`absolute top-full z-20 mt-2 w-64 rounded-2xl border border-line bg-panel p-2 shadow-2xl ${align === 'right' ? 'right-0' : 'left-0'}`}
        >
          {children(close)}
        </div>
      )}
    </div>
  )
}
