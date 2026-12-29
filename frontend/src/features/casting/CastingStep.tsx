import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Chip } from '@/components/ui/Chip'
import { Icon } from '@/components/ui/Icon'
import { Input } from '@/components/ui/Input'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { CatalogImage } from '@/features/catalog/CatalogImage'
import type { Project } from '@/features/projects/api'
import { ReopenModal } from '@/features/projects/ReopenModal'
import { useTalent, useTalents, type TalentTag } from '@/features/talents/api'
import { CreateTalentModal } from '@/features/talents/CreateTalentModal'
import { TalentDrawer } from '@/features/talents/TalentDrawer'
import { splitName, targetLanguage } from '@/features/voices/labels'
import { VoiceBrowser } from '@/features/voices/VoiceBrowser'
import { VoiceDetail } from '@/features/voices/VoiceDetail'
import { plain } from '@/lib/text'

import { useCast, useSetCast, useSetVoices, type CastRole, type CastStep } from './api'

/** Filtres de la grille, comme le prototype. */
const FILTERS: { tag: TalentTag | null; label: string }[] = [
  { tag: null, label: 'Tous' },
  { tag: 'ugc', label: 'UGC' },
  { tag: 'podcast', label: 'Podcast' },
  { tag: 'interview', label: 'Rue' },
  { tag: 'drama', label: 'Drama' },
]

/** Ce que l'on choisit pour un rôle. */
type Slot = 'character' | 'voice'
const SLOTS = [
  { value: 'character', label: 'Personnage' },
  { value: 'voice', label: 'Voix' },
] as const

const showError = (error: Error) => {
  toast(error.message, 'err')
}

/** Rôle et choix affichés, gardés dans l'adresse (?role=<clé>&choix=voix) : le panneau de droite
 * montre le même rôle. Un rôle sans personnage n'a que sa voix. */
function useActiveRole(step: CastStep | undefined) {
  const [params, setParams] = useSearchParams()
  const wanted = params.get('role')
  const role = step?.roles.find((item) => item.key === wanted) ?? step?.roles[0]
  const slot: Slot =
    role && (!role.has_character || params.get('choix') === 'voix') ? 'voice' : 'character'
  const choose = (key: string, next: Slot) => {
    const changed = new URLSearchParams(params)
    changed.set('role', key)
    if (next === 'voice') changed.set('choix', 'voix')
    else changed.delete('choix')
    setParams(changed, { replace: true })
  }
  return { role, slot, choose }
}

function Zone({ n, title, hint }: { n: number; title: string; hint?: string | undefined }) {
  return (
    <div className="flex flex-wrap items-baseline gap-2">
      <span className="grid size-6 shrink-0 place-items-center rounded-full bg-s3 text-xs font-bold">
        {n}
      </span>
      <h2 className="font-semibold">{title}</h2>
      {hint && <span className="text-xs text-t3">{hint}</span>}
    </div>
  )
}

/** Lance l'action, ou demande d'abord de rouvrir l'étape si elle est validée. */
type Guard = (action: () => void) => void

/** Étape « Casting » : ① chaque rôle a deux cases, son personnage et sa voix ; ② on remplit la
 * case choisie, dans la banque de talents ou la bibliothèque de voix. */
export function CastingStep({
  project,
  readOnly,
  done,
}: {
  project: Project
  readOnly: boolean
  /** Étape validée : un choix propose de la rouvrir, au lieu d'un bouton bloqué sans raison. */
  done: boolean
}) {
  const { data: step, isPending, isError } = useCast(project.id)
  const { role, slot, choose } = useActiveRole(step)
  const [blocked, setBlocked] = useState<{ action: () => void } | null>(null)
  const guard: Guard = (action) => {
    if (done) setBlocked({ action })
    else action()
  }
  const castStep = project.steps.find(({ key }) => key === 'cast')

  if (isPending) return <Skeleton className="h-80 w-full rounded-card" />
  if (isError || !role) {
    return <p className="text-t2">Le casting n’a pas pu être chargé. Rechargez la page.</p>
  }

  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-3">
        <Zone n={1} title={step.roles.length > 1 ? 'Les rôles' : 'Le rôle'} />
        <ul
          aria-label="Rôles"
          className="grid gap-3 sm:grid-cols-[repeat(auto-fill,minmax(240px,1fr))]"
        >
          {step.roles.map((item) => (
            <RoleCard
              key={item.key}
              role={item}
              active={item.key === role.key ? slot : null}
              onChoose={(next) => {
                choose(item.key, next)
              }}
            />
          ))}
        </ul>
      </section>

      <section className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Zone
            n={2}
            title={
              slot === 'voice'
                ? `Choisissez la voix de « ${role.label} »`
                : `Choisissez le personnage de « ${role.label} »`
            }
          />
          {role.has_character && (
            <SegmentedControl
              label="Personnage ou voix"
              options={SLOTS}
              value={slot}
              onChange={(next) => {
                choose(role.key, next)
              }}
            />
          )}
        </div>
        {slot === 'voice' ? (
          <VoiceChoice
            key={role.key}
            project={project}
            role={role}
            readOnly={readOnly}
            guard={guard}
          />
        ) : (
          <TalentChoice
            project={project}
            step={step}
            role={role}
            readOnly={readOnly}
            guard={guard}
          />
        )}
      </section>
      {blocked && castStep && (
        <ReopenModal
          project={project}
          step={castStep}
          onReopened={blocked.action}
          onClose={() => {
            setBlocked(null)
          }}
        />
      )}
    </div>
  )
}

/** Un rôle : sa case Personnage et sa case Voix. */
function RoleCard({
  role,
  active,
  onChoose,
}: {
  role: CastRole
  active: Slot | null
  onChoose: (slot: Slot) => void
}) {
  const slots = [
    ...(role.has_character
      ? [
          {
            slot: 'character' as const,
            label: 'Personnage',
            value: role.talent?.name,
            visual: (
              <CatalogImage
                src={role.talent?.portrait_url ?? null}
                className="size-9 shrink-0 rounded-control [&_img]:object-[50%_20%]"
              />
            ),
          },
        ]
      : []),
    {
      slot: 'voice' as const,
      label: role.speaks ? 'Voix' : 'Voix (facultative)',
      value: role.voice ? splitName(role.voice.name).name : undefined,
      visual: (
        <span
          className={`grid size-9 shrink-0 place-items-center rounded-control ${
            role.voice ? 'bg-acc text-acc-ink' : 'bg-s3 text-t3'
          }`}
        >
          <Icon name="mic" size={15} />
        </span>
      ),
    },
  ]
  return (
    <li
      className={`flex flex-col gap-2 rounded-card border p-3 ${
        active ? 'border-mark' : 'border-(--card-line)'
      }`}
    >
      <div>
        <b className="block text-sm font-semibold">{role.label}</b>
        {!role.has_character && <span className="text-xs text-t3">{role.description}</span>}
      </div>
      {slots.map((item) => (
        <button
          key={item.slot}
          type="button"
          aria-pressed={active === item.slot}
          aria-label={`${item.label}, ${role.label} : ${item.value ?? 'à choisir'}`}
          onClick={() => {
            onChoose(item.slot)
          }}
          className={`flex min-w-0 items-center gap-2.5 rounded-tile border p-2 text-left ${
            active === item.slot
              ? 'border-mark bg-(--chip-on)'
              : 'border-transparent bg-panel-2 hover:border-line-2'
          }`}
        >
          {item.visual}
          <span className="min-w-0 flex-1">
            <small className="block text-xs text-t3">{item.label}</small>
            <span className={`block truncate text-sm ${item.value ? 'font-semibold' : 'text-t2'}`}>
              {item.value ?? 'À choisir'}
            </span>
          </span>
          {item.value && <Icon name="check" size={14} className="shrink-0 text-ok" />}
        </button>
      ))}
    </li>
  )
}

/** La bibliothèque de voix, filtrée au départ sur le genre du personnage et la langue visée. */
function VoiceChoice({
  project,
  role,
  readOnly,
  guard,
}: {
  project: Project
  role: CastRole
  readOnly: boolean
  guard: Guard
}) {
  const setVoices = useSetVoices(project.id)
  return (
    <VoiceBrowser
      initial={{
        gender: role.talent?.gender ?? '',
        language: targetLanguage(project.settings.language),
      }}
      activeId={role.voice?.id}
      action={(voice) => {
        const chosen = voice.id === role.voice?.id
        const { name } = splitName(voice.name)
        return (
          <Button
            variant={chosen ? 'white' : 'ghost'}
            size="sm"
            className="w-24"
            aria-pressed={chosen}
            aria-label={chosen ? `${name}, voix choisie` : `Choisir ${name}`}
            disabled={readOnly || setVoices.isPending}
            onClick={() => {
              if (chosen) return
              guard(() => {
                setVoices.mutate({ [role.key]: voice.id }, { onError: showError })
              })
            }}
          >
            {chosen ? 'Choisie' : 'Choisir'}
          </Button>
        )
      }}
    />
  )
}

const PAGE_SIZE = 24

/** La banque de talents : créer le sien, chercher, filtrer. Le bouton de création est en haut : la
 * banque comptera des centaines de personnages. */
function TalentChoice({
  project,
  step,
  role,
  readOnly,
  guard,
}: {
  project: Project
  step: CastStep
  role: CastRole
  readOnly: boolean
  guard: Guard
}) {
  const [filter, setFilter] = useState<TalentTag | null>(null)
  // Fenêtre de création : un nouveau personnage, ou un personnage à terminer.
  const [creating, setCreating] = useState<{ draftId?: string } | null>(null)
  const [search, setSearch] = useState('')
  const [shown, setShown] = useState(PAGE_SIZE)
  // Toute la banque d'un coup : filtres et recherche répondent aussitôt.
  const talents = useTalents(null, '')
  const setCast = useSetCast(project.id)
  const all = talents.data ?? []
  const words = plain(search).split(/\s+/).filter(Boolean)
  const list = all.filter((talent) => {
    const text = plain(`${talent.name} ${talent.role_label} ${talent.city}`)
    return (!filter || talent.tags.includes(filter)) && words.every((word) => text.includes(word))
  })
  const byTalent = new Map(step.roles.flatMap((r) => (r.talent ? [[r.talent.id, r]] : [])))
  const assign = (talentId: string) => {
    if (readOnly || role.talent?.id === talentId) return
    guard(() => {
      setCast.mutate({ [role.key]: talentId }, { onError: showError })
    })
  }

  return (
    <>
      {!readOnly && (
        <CreateBanner
          portraits={all.flatMap(({ portrait_url }) => portrait_url ?? []).slice(0, 3)}
          onCreate={() => {
            setCreating({})
          }}
        />
      )}

      <div className="flex flex-wrap items-center gap-3">
        <div role="group" aria-label="Filtrer les talents" className="flex flex-wrap gap-1.5">
          {FILTERS.map((item) => (
            <Chip
              key={item.label}
              selected={filter === item.tag}
              onClick={() => {
                setFilter(item.tag)
                setShown(PAGE_SIZE)
              }}
            >
              {item.label}
            </Chip>
          ))}
        </div>
        <Input
          type="search"
          aria-label="Rechercher un personnage"
          placeholder="Nom, rôle, ville…"
          maxLength={80}
          className="ml-auto sm:max-w-56"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value)
            setShown(PAGE_SIZE)
          }}
        />
      </div>

      {talents.isPending ? (
        <Skeleton className="h-64 w-full rounded-card" />
      ) : list.length === 0 ? (
        <p className="text-sm text-t2">Aucun personnage ne correspond.</p>
      ) : (
        <ul
          aria-label="Talents"
          className="grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(150px,1fr))]"
        >
          {list.slice(0, shown).map((talent) => {
            const chosen = role.talent?.id === talent.id
            const other = byTalent.get(talent.id)
            const taken = other !== undefined && other.key !== role.key
            return (
              <li key={talent.id}>
                <button
                  type="button"
                  aria-pressed={chosen}
                  aria-label={`${talent.name}${taken ? ` (${other.label})` : ''}${talent.is_ready ? '' : ' (à terminer)'}`}
                  disabled={readOnly || setCast.isPending}
                  onClick={() => {
                    if (talent.is_ready) assign(talent.id)
                    else setCreating({ draftId: talent.id })
                  }}
                  className={`relative isolate block aspect-[3/4] w-full overflow-hidden rounded-card border text-left disabled:cursor-default ${
                    chosen ? 'border-acc ring-2 ring-acc' : 'border-(--card-line)'
                  }`}
                >
                  <CatalogImage
                    src={talent.portrait_url}
                    className="absolute inset-0 size-full [&_img]:object-[50%_20%]"
                  />
                  <span
                    aria-hidden="true"
                    className="absolute inset-0 bg-[linear-gradient(180deg,transparent_50%,rgba(0,0,0,.85)_100%)]"
                  />
                  <span className="absolute top-2 left-2 flex flex-wrap gap-1">
                    {taken && <Badge variant="code">{other.label}</Badge>}
                    {!talent.is_public && (
                      <Badge variant="code">
                        {talent.is_ready ? 'Votre espace' : 'À terminer'}
                      </Badge>
                    )}
                    {role.suggested_talent_id === talent.id && !chosen && (
                      <Badge variant="code">Suggéré</Badge>
                    )}
                  </span>
                  {chosen && (
                    <span className="absolute top-2 right-2 grid size-6 place-items-center rounded-full bg-acc text-acc-ink">
                      <Icon name="check" size={12} />
                    </span>
                  )}
                  <span className="absolute inset-x-2.5 bottom-2.5 flex flex-col text-white">
                    <b className="text-sm leading-tight font-semibold">{talent.name}</b>
                    <small className="text-xs text-white/75">{talent.role_label}</small>
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {list.length > shown && (
        <Button
          variant="ghost"
          className="self-center"
          onClick={() => {
            setShown(shown + PAGE_SIZE)
          }}
        >
          Afficher plus de personnages
        </Button>
      )}
      <p className="font-mono text-xs text-t3">
        {list.length} personnage{list.length > 1 ? 's' : ''}
      </p>

      {creating && (
        <CreateTalentModal
          {...creating}
          doneLabel="Choisir ce personnage"
          projectId={project.id}
          onClose={() => {
            setCreating(null)
          }}
          onCreated={(talentId) => {
            setCreating(null)
            assign(talentId)
          }}
        />
      )}
    </>
  )
}

/** Bande fine, toujours en haut de la banque : décrire son personnage plutôt que chercher. */
function CreateBanner({ portraits, onCreate }: { portraits: string[]; onCreate: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-card border border-(--card-line) bg-[linear-gradient(100deg,color-mix(in_srgb,var(--acc)_13%,transparent),transparent_62%)] px-4 py-3">
      <span aria-hidden="true" className="flex shrink-0 -space-x-3 max-sm:hidden">
        {portraits.map((url) => (
          <CatalogImage
            key={url}
            src={url}
            className="size-10 rounded-full border-2 border-panel [&_img]:object-[50%_20%]"
          />
        ))}
        <span className="relative grid size-10 place-items-center rounded-full border-2 border-panel bg-acc text-acc-ink">
          <Icon name="spark" size={16} />
        </span>
      </span>
      <span className="min-w-44 flex-1">
        <b className="block text-sm font-semibold">Vous avez quelqu’un en tête ?</b>
        <span className="block text-xs text-t2">
          Décrivez-le en une phrase, ou partez d’une photo.
        </span>
      </span>
      <Button size="sm" icon="plus" onClick={onCreate}>
        Créer mon personnage
      </Button>
    </div>
  )
}

/** Panneau de droite : le personnage du rôle affiché, sa fiche complète, et sa voix. */
export function CastingPanel({ project }: { project: Project }) {
  const { data: step } = useCast(project.id)
  const { role } = useActiveRole(step)
  const { data: talent } = useTalent(role?.talent?.id ?? null)
  const [open, setOpen] = useState(false)
  if (!role) return null
  const ready = (!role.has_character || role.talent) && (!role.speaks || role.voice)

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold">
          <Icon name={role.has_character ? 'user' : 'mic'} size={16} className="text-t3" />
          {role.label}
        </h2>
        {ready ? (
          <Badge variant="ok">
            <Icon name="check" size={10} />
            Complet
          </Badge>
        ) : (
          <Badge>À compléter</Badge>
        )}
      </div>
      {role.talent && (
        <div className="relative overflow-hidden rounded-tile">
          <CatalogImage
            src={role.talent.portrait_url}
            className="aspect-[4/5] w-full [&_img]:object-[50%_20%]"
          />
          <span className="absolute inset-x-3 bottom-3 flex flex-col text-white drop-shadow">
            <b className="font-semibold">{role.talent.name}</b>
            <small className="text-xs">
              {role.talent.age} ans · {role.talent.city}
            </small>
          </span>
        </div>
      )}
      <p className="text-sm text-t2">
        {talent ? `${talent.personality}. ` : ''}
        {role.description}.
      </p>
      {role.talent && (
        <Button
          variant="ghost"
          size="sm"
          icon="user"
          onClick={() => {
            setOpen(true)
          }}
        >
          Voir la fiche complète
        </Button>
      )}
      <section aria-label="Voix du rôle" className="border-t border-hair pt-4">
        {role.voice ? (
          <VoiceDetail voice={role.voice} />
        ) : (
          <p className="text-sm text-t3">Pas encore de voix pour ce rôle.</p>
        )}
      </section>
      {open && role.talent && (
        <TalentDrawer
          id={role.talent.id}
          onClose={() => {
            setOpen(false)
          }}
        />
      )}
    </Card>
  )
}
