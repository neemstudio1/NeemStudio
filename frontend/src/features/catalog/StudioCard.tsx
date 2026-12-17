import { Link } from 'react-router-dom'

import { Badge } from '@/components/ui/Badge'

import type { ProjectStep, Studio } from './api'
import { CatalogImage } from './CatalogImage'
import { CASTING_LABEL } from './labels'

const ALL_STEPS: ProjectStep[] = ['product', 'script', 'cast', 'refs', 'board', 'gen', 'preview']

/** Carte d'un Studio (bibliothèque) : visuel plein cadre, légende sur dégradé. */
export function StudioCard({ studio }: { studio: Studio }) {
  const steps = new Set(studio.steps.map((step) => step.key))
  return (
    <Link
      to={`/studios/${studio.id}`}
      className="group relative isolate block aspect-[4/5] overflow-hidden rounded-card border border-(--card-line) bg-s2 transition-[transform,border-color,box-shadow] duration-300 ease-neem hover:-translate-y-0.5 hover:border-line-2 hover:shadow-[0_18px_40px_rgba(0,0,0,.35)]"
    >
      <CatalogImage src={studio.image_url} className="absolute inset-0 size-full" zoomOnHover />
      <span
        aria-hidden="true"
        className="absolute inset-0 bg-[linear-gradient(180deg,transparent_40%,rgba(0,0,0,.84)_100%)]"
      />
      <span className="absolute top-2.5 left-2.5 flex gap-1.5">
        {studio.format_code && <Badge variant="code">{studio.format_code}</Badge>}
        {studio.is_hot && <Badge variant="new">Hot</Badge>}
      </span>
      <span className="absolute top-2.5 right-2.5">
        <Badge variant="code">{CASTING_LABEL[studio.profile.casting]}</Badge>
      </span>
      <span className="absolute inset-x-3 bottom-3 flex flex-col text-white">
        <b className="text-[15px] leading-tight font-semibold tracking-[-0.01em]">{studio.name}</b>
        <span className="mt-1 line-clamp-2 text-xs leading-snug text-white/72 max-[760px]:hidden">
          {studio.description}
        </span>
        <span aria-hidden="true" className="mt-2 flex gap-[3px]">
          {ALL_STEPS.map((step) => (
            <i
              key={step}
              className={`h-[3px] flex-1 rounded-sm bg-white/30 ${steps.has(step) ? '' : 'opacity-25'}`}
            />
          ))}
        </span>
        <span className="mt-1.5 text-[11.5px] text-white/65">
          {studio.steps.length} étapes · {studio.profile.script_label}
        </span>
      </span>
    </Link>
  )
}
