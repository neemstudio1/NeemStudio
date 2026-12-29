import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Card } from '@/components/ui/Card'
import { Chip } from '@/components/ui/Chip'
import { Input } from '@/components/ui/Input'
import { Skeleton } from '@/components/ui/Skeleton'
import { Button } from '@/components/ui/Button'
import { useActiveWorkspace } from '@/features/accounts/api'
import { canWriteProjects } from '@/features/accounts/roles'
import { CatalogImage } from '@/features/catalog/CatalogImage'

import { TAG_LABEL, TAGS, useTalents, type TalentSummary, type TalentTag } from './api'
import { CreateTalentModal } from './CreateTalentModal'
import { TalentDrawer } from './TalentDrawer'

const SEARCH_MS = 300
const grid = 'grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(210px,1fr))]'

/** Page AI Talent : grille de portraits, filtres par tag, recherche ; la fiche s'ouvre dans un
 * tiroir (?talent=<id>, pour pouvoir partager le lien). */
export function TalentsPage() {
  const [params, setParams] = useSearchParams()
  const tag = TAGS.find((value) => value === params.get('tag')) ?? null
  const opened = params.get('talent')
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')
  // Fenêtre de création : un nouveau personnage, ou un personnage à terminer.
  const [creating, setCreating] = useState<{ draftId?: string } | null>(null)
  const workspace = useActiveWorkspace()
  const canCreate = workspace !== undefined && canWriteProjects(workspace.role)

  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search.trim())
    }, SEARCH_MS)
    return () => {
      clearTimeout(timer)
    }
  }, [search])

  const talents = useTalents(tag, query)
  const items = talents.data ?? []

  const update = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [name, value] of Object.entries(changes)) {
      if (value === null) next.delete(name)
      else next.set(name, value)
    }
    setParams(next, { replace: true })
  }

  return (
    <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <PageHeader
          title="AI Talent"
          description="Des personnages virtuels cohérents, réutilisables dans tous les Studios : portrait, fiche personnage et expressions."
        />
        {canCreate && (
          <Button
            icon="plus"
            onClick={() => {
              setCreating({})
            }}
          >
            Créer un talent
          </Button>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <div role="group" aria-label="Filtrer par univers" className="flex flex-wrap gap-1.5">
          <Chip
            selected={tag === null}
            onClick={() => {
              update({ tag: null })
            }}
          >
            Tous
          </Chip>
          {TAGS.map((value: TalentTag) => (
            <Chip
              key={value}
              selected={tag === value}
              onClick={() => {
                update({ tag: value })
              }}
            >
              {TAG_LABEL[value]}
            </Chip>
          ))}
        </div>
        <Input
          type="search"
          aria-label="Rechercher un talent"
          placeholder="Nom, rôle, ville…"
          maxLength={80}
          className="ml-auto sm:max-w-64"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value)
          }}
        />
      </div>

      {talents.isPending ? (
        <ul className={grid} aria-label="Chargement des talents">
          {Array.from({ length: 8 }, (_, index) => (
            <li key={index}>
              <Skeleton className="aspect-[3/4] w-full rounded-card" />
            </li>
          ))}
        </ul>
      ) : talents.isError ? (
        <Card className="text-t2">Les talents n’ont pas pu être chargés. Rechargez la page.</Card>
      ) : items.length === 0 ? (
        <Card className="text-t2">Aucun talent ne correspond.</Card>
      ) : (
        <>
          <p className="-mt-3 text-xs text-t3" role="status">
            {items.length} talent{items.length > 1 ? 's' : ''}
          </p>
          <ul className={grid} aria-label="Talents">
            {items.map((talent) => (
              <li key={talent.id}>
                <TalentCard
                  talent={talent}
                  onOpen={() => {
                    if (canCreate && !talent.is_ready) setCreating({ draftId: talent.id })
                    else update({ talent: talent.id })
                  }}
                />
              </li>
            ))}
          </ul>
        </>
      )}

      {creating && (
        <CreateTalentModal
          {...creating}
          doneLabel="Voir le personnage"
          onClose={() => {
            setCreating(null)
          }}
          onCreated={(id) => {
            setCreating(null)
            update({ talent: id })
          }}
        />
      )}

      {opened && (
        <TalentDrawer
          id={opened}
          onClose={() => {
            update({ talent: null })
          }}
        />
      )}
    </div>
  )
}

function TalentCard({ talent, onOpen }: { talent: TalentSummary; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="group relative isolate block aspect-[3/4] w-full overflow-hidden rounded-card border border-(--card-line) bg-s2 text-left transition-[transform,border-color] duration-300 ease-neem hover:-translate-y-0.5 hover:border-line-2"
    >
      <CatalogImage
        src={talent.portrait_url}
        className="absolute inset-0 size-full [&_img]:object-[50%_20%]"
        zoomOnHover
      />
      <span
        aria-hidden="true"
        className="absolute inset-0 bg-[linear-gradient(180deg,transparent_45%,rgba(0,0,0,.85)_100%)]"
      />
      {!talent.is_public && (
        <span className="absolute top-2.5 left-2.5">
          <Badge variant="code">{talent.is_ready ? 'Votre espace' : 'À terminer'}</Badge>
        </span>
      )}
      <span className="absolute inset-x-3 bottom-3 flex flex-col text-white">
        <b className="text-[15px] leading-tight font-semibold">{talent.name}</b>
        <span className="mt-0.5 text-xs text-white/75">
          {talent.age} ans · {talent.city}
        </span>
        <span className="text-xs text-white/75">{talent.role_label}</span>
      </span>
    </button>
  )
}
