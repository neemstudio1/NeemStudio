import { useSearchParams } from 'react-router-dom'

import { PageHeader } from '@/components/layout/PageHeader'
import { Chip } from '@/components/ui/Chip'
import { Skeleton } from '@/components/ui/Skeleton'

import { useStudios, type StudioCategory } from './api'
import { CatalogError } from './CatalogError'
import { STUDIO_FILTERS } from './labels'
import { StudioCard } from './StudioCard'

const grid = 'grid grid-cols-2 gap-2 sm:gap-3 md:grid-cols-[repeat(auto-fill,minmax(230px,1fr))]'

function isCategory(value: string | null): value is StudioCategory {
  return STUDIO_FILTERS.some((filter) => filter.value !== 'all' && filter.value === value)
}

/** Bibliothèque des Studios : filtre par catégorie, mémorisé dans l'URL (?categorie=). */
export function StudiosPage() {
  const [params, setParams] = useSearchParams()
  const raw = params.get('categorie')
  const category = isCategory(raw) ? raw : 'all'
  const { data: studios, isPending, isError, refetch } = useStudios()

  const count = (value: 'all' | StudioCategory) =>
    studios?.filter((studio) => value === 'all' || studio.categories.includes(value)).length ?? 0
  const shown = studios?.filter((s) => category === 'all' || s.categories.includes(category))

  return (
    <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-6">
      <PageHeader
        title="Studios guidés"
        description="Un Studio = un format créatif avec son propre parcours. Le casting, le script et les plans changent selon le format."
      />
      <div
        role="group"
        aria-label="Filtrer les Studios"
        className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1"
      >
        {STUDIO_FILTERS.map((filter) => (
          <Chip
            key={filter.value}
            selected={category === filter.value}
            onClick={() => {
              setParams(filter.value === 'all' ? {} : { categorie: filter.value }, {
                replace: true,
              })
            }}
          >
            {filter.label}
            {studios && (
              <span className="font-mono text-[11px] text-t3">{count(filter.value)}</span>
            )}
          </Chip>
        ))}
      </div>

      {isError ? (
        <CatalogError onRetry={() => void refetch()} />
      ) : isPending ? (
        <ul className={grid} aria-label="Chargement des Studios">
          {Array.from({ length: 8 }, (_, index) => (
            <li key={index}>
              <Skeleton className="aspect-[4/5] w-full rounded-card" />
            </li>
          ))}
        </ul>
      ) : (
        <ul className={grid}>
          {shown?.map((studio) => (
            <li key={studio.id}>
              <StudioCard studio={studio} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
