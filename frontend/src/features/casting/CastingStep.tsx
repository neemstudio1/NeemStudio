import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Chip } from '@/components/ui/Chip'
import { Icon } from '@/components/ui/Icon'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { CatalogImage } from '@/features/catalog/CatalogImage'
import type { Project } from '@/features/projects/api'
import { CREATE_COST, useTalent, useTalents, type TalentTag } from '@/features/talents/api'
import { CreateTalentModal } from '@/features/talents/CreateTalentModal'
import { TalentDrawer, VoicePlayer } from '@/features/talents/TalentDrawer'

import { useCast, useSetCast, type CastRole, type CastStep } from './api'

/** Filtres de la grille, comme le prototype. */
const FILTERS: { tag: TalentTag | null; label: string }[] = [
  { tag: null, label: 'Tous' },
  { tag: 'ugc', label: 'UGC' },
  { tag: 'podcast', label: 'Podcast' },
  { tag: 'interview', label: 'Rue' },
  { tag: 'drama', label: 'Drama' },
]

/** Rôle affiché : ?role=<clé> dans l'adresse (partagé avec le panneau de droite), sinon le 1er. */
function useActiveRole(step: CastStep | undefined): [CastRole | undefined, (key: string) => void] {
  const [params, setParams] = useSearchParams()
  const wanted = params.get('role')
  const role = step?.roles.find((item) => item.key === wanted) ?? step?.roles[0]
  const choose = (key: string) => {
    const next = new URLSearchParams(params)
    next.set('role', key)
    setParams(next, { replace: true })
  }
  return [role, choose]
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

/** Étape « Casting » : ① le rôle à attribuer (s'il y en a plusieurs), ② le talent qui le joue. */
export function CastingStep({ project, readOnly }: { project: Project; readOnly: boolean }) {
  const { data: step, isPending, isError } = useCast(project.id)
  const [role, chooseRole] = useActiveRole(step)
  const [filter, setFilter] = useState<TalentTag | null>(null)
  const [creating, setCreating] = useState(false)
  const talents = useTalents(filter, '')
  const setCast = useSetCast(project.id)

  if (isPending) return <Skeleton className="h-80 w-full rounded-card" />
  if (isError || !role) {
    return <p className="text-t2">Le casting n’a pas pu être chargé. Rechargez la page.</p>
  }

  const roles = step.roles
  const byTalent = new Map(roles.flatMap((r) => (r.talent ? [[r.talent.id, r]] : [])))
  const assign = (talentId: string) => {
    if (readOnly || role.talent?.id === talentId) return
    setCast.mutate(
      { [role.key]: talentId },
      {
        onError: (error) => {
          toast(error.message, 'err')
        },
      },
    )
  }
  const list = talents.data ?? []
  const many = roles.length > 1

  return (
    <div className="flex flex-col gap-5">
      {many && (
        <section className="flex flex-col gap-3">
          <Zone n={1} title="Quel rôle attribuer ?" hint={`${String(roles.length)} rôles`} />
          <div role="tablist" aria-label="Rôles" className="flex flex-wrap gap-2">
            {roles.map((item) => (
              <button
                key={item.key}
                type="button"
                role="tab"
                aria-selected={item.key === role.key}
                onClick={() => {
                  chooseRole(item.key)
                }}
                className={`flex min-w-0 items-center gap-2.5 rounded-tile border px-2.5 py-2 text-left ${
                  item.key === role.key
                    ? 'border-acc bg-acc/10'
                    : 'border-(--card-line) bg-panel hover:border-line-2'
                }`}
              >
                <CatalogImage
                  src={item.talent?.portrait_url ?? null}
                  className="size-9 shrink-0 rounded-full [&_img]:object-[50%_20%]"
                />
                <span className="min-w-0">
                  <small className="block text-xs text-t3">{item.label}</small>
                  <b className="block truncate text-sm font-semibold">
                    {item.talent?.name ?? 'À choisir'}
                  </b>
                </span>
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Zone
            n={many ? 2 : 1}
            title={`Choisissez le talent pour « ${role.label} »`}
            hint={readOnly ? undefined : 'Cliquez sur un portrait pour l’attribuer'}
          />
          <div role="group" aria-label="Filtrer les talents" className="flex flex-wrap gap-1.5">
            {FILTERS.map((item) => (
              <Chip
                key={item.label}
                selected={filter === item.tag}
                onClick={() => {
                  setFilter(item.tag)
                }}
              >
                {item.label}
              </Chip>
            ))}
          </div>
        </div>

        {talents.isPending ? (
          <Skeleton className="h-64 w-full rounded-card" />
        ) : (
          <ul
            aria-label="Talents"
            className="grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(150px,1fr))]"
          >
            {list.map((talent) => {
              const chosen = role.talent?.id === talent.id
              const other = byTalent.get(talent.id)
              const taken = other !== undefined && other.key !== role.key
              return (
                <li key={talent.id}>
                  <button
                    type="button"
                    aria-pressed={chosen}
                    aria-label={`${talent.name}${taken ? ` (${other.label})` : ''}`}
                    disabled={readOnly || setCast.isPending}
                    onClick={() => {
                      assign(talent.id)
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
                      {!talent.is_public && <Badge variant="code">Votre espace</Badge>}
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
            {!readOnly && (
              <li>
                <button
                  type="button"
                  onClick={() => {
                    setCreating(true)
                  }}
                  className="flex aspect-[3/4] w-full flex-col items-center justify-center gap-2 rounded-card border border-dashed border-line-2 bg-panel text-t2 hover:text-t1"
                >
                  <Icon name="plus" size={22} />
                  <b className="text-sm font-semibold">Créer un talent</b>
                  <small className="text-xs text-t3">{CREATE_COST} crédits</small>
                </button>
              </li>
            )}
          </ul>
        )}
        <p className="font-mono text-xs text-t3">
          {list.length} talent{list.length > 1 ? 's' : ''}
        </p>
      </section>

      {creating && (
        <CreateTalentModal
          projectId={project.id}
          onClose={() => {
            setCreating(false)
          }}
          onCreated={(talentId) => {
            setCreating(false)
            assign(talentId)
          }}
        />
      )}
    </div>
  )
}

/** Panneau de droite : le talent du rôle affiché, sa voix, sa fiche complète. */
export function CastingPanel({ project }: { project: Project }) {
  const { data: step } = useCast(project.id)
  const [role] = useActiveRole(step)
  const { data: talent } = useTalent(role?.talent?.id ?? null)
  const [open, setOpen] = useState(false)
  if (!role) return null

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold">
          <Icon name="user" size={16} className="text-t3" />
          {role.label}
        </h2>
        {role.talent ? (
          <Badge variant="ok">
            <Icon name="check" size={10} />
            Attribué
          </Badge>
        ) : (
          <Badge>À choisir</Badge>
        )}
      </div>
      {role.talent ? (
        <>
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
          <p className="text-sm text-t2">
            {talent ? `${talent.personality}. ` : ''}
            {role.description}.
          </p>
          {talent && (
            <dl className="grid grid-cols-2 gap-2 text-sm">
              <div>
                <dt className="text-xs text-t3">Langues</dt>
                <dd className="font-medium">{talent.languages.join(' · ')}</dd>
              </div>
              <div>
                <dt className="text-xs text-t3">Voix</dt>
                <dd className="font-medium">{talent.voice_label ?? '—'}</dd>
              </div>
            </dl>
          )}
          {talent?.has_voice && <VoicePlayer key={talent.voice_label} talent={talent} />}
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
          {open && (
            <TalentDrawer
              id={role.talent.id}
              onClose={() => {
                setOpen(false)
              }}
            />
          )}
        </>
      ) : (
        <p className="text-sm text-t2">
          {role.description}. Choisissez un talent dans la grille, ou créez-en un.
        </p>
      )}
    </Card>
  )
}
