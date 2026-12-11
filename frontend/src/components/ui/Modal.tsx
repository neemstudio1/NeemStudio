import { useEffect, useId, useRef, type ReactNode } from 'react'

interface ModalProps {
  title: string
  onClose: () => void
  children: ReactNode
}

/** Fenêtre modale native : focus piégé et fermeture avec Échap gérés par le navigateur. */
export function Modal({ title, onClose, children }: ModalProps) {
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
      className="m-auto w-[calc(100%-2rem)] max-w-md rounded-3xl border border-line bg-panel p-6 text-ink backdrop:bg-black/60"
    >
      <h2 id={titleId} className="mb-5 text-xl font-semibold tracking-tight">
        {title}
      </h2>
      {children}
    </dialog>
  )
}
