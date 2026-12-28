import { useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { useCast, useSetVoices } from '@/features/casting/api'
import { useStudios } from '@/features/catalog/api'
import { CatalogImage } from '@/features/catalog/CatalogImage'
import { CASTING_LABEL } from '@/features/catalog/labels'
import {
  IN_PROGRESS,
  useCreateProject,
  useProjects,
  type ProjectSummary,
} from '@/features/projects/api'
import { projectUrl } from '@/features/projects/steps'

import type { Voice } from './api'
import { splitName } from './labels'
import { VoiceDetail } from './VoiceDetail'

export type UseMode = 'new' | 'existing'

const MODES = [
  { value: 'new', label: 'Nouveau projet' },
  { value: 'existing', label: 'Projet en cours' },
] as const

const choice =
  'flex w-full items-center gap-3 rounded-tile border border-(--card-line) bg-panel p-2.5 text-left transition-colors hover:border-line-2 disabled:opacity-60'

const failed = (error: Error) => {
  toast(error.message, 'err')
}

/** « Utiliser cette voix » : dans un nouveau projet, ou dans un projet en cours. */
export function UseVoiceModal({
  voice,
  initialMode,
  onClose,
}: {
  voice: Voice
  initialMode: UseMode
  onClose: () => void
}) {
  const [mode, setMode] = useState<UseMode>(initialMode)
  return (
    <Modal title={`Utiliser la voix « ${splitName(voice.name).name} »`} onClose={onClose} size="lg">
      <div className="flex flex-col gap-4">
        <div className="xl:hidden">
          <VoiceDetail voice={voice} />
        </div>
        <SegmentedControl
          label="Où utiliser cette voix"
          options={MODES}
          value={mode}
          onChange={setMode}
          className="self-start"
        />
        {mode === 'new' ? <NewProject voice={voice} /> : <ExistingProject voice={voice} />}
      </div>
    </Modal>
  )
}

function Loading() {
  return (
    <div className="flex flex-col gap-2" aria-label="Chargement">
      <Skeleton className="h-16 w-full rounded-tile" />
      <Skeleton className="h-16 w-full rounded-tile" />
    </div>
  )
}

function NewProject({ voice }: { voice: Voice }) {
  const { data: studios, isError } = useStudios()
  const create = useCreateProject()
  const navigate = useNavigate()
  if (isError) return <p className="text-sm text-t2">Les Studios n’ont pas pu être chargés.</p>
  if (!studios) return <Loading />
  return (
    <>
      <p className="text-sm text-t2">
        Choisissez le Studio : le projet s’ouvre avec cette voix sur le premier rôle. Vous pourrez
        la changer au Casting.
      </p>
      <ul aria-label="Studios" className="grid gap-2 sm:grid-cols-2">
        {studios.map((studio) => (
          <li key={studio.id}>
            <button
              type="button"
              disabled={create.isPending}
              className={choice}
              onClick={() => {
                create.mutate(
                  { studioId: studio.id, voiceId: voice.id },
                  {
                    onSuccess: (project) =>
                      void navigate(projectUrl(project.id, project.current_step)),
                    onError: failed,
                  },
                )
              }}
            >
              <CatalogImage src={studio.image_url} className="size-12 shrink-0 rounded-control" />
              <span className="min-w-0">
                <b className="block truncate text-sm font-semibold">{studio.name}</b>
                <span className="block truncate text-xs text-t3">
                  {CASTING_LABEL[studio.profile.casting]} · {studio.profile.script_label}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </>
  )
}

function ExistingProject({ voice }: { voice: Voice }) {
  const projects = useProjects(IN_PROGRESS, '')
  const [project, setProject] = useState<ProjectSummary | null>(null)
  const items = projects.data?.pages.flatMap((page) => page.items) ?? []
  if (project)
    return (
      <ChooseRole
        voice={voice}
        project={project}
        onBack={() => {
          setProject(null)
        }}
      />
    )
  if (projects.isError)
    return <p className="text-sm text-t2">Les projets n’ont pas pu être chargés.</p>
  if (projects.isPending) return <Loading />
  if (items.length === 0)
    return <p className="text-sm text-t2">Aucun projet en cours dans cet espace.</p>
  return (
    <>
      <ul aria-label="Projets en cours" className="flex flex-col gap-2">
        {items.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={choice}
              onClick={() => {
                setProject(item)
              }}
            >
              <CatalogImage
                src={item.cover_url ?? item.studio.image_url}
                className="size-12 shrink-0 rounded-control"
              />
              <span className="min-w-0">
                <b className="block truncate text-sm font-semibold">{item.name}</b>
                <span className="block truncate text-xs text-t3">
                  {item.studio.name} · {item.current_step_label}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
      {projects.hasNextPage && (
        <Button
          variant="ghost"
          className="self-center"
          disabled={projects.isFetchingNextPage}
          onClick={() => void projects.fetchNextPage()}
        >
          Afficher plus de projets
        </Button>
      )}
    </>
  )
}

function ChooseRole({
  voice,
  project,
  onBack,
}: {
  voice: Voice
  project: ProjectSummary
  onBack: () => void
}) {
  const { data: step, isError } = useCast(project.id)
  const setVoices = useSetVoices(project.id)
  const navigate = useNavigate()
  const { name } = splitName(voice.name)
  return (
    <>
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="sm" icon="left" onClick={onBack}>
          Projets
        </Button>
        <p className="min-w-0 truncate text-sm text-t2">Pour quel rôle de « {project.name} » ?</p>
      </div>
      {isError ? (
        <p className="text-sm text-t2">Les rôles n’ont pas pu être chargés.</p>
      ) : !step ? (
        <Loading />
      ) : (
        <ul aria-label="Rôles" className="flex flex-col gap-2">
          {step.roles.map((role) => (
            <li key={role.key}>
              <button
                type="button"
                className={choice}
                disabled={setVoices.isPending}
                onClick={() => {
                  setVoices.mutate(
                    { [role.key]: voice.id },
                    {
                      onSuccess: () => {
                        toast(`Voix « ${name} » ajoutée à « ${project.name} »`, 'ok')
                        void navigate(projectUrl(project.id, project.current_step))
                      },
                      onError: failed,
                    },
                  )
                }}
              >
                <span className="min-w-0">
                  <b className="block text-sm font-semibold">{role.label}</b>
                  <span className="block truncate text-xs text-t3">
                    {role.voice
                      ? `Remplace la voix « ${splitName(role.voice.name).name} »`
                      : 'Pas encore de voix'}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
