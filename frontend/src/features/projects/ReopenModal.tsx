import { Button } from '@/components/ui/Button'
import { Icon } from '@/components/ui/Icon'
import { Modal } from '@/components/ui/Modal'
import { toast } from '@/components/ui/toastStore'

import { useStepAction, type Project, type ProjectStepState } from './api'

interface ReopenModalProps {
  project: Project
  step: ProjectStepState
  onClose: () => void
  /** Suite à donner une fois l'étape rouverte. */
  onReopened?: () => void
}

/** Confirmation avant de rouvrir une étape : liste les étapes validées qui seront à refaire. */
export function ReopenModal({ project, step, onClose, onReopened }: ReopenModalProps) {
  const reopen = useStepAction(project.id, 'reopen')
  const following = project.steps
    .slice(project.steps.findIndex((item) => item.key === step.key) + 1)
    .filter((item) => item.status === 'done')
  return (
    <Modal title={`Modifier « ${step.label} » ?`} onClose={onClose}>
      <div className="flex flex-col gap-4 text-sm text-t2">
        {following.length > 0 ? (
          <>
            <p>Ces étapes déjà validées repasseront « à faire » :</p>
            <ul aria-label="Étapes à refaire" className="flex flex-col gap-1.5 text-t1">
              {following.map((item) => (
                <li key={item.key} className="flex items-center gap-2">
                  <Icon name="refresh" size={14} className="text-warn" />
                  {item.label}
                </li>
              ))}
            </ul>
            <p>Vos saisies sont gardées : vous n’aurez qu’à les vérifier et les valider.</p>
          </>
        ) : (
          <p>L’étape repassera « à faire ». Votre saisie est gardée.</p>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button
            disabled={reopen.isPending}
            onClick={() => {
              reopen.mutate(step.key, {
                onSuccess: () => {
                  onReopened?.()
                  onClose()
                },
                onError: (error) => {
                  toast(error.message, 'err')
                },
              })
            }}
          >
            Modifier l’étape
          </Button>
        </div>
      </div>
    </Modal>
  )
}
