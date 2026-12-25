import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Field, TextareaField } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Notice } from '@/components/ui/Notice'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { Select } from '@/components/ui/Select'
import { useJobs, type Job } from '@/features/jobs/api'

import { CREATE_COST, useCreateTalent, type Gender, type TalentRequest } from './api'

const GENDERS = [
  { value: '', label: 'Au choix de l’IA' },
  { value: 'female', label: 'Femme' },
  { value: 'male', label: 'Homme' },
] as const

interface CreateTalentModalProps {
  /** Projet d'où vient la demande (étape Casting) : ses consignes de Studio guident l'IA. */
  projectId?: string
  onClose: () => void
  /** Talent prêt : son id. */
  onCreated: (talentId: string) => void
}

/** « Créer un talent · 6 crédits » : une description, puis le suivi de la génération
 * (fiche, portrait, 4 vues, 3 voix). En cas d'échec, rien n'est débité. */
export function CreateTalentModal({ projectId, onClose, onCreated }: CreateTalentModalProps) {
  const create = useCreateTalent()
  const [description, setDescription] = useState('')
  const [gender, setGender] = useState<Gender | ''>('')
  const [age, setAge] = useState('')
  const [city, setCity] = useState('')
  const [jobId, setJobId] = useState<string | null>(null)
  const job = useFollowedJob(jobId, create.data)

  const empty = !description.trim() && !gender && !age && !city.trim()
  const submit = () => {
    const request: TalentRequest = {
      ...(description.trim() ? { description: description.trim() } : {}),
      ...(gender ? { gender } : {}),
      ...(age ? { age: Number(age) } : {}),
      ...(city.trim() ? { city: city.trim() } : {}),
      ...(projectId ? { project_id: projectId } : {}),
    }
    create.mutate(request, {
      onSuccess: (created) => {
        setJobId(created.id)
      },
    })
  }

  if (job?.status === 'succeeded' && job.result_id) {
    const talentId = job.result_id
    return (
      <Modal title="Talent créé" onClose={onClose}>
        <p className="text-sm text-t2">
          Le portrait, la fiche personnage et 3 voix proposées sont prêts. {CREATE_COST} crédits ont
          été débités.
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Fermer
          </Button>
          <Button
            onClick={() => {
              onCreated(talentId)
            }}
          >
            Voir le talent
          </Button>
        </div>
      </Modal>
    )
  }

  if (job) {
    const failed = job.status === 'failed' || job.status === 'cancelled'
    return (
      <Modal title="Création du talent" onClose={onClose}>
        {failed ? (
          <Notice tone="error">
            <b className="font-semibold">Le talent n’a pas pu être créé.</b>{' '}
            {job.error_message ?? 'Relancez la création.'} Rien n’a été débité.
          </Notice>
        ) : (
          <div className="flex flex-col gap-3">
            <ProgressBar
              value={job.progress}
              label={job.progress_message ?? 'En file d’attente…'}
            />
            <p className="text-xs text-t3">
              Comptez une à deux minutes. Vous pouvez fermer cette fenêtre : le talent apparaîtra
              dans la bibliothèque dès qu’il sera prêt.
            </p>
          </div>
        )}
        <div className="mt-5 flex justify-end gap-2">
          {failed && (
            <Button
              variant="ghost"
              onClick={() => {
                setJobId(null)
                create.reset()
              }}
            >
              Modifier la demande
            </Button>
          )}
          <Button variant={failed ? 'primary' : 'ghost'} onClick={onClose}>
            Fermer
          </Button>
        </div>
      </Modal>
    )
  }

  return (
    <Modal title="Créer un talent" onClose={onClose} size="md">
      <form
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault()
          submit()
        }}
      >
        <TextareaField
          label="Décrivez le personnage"
          hint="Âge, ville, métier, style, caractère… L’IA complète le reste."
          placeholder="Femme de 28 ans, coiffeuse à Cotonou, joyeuse, pagne coloré"
          rows={3}
          maxLength={600}
          value={description}
          onChange={(event) => {
            setDescription(event.target.value)
          }}
        />
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="font-medium">Genre</span>
            <Select
              aria-label="Genre"
              options={GENDERS}
              value={gender}
              onChange={(event) => {
                setGender(event.target.value as Gender | '')
              }}
            />
          </label>
          <Field
            label="Âge"
            type="number"
            min={16}
            max={99}
            inputMode="numeric"
            value={age}
            onChange={(event) => {
              setAge(event.target.value)
            }}
          />
          <Field
            label="Ville"
            maxLength={80}
            value={city}
            onChange={(event) => {
              setCity(event.target.value)
            }}
          />
        </div>
        <p className="rounded-tile bg-panel-2 px-3 py-2.5 text-xs text-t2">
          Vous recevrez un portrait, une fiche personnage (face, trois-quarts, profil, en pied) et 3
          voix proposées. Le talent reste privé à votre espace. Si la création échoue, rien n’est
          débité.
        </p>
        {create.isError && <Notice tone="error">{create.error.message}</Notice>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button type="submit" icon="spark" disabled={empty || create.isPending}>
            Créer · {CREATE_COST} crédits
          </Button>
        </div>
      </form>
    </Modal>
  )
}

/** Le job lancé, tenu à jour en direct (liste des jobs de l'espace). */
function useFollowedJob(id: string | null, created: Job | undefined): Job | null {
  const { data: jobs = [] } = useJobs()
  if (id === null) return null
  const live = jobs.find((item) => item.id === id)
  if (live) return live
  return created?.id === id ? created : null
}
