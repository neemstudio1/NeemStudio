import { useState, type SyntheticEvent } from 'react'

import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Notice } from '@/components/ui/Notice'
import { Select } from '@/components/ui/Select'

import { useInvite, type AssignableRole, type WorkspaceSummary } from './api'
import { emailSentMessage } from './messages'
import { isRole, ROLES } from './roles'

interface InviteModalProps {
  workspace: WorkspaceSummary
  onClose: () => void
}

export function InviteModal({ workspace, onClose }: InviteModalProps) {
  const invite = useInvite(workspace.id)
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<AssignableRole>('creative')

  function submit(event: SyntheticEvent) {
    event.preventDefault()
    invite.mutate({ email: email.trim(), role })
  }

  if (invite.data) {
    return (
      <Modal title="Invitation créée" onClose={onClose}>
        <div className="flex flex-col gap-5">
          <Notice tone="success">{emailSentMessage(invite.data)}</Notice>
          <Button className="self-end" onClick={onClose}>
            Fermer
          </Button>
        </div>
      </Modal>
    )
  }

  return (
    <Modal title={`Inviter dans « ${workspace.name} »`} onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        {invite.error && <Notice tone="error">{invite.error.message}</Notice>}
        <Field
          label="E-mail"
          type="email"
          value={email}
          required
          autoFocus
          onChange={(event) => {
            setEmail(event.target.value)
          }}
        />
        <label className="flex flex-col gap-1.5 text-sm font-medium text-t2">
          Rôle
          <Select
            value={role}
            options={ROLES}
            onChange={({ target }) => {
              if (isRole(target.value)) setRole(target.value)
            }}
          />
          <span className="text-xs font-normal text-t3">
            {ROLES.find(({ value }) => value === role)?.description}
          </span>
        </label>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button type="submit" disabled={invite.isPending}>
            {invite.isPending ? 'Envoi…' : 'Envoyer l’invitation'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
