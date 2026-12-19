import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { useAuth } from '@/features/auth/useAuth'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import { useDeleteAccount, useMe } from './api'
import { DeleteModal } from './DeleteModal'

export function DeleteAccount() {
  const { data: me } = useMe()
  const { signOut } = useAuth()
  const remove = useDeleteAccount()
  const [open, setOpen] = useState(false)
  if (!me) return null
  const owned = me.workspaces.filter(({ role }) => role === 'owner')
  const joined = me.workspaces.length - owned.length

  return (
    <section aria-labelledby="account-title" className="flex flex-col gap-3">
      <h2 id="account-title" className="text-sm font-medium text-t2">
        Supprimer mon compte
      </h2>
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-card border border-(--card-line) bg-panel p-4">
        <p className="min-w-60 flex-1 text-sm text-t2">
          Votre compte et les espaces dont vous êtes propriétaire seront effacés définitivement.
        </p>
        <Button
          variant="danger"
          onClick={() => {
            setOpen(true)
          }}
        >
          Supprimer mon compte
        </Button>
      </div>
      {open && (
        <DeleteModal
          title="Supprimer votre compte ?"
          expected={me.email}
          action="Supprimer définitivement"
          error={remove.error}
          pending={remove.isPending}
          onClose={() => {
            setOpen(false)
          }}
          onConfirm={() => {
            remove.mutate(undefined, {
              onSuccess: () => {
                useActiveWorkspaceStore.getState().setWorkspaceId(null)
                void signOut()
              },
            })
          }}
        >
          <p>
            Ces espaces seront supprimés avec leurs projets et leurs médias, pour tous leurs membres
            :
          </p>
          <ul aria-label="Espaces supprimés" className="list-disc pl-5 font-medium text-t1">
            {owned.map(({ id, name }) => (
              <li key={id}>{name}</li>
            ))}
          </ul>
          {joined > 0 && (
            <p>Dans les espaces des autres, vous perdrez votre accès, mais votre travail reste.</p>
          )}
          <p>C’est irréversible.</p>
        </DeleteModal>
      )}
    </section>
  )
}
