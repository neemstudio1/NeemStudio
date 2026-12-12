import { useEffect, useId, useRef, type ReactNode } from 'react'

import { IconButton } from './IconButton'

interface DrawerProps {
  title: string
  onClose: () => void
  children: ReactNode
  side?: 'right' | 'left'
}

/** Tiroir latéral (détail d'un élément, menu mobile) ; mêmes garanties que Modal. */
export function Drawer({ title, onClose, children, side = 'right' }: DrawerProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const element = dialog.current
    element?.showModal()
    return () => {
      element?.close()
    }
  }, [])

  return (
    <dialog
      ref={dialog}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      onClick={(event) => {
        // clic sur le voile (hors du panneau) : on ferme
        if (event.target === event.currentTarget) onClose()
      }}
      className={`glass fixed inset-y-0 m-0 h-dvh max-h-none w-[min(560px,100vw)] max-w-none overflow-auto rounded-none p-0 text-t1 backdrop:bg-(--scrim) backdrop:animate-fade ${
        side === 'right'
          ? 'right-0 left-auto animate-slide-in border-y-0 border-r-0'
          : 'right-auto left-0 animate-slide-in-left border-y-0 border-l-0'
      }`}
    >
      <div className="flex min-h-full flex-col">
        <div className="sticky top-0 flex items-center justify-between gap-4 px-5 py-4">
          <h2 id={titleId} className="text-lg font-semibold tracking-tight">
            {title}
          </h2>
          <IconButton icon="x" label="Fermer" size="sm" tone="quiet" onClick={onClose} />
        </div>
        <div className="flex-1 px-5 pb-6">{children}</div>
      </div>
    </dialog>
  )
}
