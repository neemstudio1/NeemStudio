import { useEffect, useId, useRef, type ReactNode } from 'react'

import { IconButton } from './IconButton'

interface ModalProps {
  title: string
  onClose: () => void
  children: ReactNode
  size?: 'sm' | 'md' | 'lg'
}

const SIZES = { sm: 'max-w-md', md: 'max-w-xl', lg: 'max-w-[720px]' }

/** Fenêtre modale native : focus piégé, Échap et retour du focus gérés par le navigateur. */
export function Modal({ title, onClose, children, size = 'sm' }: ModalProps) {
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
      className={`glass m-auto max-h-[90vh] w-[calc(100%-2rem)] animate-pop rounded-modal p-6 text-t1 backdrop:bg-(--scrim) ${SIZES[size]}`}
    >
      <div className="mb-5 flex items-start justify-between gap-4">
        <h2 id={titleId} className="text-xl font-semibold tracking-tight">
          {title}
        </h2>
        <IconButton icon="x" label="Fermer" size="sm" tone="quiet" onClick={onClose} />
      </div>
      {children}
    </dialog>
  )
}
