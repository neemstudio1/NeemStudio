import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Field, TextareaField } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Notice } from '@/components/ui/Notice'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { Select } from '@/components/ui/Select'
import { toast } from '@/components/ui/toastStore'
import { useActiveWorkspace } from '@/features/accounts/api'
import { CatalogImage } from '@/features/catalog/CatalogImage'
import { ModelPicker } from '@/features/catalog/ModelPicker'
import { useModelChoice, type ModelChoice } from '@/features/catalog/useModelChoice'
import { isActive, useJobs, type Job } from '@/features/jobs/api'
import type { Media } from '@/features/media/api'
import { MediaDropzone } from '@/features/media/MediaDropzone'

import {
  refreshTalents,
  useApprovePortrait,
  useCreateTalent,
  useDeleteDraft,
  useRedrawPortrait,
  useTalent,
  type Gender,
  type Talent,
} from './api'

const DESCRIPTION_MAX = 600
/** Comme le serveur : une vraie personne en photo doit être majeure. */
const PHOTO_AGE_MIN = 18

type Source = 'text' | 'photo'
const SOURCES = [
  { value: 'text', label: 'Je le décris' },
  { value: 'photo', label: 'J’ai une photo' },
] as const

interface CreateTalentModalProps {
  /** Projet d'où vient la demande (étape Casting) : ses consignes de Studio guident l'IA. */
  projectId?: string
  /** Personnage déjà commencé : son portrait attend d'être gardé ou régénéré. */
  draftId?: string
  onClose: () => void
  /** Fiche complète prête et choisie : l'id du personnage. */
  onCreated: (talentId: string) => void
  /** Bouton final. */
  doneLabel: string
}

/** Créer un personnage : une description, un portrait à garder ou à régénérer, puis la fiche
 * complète. Avec une vraie photo, la fiche est faite directement. On peut fermer à tout moment :
 * le personnage commencé reste dans la liste, « À terminer ». */
export function CreateTalentModal({
  projectId,
  draftId,
  onClose,
  onCreated,
  doneLabel,
}: CreateTalentModalProps) {
  const [launched, setLaunched] = useState<Job | null>(null)
  const { data: jobs = [] } = useJobs()
  const job =
    jobs.find(({ id }) => id === launched?.id) ??
    launched ??
    // Fenêtre rouverte pendant une génération lancée plus tôt.
    jobs.find((item) => draftId && item.result_id === draftId && isActive(item))
  const refreshed = useRefreshed(job)
  const talentId = draftId ?? job?.result_id ?? null
  const { data: talent, isError } = useTalent(talentId)
  const failed = job?.status === 'failed' || job?.status === 'cancelled'
  const waiting = job !== undefined && !failed && !(job.status === 'succeeded' && refreshed)

  const title = waiting
    ? job.kind === 'talent.sheet'
      ? 'Création de la fiche complète'
      : 'Création du portrait'
    : talent
      ? talent.is_ready
        ? `La fiche de ${talent.name} est prête`
        : 'Gardez-vous ce portrait ?'
      : 'Créer un personnage'

  return (
    <Modal title={title} onClose={onClose} size={talent && !waiting ? 'lg' : 'md'}>
      {failed && (
        <div className="mb-4">
          <Notice tone="error">
            <b className="font-semibold">La génération n’a pas abouti.</b>{' '}
            {job.error_message ?? 'Relancez-la.'} Rien n’a été débité.
          </Notice>
        </div>
      )}
      {waiting && <Progress job={job} onClose={onClose} />}
      {/* Seulement cachée pendant la génération : en cas d'échec, la demande est toujours là. */}
      <div hidden={waiting}>
        {talentId === null ? (
          <CreateForm projectId={projectId} onLaunched={setLaunched} onClose={onClose} />
        ) : isError ? (
          <p className="text-sm text-t2">Ce personnage est introuvable.</p>
        ) : !talent ? (
          <ProgressBar value={100} label="Chargement du personnage…" />
        ) : talent.is_ready ? (
          <Ready
            talent={talent}
            doneLabel={doneLabel}
            onClose={onClose}
            onDone={() => {
              onCreated(talent.id)
            }}
          />
        ) : (
          <PortraitReview
            talent={talent}
            projectId={projectId}
            onLaunched={setLaunched}
            onClose={onClose}
          />
        )}
      </div>
    </Modal>
  )
}

/** Vrai quand les talents ont été relus après la fin du job : sans cela, l'ancien portrait
 * reviendrait un instant à l'écran. Ne dépend pas de la connexion en direct. */
function useRefreshed(job: Job | undefined): boolean {
  const queryClient = useQueryClient()
  const workspaceId = useActiveWorkspace()?.id ?? ''
  const [done, setDone] = useState<string | null>(null)
  const id = job?.status === 'succeeded' ? job.id : null
  useEffect(() => {
    if (id === null) return
    let current = true
    void refreshTalents(queryClient, workspaceId).finally(() => {
      if (current) setDone(id)
    })
    return () => {
      current = false
    }
  }, [id, queryClient, workspaceId])
  return id !== null && done === id
}

function Progress({ job, onClose }: { job: Job; onClose: () => void }) {
  return (
    <>
      <div className="flex flex-col gap-3">
        <ProgressBar value={job.progress} label={job.progress_message ?? 'En file d’attente…'} />
        <p className="text-xs text-t3">
          Comptez une à deux minutes. Vous pouvez fermer cette fenêtre : le personnage vous attendra
          dans la liste.
        </p>
      </div>
      <div className="mt-5 flex justify-end">
        <Button variant="ghost" onClick={onClose}>
          Fermer
        </Button>
      </div>
    </>
  )
}

function genders(auto: string) {
  return [
    { value: '', label: auto },
    { value: 'female', label: 'Femme' },
    { value: 'male', label: 'Homme' },
  ] as const
}

function CreateForm({
  projectId,
  onLaunched,
  onClose,
}: {
  projectId: string | undefined
  onLaunched: (job: Job) => void
  onClose: () => void
}) {
  const create = useCreateTalent()
  const portraitModel = useModelChoice('image')
  const sheetModel = useModelChoice('image_edit')
  const [source, setSource] = useState<Source>('text')
  const [photo, setPhoto] = useState<Media | null>(null)
  const [consent, setConsent] = useState(false)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [gender, setGender] = useState<Gender | ''>('')
  const [age, setAge] = useState('')
  const [city, setCity] = useState('')

  const fromPhoto = source === 'photo'
  const choice = fromPhoto ? sheetModel : portraitModel
  const complete = fromPhoto
    ? photo !== null && consent && gender !== '' && Number(age) >= PHOTO_AGE_MIN
    : [description, gender, age, city].some((value) => value.trim() !== '')

  const submit = () => {
    create.mutate(
      {
        ...(description.trim() ? { description: description.trim() } : {}),
        ...(gender ? { gender } : {}),
        ...(age ? { age: Number(age) } : {}),
        ...(city.trim() ? { city: city.trim() } : {}),
        ...(projectId ? { project_id: projectId } : {}),
        ...(choice.model ? { model_id: choice.model.id } : {}),
        ...(fromPhoto && photo ? { photo_id: photo.id, consent } : {}),
        ...(fromPhoto && name.trim() ? { name: name.trim() } : {}),
      },
      { onSuccess: onLaunched },
    )
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        submit()
      }}
    >
      <SegmentedControl
        label="Point de départ"
        options={SOURCES}
        value={source}
        onChange={setSource}
        className="self-start"
      />

      {fromPhoto &&
        (photo ? (
          <div className="flex items-center gap-4 rounded-tile bg-panel-2 p-3">
            <CatalogImage
              src={photo.url}
              className="aspect-[3/4] w-20 shrink-0 rounded-control [&_img]:object-[50%_20%]"
            />
            <div className="flex min-w-0 flex-col items-start gap-2">
              <b className="max-w-full truncate text-sm font-semibold">
                {photo.original_name ?? 'Photo'}
              </b>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setPhoto(null)
                  setConsent(false)
                }}
              >
                Changer de photo
              </Button>
            </div>
          </div>
        ) : (
          <MediaDropzone
            multiple={false}
            title="Importez une photo du visage, de face et bien éclairée"
            onUploaded={setPhoto}
          />
        ))}

      <TextareaField
        label={fromPhoto ? 'Parlez-nous de cette personne (facultatif)' : 'Décrivez le personnage'}
        hint={
          fromPhoto
            ? 'Métier, tenue, caractère… Son visage vient de la photo.'
            : 'Âge, ville, métier, tenue, caractère… L’IA complète le reste.'
        }
        placeholder={
          fromPhoto
            ? 'Coiffeuse, joyeuse, chemise blanche et jean'
            : 'Femme de 28 ans, coiffeuse à Cotonou, joyeuse, chemisier jaune'
        }
        rows={3}
        maxLength={DESCRIPTION_MAX}
        value={description}
        onChange={(event) => {
          setDescription(event.target.value)
        }}
      />
      <div className={`grid gap-3 ${fromPhoto ? 'sm:grid-cols-2' : 'sm:grid-cols-3'}`}>
        {fromPhoto && (
          <Field
            label="Nom (facultatif)"
            maxLength={80}
            value={name}
            onChange={(event) => {
              setName(event.target.value)
            }}
          />
        )}
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="text-[13px] font-medium text-t2">Genre</span>
          <Select
            aria-label="Genre"
            options={genders(fromPhoto ? 'À choisir' : 'Au choix de l’IA')}
            value={gender}
            onChange={(event) => {
              setGender(event.target.value as Gender | '')
            }}
          />
        </label>
        <Field
          label="Âge"
          type="number"
          min={fromPhoto ? PHOTO_AGE_MIN : 16}
          max={99}
          inputMode="numeric"
          value={age}
          onChange={(event) => {
            setAge(event.target.value)
          }}
        />
        <Field
          label={fromPhoto ? 'Ville (facultatif)' : 'Ville'}
          maxLength={80}
          value={city}
          onChange={(event) => {
            setCity(event.target.value)
          }}
        />
      </div>

      {fromPhoto && (
        <label className="flex cursor-pointer items-start gap-2.5 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 size-4 shrink-0 accent-(--mark)"
            checked={consent}
            onChange={(event) => {
              setConsent(event.target.checked)
            }}
          />
          <span>
            J’ai l’accord de cette personne
            <small className="block text-xs text-t3">
              Elle est majeure et accepte d’apparaître dans vos vidéos.
            </small>
          </span>
        </label>
      )}

      <p className="rounded-tile bg-panel-2 px-3 py-2.5 text-xs text-t2">
        {fromPhoto
          ? 'L’IA crée directement la fiche complète : la même personne de face, de profil et de dos.'
          : 'Vous recevez d’abord un portrait. Vous le gardez, et l’IA crée la fiche complète ; ou vous en demandez un autre.'}{' '}
        Le personnage reste privé à votre espace. Si la création échoue, rien n’est débité.
      </p>
      {create.isError && <Notice tone="error">{create.error.message}</Notice>}
      <ModelPicker choice={choice} className="w-full" />
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Annuler
        </Button>
        <Button
          type="submit"
          icon="spark"
          disabled={!complete || !choice.model || create.isPending}
        >
          {choice.withCost(fromPhoto ? 'Créer la fiche' : 'Créer le portrait')}
        </Button>
      </div>
    </form>
  )
}

/** Le portrait obtenu : « Garder » lance la fiche complète, « Régénérer » en dessine un autre. */
function PortraitReview({
  talent,
  projectId,
  onLaunched,
  onClose,
}: {
  talent: Talent
  projectId: string | undefined
  onLaunched: (job: Job) => void
  onClose: () => void
}) {
  const sheetModel = useModelChoice('image_edit')
  const portraitModel = useModelChoice('image')
  const approve = useApprovePortrait(talent.id)
  const redraw = useRedrawPortrait(talent.id)
  const remove = useDeleteDraft(talent.id)
  const [description, setDescription] = useState('')
  const [confirming, setConfirming] = useState(false)
  const busy = approve.isPending || redraw.isPending || remove.isPending
  const error = approve.error ?? redraw.error ?? remove.error
  const withModel = ({ model }: ModelChoice) => (model ? { model_id: model.id } : {})

  return (
    <div className="grid gap-5 sm:grid-cols-[240px_1fr]">
      <div className="flex flex-col gap-3">
        <CatalogImage
          src={talent.portrait_url}
          className="aspect-[3/4] w-full rounded-tile max-sm:mx-auto max-sm:max-w-60"
        />
        <div>
          <b className="block font-semibold">{talent.name}</b>
          <span className="text-xs text-t3">
            {talent.age} ans · {talent.city} · {talent.role_label}
          </span>
        </div>
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        <section className="flex flex-col gap-2.5 rounded-card border border-mark p-4">
          <h3 className="text-sm font-semibold">Ce portrait vous plaît</h3>
          <p className="text-xs text-t2">
            L’IA crée sa fiche complète : la même personne de face, de profil et de dos, avec cette
            tenue : {talent.style}
          </p>
          <ModelPicker choice={sheetModel} label="Modèle d’IA de la fiche" disabled={busy} />
          <Button
            icon="check"
            disabled={busy || !sheetModel.model}
            onClick={() => {
              approve.mutate(withModel(sheetModel), { onSuccess: onLaunched })
            }}
          >
            {sheetModel.withCost('Garder')}
          </Button>
        </section>

        <section className="flex flex-col gap-2.5 rounded-card border border-(--card-line) p-4">
          <h3 className="text-sm font-semibold">Vous en voulez un autre</h3>
          <TextareaField
            label="Nouvelle description (facultatif)"
            hint="Vide : la même description, avec un autre visage."
            rows={2}
            maxLength={DESCRIPTION_MAX}
            value={description}
            onChange={(event) => {
              setDescription(event.target.value)
            }}
          />
          <ModelPicker choice={portraitModel} label="Modèle d’IA du portrait" disabled={busy} />
          <Button
            variant="ghost"
            icon="spark"
            disabled={busy || !portraitModel.model}
            onClick={() => {
              redraw.mutate(
                {
                  ...withModel(portraitModel),
                  ...(description.trim() ? { description: description.trim() } : {}),
                  ...(projectId ? { project_id: projectId } : {}),
                },
                { onSuccess: onLaunched },
              )
            }}
          >
            {portraitModel.withCost('Régénérer')}
          </Button>
        </section>

        {error && <Notice tone="error">{error.message}</Notice>}
        <div className="flex flex-wrap justify-between gap-2">
          <Button
            variant="danger"
            size="sm"
            disabled={busy}
            onClick={() => {
              if (!confirming) {
                setConfirming(true)
                return
              }
              remove.mutate(undefined, {
                onSuccess: () => {
                  toast('Personnage supprimé', 'ok')
                  onClose()
                },
              })
            }}
          >
            {confirming ? 'Confirmer la suppression' : 'Supprimer ce personnage'}
          </Button>
          <Button variant="quiet" size="sm" onClick={onClose}>
            Décider plus tard
          </Button>
        </div>
      </div>
    </div>
  )
}

function Ready({
  talent,
  doneLabel,
  onClose,
  onDone,
}: {
  talent: Talent
  doneLabel: string
  onClose: () => void
  onDone: () => void
}) {
  return (
    <>
      <SheetPicture url={talent.sheet_url} name={talent.name} />
      <p className="mt-3 text-sm text-t2">
        Sa fiche complète est prête. Vous pouvez l’utiliser dans toutes vos vidéos ; sa voix se
        choisit à part, au Casting.
      </p>
      <div className="mt-5 flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Fermer
        </Button>
        <Button onClick={onDone}>{doneLabel}</Button>
      </div>
    </>
  )
}

/** La fiche complète, en grand ; un clic l'ouvre en taille réelle. */
export function SheetPicture({ url, name }: { url: string | null; name: string }) {
  const picture = <CatalogImage src={url} className="aspect-video w-full rounded-tile" />
  if (!url) return picture
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      aria-label={`Fiche complète de ${name}, en grand`}
      className="block"
    >
      {picture}
    </a>
  )
}
