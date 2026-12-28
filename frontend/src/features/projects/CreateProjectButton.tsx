import { useNavigate } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { toast } from '@/components/ui/toastStore'
import { useActiveWorkspace } from '@/features/accounts/api'
import { canWriteProjects } from '@/features/accounts/roles'

import { useCreateProject } from './api'
import { projectUrl } from './steps'

/** Crée un projet depuis un Studio et ouvre sa première étape. */
export function CreateProjectButton({ studioId }: { studioId: string }) {
  const workspace = useActiveWorkspace()
  const create = useCreateProject()
  const navigate = useNavigate()

  if (workspace && !canWriteProjects(workspace.role))
    return (
      <p className="text-[13px] text-t3">
        Votre rôle permet de consulter les projets, pas d’en créer.
      </p>
    )
  return (
    <Button
      size="lg"
      icon="plus"
      disabled={!workspace || create.isPending}
      onClick={() => {
        create.mutate(
          { studioId },
          {
            onSuccess: (project) => void navigate(projectUrl(project.id, project.current_step)),
            onError: (error) => {
              toast(error.message, 'err')
            },
          },
        )
      }}
    >
      Créer un projet
    </Button>
  )
}
