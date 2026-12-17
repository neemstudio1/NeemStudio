import { useId } from 'react'

import { Badge } from '@/components/ui/Badge'
import { Skeleton } from '@/components/ui/Skeleton'

import { useModels, type ModelKind } from './api'
import { CatalogError } from './CatalogError'
import { costLabel } from './labels'

interface ModelPickerProps {
  kind: ModelKind
  /** id du modèle choisi ; null : aucun. */
  value: string | null
  onChange: (id: string) => void
  label?: string
}

/** Choix d'un modèle IA d'un type donné : nom, fournisseur, coût en crédits. */
export function ModelPicker({ kind, value, onChange, label = 'Modèle IA' }: ModelPickerProps) {
  const name = useId()
  const { data: models, isPending, isError, refetch } = useModels(kind)

  if (isError) return <CatalogError onRetry={() => void refetch()} />
  if (isPending)
    return (
      <div className="flex flex-col gap-2" aria-label={`Chargement : ${label}`}>
        {Array.from({ length: 3 }, (_, index) => (
          <Skeleton key={index} className="h-14 w-full rounded-tile" />
        ))}
      </div>
    )

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-semibold">{label}</legend>
      {models.map((model) => (
        <label
          key={model.id}
          className="flex cursor-pointer items-center gap-3 rounded-tile border border-(--card-line) bg-panel px-3.5 py-2.5 transition-colors hover:border-line-2 has-checked:border-mark has-checked:shadow-[inset_0_0_0_1px_var(--mark)] has-focus-visible:outline-2 has-focus-visible:outline-mark"
        >
          <input
            type="radio"
            name={name}
            value={model.id}
            checked={value === model.id}
            onChange={() => {
              onChange(model.id)
            }}
            className="sr-only"
          />
          <span className="flex min-w-0 flex-1 flex-col">
            <span className="flex items-center gap-2">
              <b className="truncate text-sm font-semibold">{model.name}</b>
              {model.badge && <Badge variant="new">{model.badge}</Badge>}
            </span>
            <span className="text-[12px] text-t3">{model.provider}</span>
          </span>
          <span className="shrink-0 font-mono text-[12px] text-t2">{costLabel(model)}</span>
        </label>
      ))}
    </fieldset>
  )
}
