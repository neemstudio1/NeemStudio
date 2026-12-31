import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { TextareaField } from '@/components/ui/Field'
import { Icon } from '@/components/ui/Icon'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { CatalogImage } from '@/features/catalog/CatalogImage'
import { useModelChoice } from '@/features/catalog/useModelChoice'
import { useJobs, type Job } from '@/features/jobs/api'
import type { Project, StepData } from '@/features/projects/api'

import {
  busy,
  useApproveBlock,
  useGenerateRef,
  useRefs,
  useResetCharacter,
  type CharacterRef,
  type ProductRef,
  type RefBlock,
  type RefJobKind,
  type RefsStep,
  type RefTarget,
  type ScaleRef,
  type SetRef,
} from './api'
import { GenerateRow, RefSection, Running, SheetState, SheetView } from './RefParts'

const OUTFIT_MAX = 200

function failMessage(error: Error) {
  toast(error.message, 'err')
}

type JobOf = (kind: RefJobKind, position?: number | null) => Job | null

/** Dernière génération d'une cible (type, et rang du rôle ou du décor), tenue à jour en direct. */
function useRefJobs(step: RefsStep | undefined): JobOf {
  const { data: live = [] } = useJobs()
  return (kind, position = null) => {
    const last = step?.jobs.find((item) => item.kind === kind && item.position === position)
    if (!last) return null
    return live.find((job) => job.id === last.job.id) ?? last.job
  }
}

/** Ce que reçoit chaque fiche pour lancer sa génération. */
interface SheetProps {
  data: StepData
  readOnly: boolean
  /** Une demande vient de partir : évite un double clic. */
  sending: boolean
  generate: (target: RefTarget, modelId?: string, onDone?: () => void) => void
}

/** Étape « Références » : produit, décor, personnage puis taille. Dans cet ordre : la tenue dépend
 *  du décor, et la taille se montre avec le personnage. */
export function ReferencesStep({ project, readOnly }: { project: Project; readOnly: boolean }) {
  const { data: step, isPending, isError } = useRefs(project.id)
  const approve = useApproveBlock(project.id)
  const mutation = useGenerateRef(project.id)
  const jobOf = useRefJobs(step)

  if (isPending) return <Skeleton className="h-96 w-full rounded-card" />
  if (isError) return <p className="text-t2">Les références n’ont pas pu être chargées.</p>

  const blocks = step.blocks.filter((block) => block.required)
  const section = (kind: RefBlock) => {
    const state = blocks.find(({ block }) => block === kind)
    return (
      state && {
        n: blocks.indexOf(state) + 1,
        state,
        readOnly,
        onApprove: (approved: boolean) => {
          approve.mutate({ block: kind, approved }, { onError: failMessage })
        },
      }
    )
  }
  const shared: SheetProps = {
    data: project.steps.find(({ key }) => key === 'refs')?.data ?? {},
    readOnly,
    sending: mutation.isPending,
    generate: (target, modelId, onDone) => {
      mutation.mutate({ target, modelId }, { onSuccess: () => onDone?.(), onError: failMessage })
    },
  }
  const character = section('character')
  const product = section('product')
  const scale = section('scale')
  const set = section('set')

  return (
    <div className="flex flex-col gap-8">
      {product && step.product && (
        <RefSection
          {...product}
          title="Produit"
          hint="Neuf vues faites à partir de votre photo, reprises dans toutes ses vidéos"
        >
          <ProductSheet {...shared} item={step.product} job={jobOf('refs.product')} />
        </RefSection>
      )}

      {set && (
        <RefSection
          {...set}
          title="Décor"
          hint="Un seul lieu, celui où l’on se sert du produit, montré sous six angles"
        >
          <Places {...shared} sets={step.sets} job={jobOf('refs.places')} />
          {step.sets.map((item) => (
            <SetSheet
              key={item.position}
              {...shared}
              item={item}
              job={jobOf('refs.set', item.position)}
              hasCharacters={step.characters.length > 0}
            />
          ))}
        </RefSection>
      )}

      {character && (
        <RefSection
          {...character}
          title={step.characters.length > 1 ? 'Personnages' : 'Personnage'}
          hint="Le visage et la tenue seront identiques dans toutes les vidéos"
        >
          {step.characters.length === 0 && (
            <p className="text-sm text-t2">Attribuez d’abord un talent à chaque rôle.</p>
          )}
          {step.characters.length > 0 && (
            <Outfits
              {...shared}
              proposed={step.characters.every((item) => item.suggested_outfit !== null)}
              hasPlace={!set || step.sets.some(({ chosen }) => chosen !== null)}
              job={jobOf('refs.outfits')}
            />
          )}
          {step.characters.map((item) => (
            <CharacterSheet
              key={item.talent.id}
              {...shared}
              projectId={project.id}
              item={item}
              job={jobOf('refs.character', item.position)}
            />
          ))}
        </RefSection>
      )}

      {scale && step.product && (
        <RefSection
          {...scale}
          title="Taille"
          hint="Le personnage avec le produit, à la taille estimée par l’IA"
          muted={step.scale.blocker !== null}
        >
          <ScaleSheet
            {...shared}
            name={step.product.name}
            item={step.scale}
            job={jobOf('refs.scale')}
          />
        </RefSection>
      )}
    </div>
  )
}

/** « Proposer une tenue » : adaptée au décor, au produit et au script. */
function Outfits({
  proposed,
  hasPlace,
  job,
  readOnly,
  sending,
  generate,
}: SheetProps & { proposed: boolean; hasPlace: boolean; job: Job | null }) {
  if (readOnly) return null
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-52 flex-1 text-sm text-t2">
          {hasPlace
            ? 'La tenue doit aller avec le décor, le produit et ce que montre la vidéo.'
            : 'Choisissez d’abord le décor : l’IA proposera une tenue qui va avec.'}
        </p>
        <Button
          variant={proposed ? 'ghost' : 'white'}
          size="sm"
          icon={proposed ? 'refresh' : 'spark'}
          disabled={!hasPlace || busy(job) || sending}
          onClick={() => {
            generate({ kind: 'refs.outfits' })
          }}
        >
          {proposed ? 'Proposer une autre tenue' : 'Proposer une tenue'} · gratuit
        </Button>
      </div>
      <Running job={job} label="Choix de la tenue…" />
    </div>
  )
}

function CharacterSheet({
  item,
  job,
  projectId,
  data,
  readOnly,
  sending,
  generate,
}: SheetProps & { item: CharacterRef; job: Job | null; projectId: string }) {
  const choice = useModelChoice('image_edit', data)
  const reset = useResetCharacter(projectId)
  const [changing, setChanging] = useState(false)
  const [outfit, setOutfit] = useState('')
  const name = item.talent.name
  const missing = item.sheet === null
  const suggested = item.suggested_outfit === item.outfit ? null : item.suggested_outfit

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">
          {name} <span className="font-normal text-t3">· {item.role_label}</span>
        </h3>
        <SheetState sheet={item.sheet} job={job} />
        <span className="ml-auto flex items-center gap-1.5 text-xs text-t3">
          <Icon name="lock" size={12} />
          Seed verrouillée · {item.seed}
        </span>
      </div>
      <SheetView sheet={item.sheet} name={name}>
        <div className="flex items-center gap-4 text-left">
          <CatalogImage
            src={item.talent.portrait_url}
            className="aspect-[3/4] w-20 shrink-0 rounded-control sm:w-28"
          />
          <p>
            {name} n’a pas encore de fiche complète : face, profil et dos. Créez-la à partir de son
            portrait.
          </p>
        </div>
      </SheetView>
      <p className="text-xs text-t2">
        {item.outfit && <>Tenue : {item.outfit}. </>}
        {item.is_custom && (
          <>Tenue propre à cette vidéo : la fiche d’origine de {name} n’a pas changé.</>
        )}
      </p>
      {suggested && !readOnly && (
        <div className="flex flex-wrap items-center gap-3 rounded-tile border border-line p-3">
          <p className="min-w-52 flex-1 text-sm">
            <span className="text-t3">Tenue conseillée :</span> {suggested}
          </p>
          <Button
            variant="white"
            size="sm"
            icon="check"
            disabled={busy(job)}
            onClick={() => {
              setOutfit(suggested)
              setChanging(true)
            }}
          >
            Utiliser cette tenue
          </Button>
        </div>
      )}
      <Running job={job} label="Création de la fiche…" />
      {!readOnly && (missing || changing) && (
        <div className="flex flex-col gap-3 rounded-tile bg-panel-2 p-3">
          <TextareaField
            label={missing ? 'Autre tenue (facultatif)' : 'Nouvelle tenue'}
            hint="Haut, bas et chaussures, en couleurs unies. Pour cette vidéo seulement."
            placeholder={item.outfit ?? ''}
            rows={2}
            maxLength={OUTFIT_MAX}
            value={outfit}
            onChange={(event) => {
              setOutfit(event.target.value)
            }}
          />
          <GenerateRow
            choice={choice}
            action="Créer la fiche"
            label={name}
            primary
            disabled={busy(job) || sending || (!missing && outfit.trim() === '')}
            onGenerate={(modelId) => {
              generate(
                { kind: 'refs.character', roleKey: item.role_key, outfit: outfit.trim() },
                modelId,
                () => {
                  setChanging(false)
                },
              )
            }}
          />
        </div>
      )}
      {!readOnly && !missing && (
        <div className="flex flex-wrap gap-2">
          <Button
            variant="ghost"
            size="sm"
            icon={changing ? 'x' : 'edit'}
            disabled={busy(job)}
            onClick={() => {
              setChanging(!changing)
            }}
          >
            {changing ? 'Annuler' : 'Changer la tenue'}
          </Button>
          {item.is_custom && (
            <Button
              variant="ghost"
              size="sm"
              disabled={busy(job) || reset.isPending}
              onClick={() => {
                reset.mutate(item.role_key, { onError: failMessage })
              }}
            >
              Reprendre la tenue d’origine
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

function ProductSheet({
  item,
  job,
  data,
  readOnly,
  sending,
  generate,
}: SheetProps & { item: ProductRef; job: Job | null }) {
  const choice = useModelChoice('image_edit', data)
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">{item.name}</h3>
        <SheetState sheet={item.sheet} job={job} />
        <ul className="ml-auto flex gap-1.5" aria-label="Photo du produit">
          {item.photos.map((url) => (
            <li key={url}>
              <CatalogImage src={url} className="size-9 rounded-control" />
            </li>
          ))}
        </ul>
      </div>
      <SheetView sheet={item.sheet} name={item.name}>
        {item.photos.length > 0
          ? 'L’IA part de votre vraie photo pour montrer le produit sous neuf angles.'
          : 'Ajoutez d’abord une photo du produit à l’étape Produit.'}
      </SheetView>
      <Running job={job} label="Création de la fiche…" />
      {!readOnly && (
        <GenerateRow
          choice={choice}
          action={item.sheet ? 'Régénérer' : 'Créer la fiche'}
          label="Produit"
          primary={!item.sheet}
          disabled={busy(job) || sending || item.photos.length === 0}
          onGenerate={(modelId) => {
            generate({ kind: 'refs.product' }, modelId)
          }}
        />
      )}
    </div>
  )
}

/** L'IA estime la taille d'après la photo du produit : le client n'a rien à saisir. */
function ScaleSheet({
  item,
  name,
  job,
  data,
  readOnly,
  sending,
  generate,
}: SheetProps & { item: ScaleRef; name: string; job: Job | null }) {
  const choice = useModelChoice('image_edit', data)
  const locked = item.blocker !== null

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">{name}</h3>
        <SheetState sheet={item.sheet} job={job} outdated={item.outdated} />
      </div>
      <div className={locked ? 'opacity-60' : ''}>
        <SheetView sheet={item.sheet} name="la taille du produit">
          {item.blocker ??
            'L’IA regarde la photo du produit, estime sa taille, puis montre le personnage avec lui dans cinq situations.'}
        </SheetView>
      </div>
      {item.sheet && locked && <p className="text-sm text-warn">{item.blocker}</p>}
      {item.sheet && !locked && item.outdated && (
        <p className="text-sm text-warn">La taille du produit a changé : régénérez cette fiche.</p>
      )}
      {item.sheet && !item.outdated && (
        <p className="flex items-start gap-1.5 text-sm text-t2">
          <Icon name="info" size={14} className="mt-0.5 shrink-0" />
          Vérifiez que le produit garde la même taille par rapport à la main dans chaque case.
        </p>
      )}
      {item.sentence && <p className="text-xs text-t3">{item.sentence}</p>}
      <Running job={job} label="Création de la fiche…" />
      {!readOnly && (
        <GenerateRow
          choice={choice}
          action={item.sheet ? 'Régénérer' : 'Créer la fiche'}
          label="Taille"
          primary={!item.sheet || item.outdated}
          disabled={locked || busy(job) || sending}
          onGenerate={(modelId) => {
            generate({ kind: 'refs.scale' }, modelId)
          }}
        />
      )}
    </div>
  )
}

/** « Proposer des lieux » : trois, d'après le produit, le script et le pays. */
function Places({
  sets,
  job,
  readOnly,
  sending,
  generate,
}: SheetProps & { sets: SetRef[]; job: Job | null }) {
  const proposed = sets.some(({ places }) => places.length > 0)
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-52 flex-1 text-sm text-t2">
          {proposed
            ? 'Choisissez un lieu, puis créez sa fiche.'
            : 'L’IA propose trois lieux où l’on se sert de votre produit. Vous en choisissez un.'}
        </p>
        {!readOnly && (
          <Button
            variant={proposed ? 'ghost' : 'white'}
            size="sm"
            icon={proposed ? 'refresh' : 'spark'}
            disabled={busy(job) || sending}
            onClick={() => {
              generate({ kind: 'refs.places' })
            }}
          >
            {proposed ? 'Proposer d’autres lieux' : 'Proposer des lieux'} · gratuit
          </Button>
        )}
      </div>
      <Running job={job} label="Recherche des lieux…" />
    </div>
  )
}

function SetSheet({
  item,
  job,
  data,
  readOnly,
  sending,
  generate,
  hasCharacters,
}: SheetProps & { item: SetRef; job: Job | null; hasCharacters: boolean }) {
  const choice = useModelChoice('image', data)
  const [picked, setPicked] = useState<number | null>(null)
  const place = picked ?? item.chosen

  return (
    <div className="mt-2 flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">{item.label}</h3>
        <SheetState sheet={item.sheet} job={job} />
      </div>
      {item.places.length > 0 && !readOnly && (
        <fieldset className="grid gap-2 sm:grid-cols-3">
          <legend className="sr-only">Lieu pour « {item.label} »</legend>
          {item.places.map(({ title, description }, number) => (
            <label
              key={title}
              className={`flex cursor-pointer flex-col gap-1 rounded-tile border p-3 text-sm has-focus-visible:outline-2 has-focus-visible:outline-mark ${
                place === number ? 'border-mark bg-panel-2' : 'border-line hover:border-line-2'
              }`}
            >
              <input
                type="radio"
                className="sr-only"
                name={`lieu-${String(item.position)}`}
                checked={place === number}
                disabled={busy(job)}
                onChange={() => {
                  setPicked(number)
                }}
              />
              <span className="flex items-start justify-between gap-2 font-semibold">
                {title}
                {place === number && <Icon name="check" size={14} className="mt-0.5 shrink-0" />}
              </span>
              <span className="text-xs text-t2">{description}</span>
            </label>
          ))}
        </fieldset>
      )}
      {(item.sheet !== null || item.places.length > 0) && (
        <SheetView sheet={item.sheet} name={item.label}>
          La fiche montrera ce lieu sous six angles, sans personnage.
        </SheetView>
      )}
      <Running job={job} label="Création de la fiche…" />
      {!readOnly && item.places.length > 0 && (
        <GenerateRow
          choice={choice}
          action={item.sheet ? 'Régénérer' : 'Créer la fiche'}
          label={item.label}
          primary={!item.sheet}
          disabled={busy(job) || sending || place === null}
          onGenerate={(modelId) => {
            if (place !== null) {
              generate({ kind: 'refs.set', position: item.position, place }, modelId, () => {
                // Nouveau lieu : la tenue conseillée le suit.
                if (hasCharacters && place !== item.chosen) generate({ kind: 'refs.outfits' })
              })
            }
          }}
        />
      )}
    </div>
  )
}
