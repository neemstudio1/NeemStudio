import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'

import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Chip } from '@/components/ui/Chip'
import { Input } from '@/components/ui/Input'
import { Skeleton } from '@/components/ui/Skeleton'
import { useActiveWorkspace } from '@/features/accounts/api'
import { canWriteProjects } from '@/features/accounts/roles'

import { IN_PROGRESS, useProjects, type ProjectStatus } from './api'
import { ProjectCard } from './ProjectCard'
import { ProjectsError } from './ProjectsError'

const FILTERS: readonly { value: string; label: string; statuses: readonly ProjectStatus[] }[] = [
  { value: 'tous', label: 'Tous', statuses: [] },
  { value: 'en-cours', label: 'En cours', statuses: IN_PROGRESS },
  { value: 'exportes', label: 'Exportés', statuses: ['exported'] },
]
const SEARCH_MS = 300

const grid =
  'grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 md:grid-cols-[repeat(auto-fill,minmax(230px,1fr))]'

/** Projets de l'espace : filtre dans l'URL (?filtre=), recherche par nom, page par page. */
export function ProjectsPage() {
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const workspace = useActiveWorkspace()
  const canWrite = workspace !== undefined && canWriteProjects(workspace.role)
  const filter = FILTERS.find(({ value }) => value === params.get('filtre'))
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState('')

  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search.trim())
    }, SEARCH_MS)
    return () => {
      clearTimeout(timer)
    }
  }, [search])

  const projects = useProjects(filter?.statuses ?? [], query)
  const items = projects.data?.pages.flatMap((page) => page.items) ?? []

  return (
    <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-6">
      <PageHeader
        title="Projets"
        description="Chaque vidéo est un projet : reprenez-la là où vous vous étiez arrêté."
        actions={
          canWrite && (
            <Button icon="plus" onClick={() => void navigate('/studios')}>
              Nouveau projet
            </Button>
          )
        }
      />
      <div className="flex flex-wrap items-center gap-3">
        <div role="group" aria-label="Filtrer les projets" className="flex gap-1.5">
          {FILTERS.map((option) => (
            <Chip
              key={option.value}
              selected={option.value === (filter?.value ?? 'tous')}
              onClick={() => {
                setParams(option.value === 'tous' ? {} : { filtre: option.value }, {
                  replace: true,
                })
              }}
            >
              {option.label}
            </Chip>
          ))}
        </div>
        <Input
          type="search"
          aria-label="Rechercher un projet"
          placeholder="Rechercher un projet…"
          maxLength={120}
          className="ml-auto sm:max-w-64"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value)
          }}
        />
      </div>

      {projects.isPending ? (
        <ul className={grid} aria-label="Chargement des projets">
          {Array.from({ length: 4 }, (_, index) => (
            <li key={index}>
              <Skeleton className="aspect-[4/5] w-full rounded-card" />
            </li>
          ))}
        </ul>
      ) : projects.isError && items.length === 0 ? (
        <ProjectsError onRetry={() => void projects.refetch()} />
      ) : items.length === 0 ? (
        <Card className="flex flex-col items-start gap-2 text-t2">
          {query || filter?.statuses.length ? (
            <p>Aucun projet ne correspond.</p>
          ) : (
            <>
              <p>Aucun projet dans cet espace pour le moment.</p>
              {canWrite && (
                <Link to="/studios" className="font-semibold text-acc">
                  Choisir un Studio pour commencer
                </Link>
              )}
            </>
          )}
        </Card>
      ) : (
        <>
          <ul className={grid} aria-label="Projets" aria-busy={projects.isPlaceholderData}>
            {items.map((project) => (
              <li key={project.id}>
                <ProjectCard project={project} canWrite={canWrite} />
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
              Voir plus de projets
            </Button>
          )}
        </>
      )}
    </div>
  )
}
