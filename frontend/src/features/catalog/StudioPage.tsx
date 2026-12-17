import { Link, useParams } from 'react-router-dom'

import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Skeleton } from '@/components/ui/Skeleton'
import { ApiError } from '@/lib/api/client'

import { useStudio, type Studio } from './api'
import { CatalogError } from './CatalogError'
import { CatalogImage } from './CatalogImage'
import { CASTING_LABEL, STUDIO_FILTERS } from './labels'

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

/** Présentation d'un Studio (/studios/:id) : parcours, casting, script, décors. */
export function StudioPage() {
  const { id = '' } = useParams()
  const valid = UUID.test(id)
  const { data: studio, isPending, isError, error, refetch } = useStudio(valid ? id : '')

  const notFound = !valid || (error instanceof ApiError && error.status === 404)
  if (notFound) return <StudioNotFound />

  return (
    <div className="mx-auto flex w-full max-w-[1120px] flex-col gap-6">
      <nav aria-label="Fil d’Ariane" className="text-[13px] text-t3">
        <Link to="/studios" className="hover:text-t1">
          Studios
        </Link>
        <span aria-hidden="true"> › </span>
        <span className="text-t2">{studio?.name ?? '…'}</span>
      </nav>
      {isError ? (
        <CatalogError onRetry={() => void refetch()} />
      ) : isPending ? (
        <div className="grid gap-6 md:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          <Skeleton className="aspect-[4/5] w-full rounded-card" />
          <div className="flex flex-col gap-3">
            <Skeleton className="h-9 w-2/3" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-40 w-full rounded-card" />
          </div>
        </div>
      ) : (
        <StudioDetail studio={studio} />
      )}
    </div>
  )
}

function StudioDetail({ studio }: { studio: Studio }) {
  const { profile } = studio
  const categories = STUDIO_FILTERS.filter(
    (filter) => filter.value !== 'all' && studio.categories.includes(filter.value),
  )
  return (
    <div className="grid items-start gap-6 md:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <CatalogImage
        src={studio.image_url}
        className="aspect-[4/5] w-full rounded-card border border-(--card-line) max-md:aspect-[16/10]"
      />
      <div className="flex min-w-0 flex-col gap-5">
        <PageHeader
          title={studio.name}
          description={studio.description}
          eyebrow={studio.format_code ? `Format ${studio.format_code}` : undefined}
        />
        <div className="flex flex-wrap gap-1.5">
          {studio.is_hot && <Badge variant="new">Hot</Badge>}
          {categories.map((category) => (
            <Badge key={category.value}>{category.label}</Badge>
          ))}
          <Badge>{CASTING_LABEL[profile.casting]}</Badge>
          <Badge>{profile.script_label}</Badge>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="lg" icon="plus" disabled aria-describedby="creer-projet-aide">
            Créer un projet
          </Button>
          <span id="creer-projet-aide" className="text-[13px] text-t3">
            Les projets arrivent très bientôt.
          </span>
        </div>

        <Card>
          <h2 className="mb-3 font-semibold">Le parcours · {studio.steps.length} étapes</h2>
          <ol className="flex flex-col gap-2.5">
            {studio.steps.map((step, index) => (
              <li key={step.key} className="flex items-start gap-3">
                <span className="grid size-6 shrink-0 place-items-center rounded-full bg-s3 font-mono text-xs text-t2">
                  {index + 1}
                </span>
                <span className="flex flex-col">
                  <b className="text-sm font-semibold">{step.label}</b>
                  <span className="text-[13px] text-t3">{step.description}</span>
                </span>
              </li>
            ))}
          </ol>
        </Card>

        {profile.roles.length > 0 && (
          <Card>
            <h2 className="mb-3 font-semibold">Casting</h2>
            <ul className="grid gap-2 sm:grid-cols-2">
              {profile.roles.map((role) => (
                <li key={role.key} className="rounded-tile bg-panel-2 px-3 py-2.5">
                  <b className="text-sm font-semibold">{role.label}</b>
                  <p className="text-[13px] text-t3">{role.description}</p>
                </li>
              ))}
            </ul>
          </Card>
        )}

        {profile.settings.length > 0 && (
          <Card>
            <h2 className="mb-3 font-semibold">Décors proposés</h2>
            <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {profile.settings.map((setting) => (
                <li key={setting.label} className="flex flex-col gap-1.5">
                  <CatalogImage
                    src={setting.image_url}
                    className="aspect-[4/3] w-full rounded-tile"
                  />
                  <span className="text-[13px] text-t2">{setting.label}</span>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </div>
  )
}

function StudioNotFound() {
  return (
    <div className="mx-auto flex w-full max-w-[1120px] flex-col gap-4">
      <PageHeader title="Studio introuvable" eyebrow="Studios" />
      <p className="text-t2">Ce Studio n’existe pas ou n’est plus proposé.</p>
      <Link to="/studios" className="font-semibold text-acc">
        Voir tous les Studios
      </Link>
    </div>
  )
}
