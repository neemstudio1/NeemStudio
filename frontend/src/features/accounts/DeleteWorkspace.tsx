import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { toast } from '@/components/ui/toastStore'

import { useDeleteWorkspace, type WorkspaceSummary } from './api'
import { DeleteModal } from './DeleteModal'

/** Réservé au propriétaire de l’espace. */
export function DeleteWorkspace({ workspace }: { workspace: WorkspaceSummary }) {
  const remove = useDeleteWorkspace(workspace.id)
  const [open, setOpen] = useState(false)

  return (
    <section aria-labelledby="delete-title" className="flex flex-col gap-3">
      <h2 id="delete-title" className="text-sm font-medium text-t2">
        Supprimer l’espace
      </h2>
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-card border border-(--card-line) bg-panel p-4">
        <p className="min-w-60 flex-1 text-sm text-t2">
          Les projets, les médias et les accès de toute l’équipe seront effacés définitivement.
        </p>
        <Button
          variant="danger"
          onClick={() => {
            setOpen(true)
          }}
        >
          Supprimer l’espace
        </Button>
      </div>
      {open && (
        <DeleteModal
          title="Supprimer l’espace ?"
          expected={workspace.name}
          action="Supprimer définitivement"
          error={remove.error}
          pending={remove.isPending}
          onClose={() => {
            setOpen(false)
          }}
          onConfirm={() => {
            // mutateAsync : la page a disparu avec l’espace quand la réponse arrive.
            void remove.mutateAsync().then(
              () => {
                toast(`L’espace « ${workspace.name} » est supprimé.`)
              },
              () => undefined, // l’erreur s’affiche dans la fenêtre
            )
          }}
        >
          <p>
            Les projets, les médias et les invitations de « {workspace.name} » seront effacés, et
            tous ses membres perdront leur accès. C’est irréversible.
          </p>
        </DeleteModal>
      )}
    </section>
  )
}
