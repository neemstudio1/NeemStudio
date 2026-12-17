import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { PageHeader } from '@/components/layout/PageHeader'
import { Badge } from '@/components/ui/Badge'
import { Chip } from '@/components/ui/Chip'
import { Icon } from '@/components/ui/Icon'
import { Input } from '@/components/ui/Input'
import { Skeleton } from '@/components/ui/Skeleton'

import { useFormats, type AdFormat, type FormatChannel } from './api'
import { CatalogError } from './CatalogError'
import { CatalogImage } from './CatalogImage'
import { FORMAT_CATEGORIES } from './labels'

const PAGE: Record<FormatChannel, { title: string; description: string }> = {
  meta: {
    title: 'Meta Ads',
    description:
      'Les formats publicitaires Facebook et Instagram : images, carrousels et vidéos prêtes à diffuser.',
  },
  social: {
    title: 'TikTok & Reels',
    description: 'Les formats qui marchent sur TikTok, Reels et Shorts, pensés pour le scroll.',
  },
}

const MEDIA_LABEL: Record<AdFormat['media_kind'], string> = {
  image: 'Image',
  video: 'Vidéo',
  carousel: 'Carrousel',
}

const grid = 'grid grid-cols-2 gap-2 sm:gap-3 md:grid-cols-[repeat(auto-fill,minmax(210px,1fr))]'

/** Normalise pour une recherche insensible à la casse et aux accents. */
function fold(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase()
}

/** Catalogue des formats d'un canal (/meta-ads, /tiktok-reels), groupés par catégorie. */
export function FormatsPage({ channel }: { channel: FormatChannel }) {
  const categories = FORMAT_CATEGORIES[channel]
  const [params, setParams] = useSearchParams()
  const raw = params.get('categorie')
  const category = categories.some((item) => item.value === raw) ? raw : null
  const [query, setQuery] = useState('')
  const { data: formats, isPending, isError, refetch } = useFormats(channel)

  const needle = fold(query.trim())
  const matching = formats?.filter(
    (format) => !needle || fold(`${format.name} ${format.description}`).includes(needle),
  )
  const sections = categories
    .filter((item) => category === null || item.value === category)
    .map((item) => ({
      ...item,
      formats: matching?.filter((format) => format.category === item.value) ?? [],
    }))
    .filter((section) => section.formats.length > 0)

  return (
    <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-6">
      <PageHeader title={PAGE[channel].title} description={PAGE[channel].description} />
      <div className="flex flex-col gap-3 md:flex-row md:items-center">
        <div
          role="group"
          aria-label="Filtrer les formats"
          className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1"
        >
          <Chip
            selected={category === null}
            onClick={() => {
              setParams({}, { replace: true })
            }}
          >
            Tous
            {matching && <span className="font-mono text-[11px] text-t3">{matching.length}</span>}
          </Chip>
          {categories.map((item) => (
            <Chip
              key={item.value}
              selected={category === item.value}
              onClick={() => {
                setParams({ categorie: item.value }, { replace: true })
              }}
            >
              {item.label}
              {matching && (
                <span className="font-mono text-[11px] text-t3">
                  {matching.filter((format) => format.category === item.value).length}
                </span>
              )}
            </Chip>
          ))}
        </div>
        <label className="relative md:ml-auto md:w-64">
          <span className="sr-only">Rechercher un format</span>
          <Icon
            name="search"
            size={15}
            className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-t3"
          />
          <Input
            type="search"
            value={query}
            placeholder="Rechercher un format"
            className="pl-9"
            onChange={(event) => {
              setQuery(event.target.value)
            }}
          />
        </label>
      </div>

      {isError ? (
        <CatalogError onRetry={() => void refetch()} />
      ) : isPending ? (
        <ul className={grid} aria-label="Chargement des formats">
          {Array.from({ length: 8 }, (_, index) => (
            <li key={index}>
              <Skeleton className="aspect-[4/5] w-full rounded-card" />
            </li>
          ))}
        </ul>
      ) : sections.length === 0 ? (
        <p className="text-t2">Aucun format ne correspond à « {query.trim()} ».</p>
      ) : (
        sections.map((section) => (
          <section
            key={section.value}
            aria-labelledby={`cat-${section.value}`}
            className="flex flex-col gap-3"
          >
            <h2 id={`cat-${section.value}`} className="font-semibold">
              {section.label}
              <span className="ml-2 font-mono text-[12px] font-normal text-t3">
                {section.formats.length}
              </span>
            </h2>
            <ul className={grid}>
              {section.formats.map((format) => (
                <li key={format.id}>
                  <FormatCard format={format} />
                </li>
              ))}
            </ul>
          </section>
        ))
      )}
    </div>
  )
}

function FormatCard({ format }: { format: AdFormat }) {
  const body = (
    <>
      <div className="relative">
        <CatalogImage src={format.image_url} zoomOnHover className="aspect-[4/5] w-full" />
        <div className="absolute top-2 left-2 flex gap-1">
          <Badge variant="code">{MEDIA_LABEL[format.media_kind]}</Badge>
          {format.duration_hint && <Badge variant="code">{format.duration_hint}</Badge>}
        </div>
      </div>
      <div className="flex flex-1 flex-col gap-1 p-3">
        <b className="text-sm font-semibold">{format.name}</b>
        <p className="line-clamp-2 text-[13px] text-t3 max-sm:hidden">{format.description}</p>
        <span className="mt-auto pt-1.5 text-[12px] font-medium">
          {format.studio_id ? (
            <span className="text-acc">Studio {format.studio_name} ›</span>
          ) : (
            <span className="text-t3">Bientôt</span>
          )}
        </span>
      </div>
    </>
  )
  const frame =
    'flex h-full flex-col overflow-hidden rounded-card border border-(--card-line) bg-panel'
  return format.studio_id ? (
    <Link
      to={`/studios/${format.studio_id}`}
      className={`group ${frame} transition-colors hover:border-line-2`}
    >
      {body}
    </Link>
  ) : (
    <div className={`${frame} opacity-80`} aria-disabled="true">
      {body}
    </div>
  )
}
