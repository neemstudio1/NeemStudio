import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Dropdown, DropdownItem } from '@/components/ui/Dropdown'
import { Icon } from '@/components/ui/Icon'
import { Modal } from '@/components/ui/Modal'
import { toast } from '@/components/ui/toastStore'

import { useDeleteProject, useDuplicateProject, type ProjectSummary } from './api'
import { projectUrl } from './steps'

const onError = (error: Error) => {
  toast(error.message, 'err')
}

export function ProjectMenu({ project }: { project: ProjectSummary }) {
  const duplicate = useDuplicateProject()
  const remove = useDeleteProject()
  const [confirming, setConfirming] = useState(false)
  const cancel = () => {
    setConfirming(false)
  }

  // mutateAsync : après une suppression, la carte disparaît avant la fin de mutate().
  const onDelete = async () => {
    try {
      await remove.mutateAsync(project.id)
      toast('Projet supprimé', 'ok')
    } catch (error) {
      onError(error instanceof Error ? error : new Error('La suppression a échoué.'))
    }
  }

  return (
    <div className="relative z-10">
      <Dropdown
        label={`Actions pour ${project.name}`}
        align="right"
        triggerClassName="grid size-[30px] place-items-center rounded-control text-t2 hover:bg-hover hover:text-t1"
        panelClassName="w-44"
        trigger={<Icon name="more" size={16} />}
      >
        {(close) => (
          <>
            <DropdownItem icon="folder" to={projectUrl(project.id, project.current_step)}>
              Ouvrir
            </DropdownItem>
            <DropdownItem
              icon="copy"
              onSelect={() => {
                close()
                duplicate.mutate(project.id, {
                  onSuccess: (copy) => {
                    toast(`« ${copy.name} » créé`, 'ok')
                  },
                  onError,
                })
              }}
            >
              Dupliquer
            </DropdownItem>
            <DropdownItem
              icon="trash"
              onSelect={() => {
                close()
                setConfirming(true)
              }}
            >
              Supprimer
            </DropdownItem>
          </>
        )}
      </Dropdown>
      {confirming && (
        <Modal title="Supprimer ce projet ?" onClose={cancel}>
          <p className="mb-5 text-sm text-t2">
            « {project.name} » disparaîtra pour toute l’équipe.
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={cancel}>
              Annuler
            </Button>
            <Button variant="danger" disabled={remove.isPending} onClick={() => void onDelete()}>
              Supprimer
            </Button>
          </div>
        </Modal>
      )}
    </div>
  )
}
