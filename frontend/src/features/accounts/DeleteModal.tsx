import { useState, type ReactNode, type SyntheticEvent } from 'react'

import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Notice } from '@/components/ui/Notice'

interface DeleteModalProps {
  title: string
  /** Texte à recopier pour confirmer. */
  expected: string
  action: string
  error: Error | null
  pending: boolean
  onConfirm: () => void
  onClose: () => void
  children: ReactNode
}

/** Confirmation d’une suppression définitive : il faut recopier un texte pour l’activer. */
export function DeleteModal({
  title,
  expected,
  action,
  error,
  pending,
  onConfirm,
  onClose,
  children,
}: DeleteModalProps) {
  const [typed, setTyped] = useState('')
  const confirmed = typed.trim() === expected.trim()

  function submit(event: SyntheticEvent) {
    event.preventDefault()
    if (confirmed) onConfirm()
  }

  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-5">
        {error && <Notice tone="error">{error.message}</Notice>}
        <div className="flex flex-col gap-3 text-sm text-t2">{children}</div>
        <Field
          label={`Pour confirmer, recopiez : ${expected}`}
          value={typed}
          autoComplete="off"
          onChange={(event) => {
            setTyped(event.target.value)
          }}
        />
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button type="submit" variant="danger" disabled={!confirmed || pending}>
            {pending ? 'Suppression…' : action}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
