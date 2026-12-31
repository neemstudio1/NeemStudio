import { Select } from '@/components/ui/Select'

import { CatalogError } from './CatalogError'
import { costLabel } from './labels'
import type { ModelChoice } from './useModelChoice'

interface ModelPickerProps {
  choice: ModelChoice
  disabled?: boolean
  label?: string
  /** Affiché tant qu'aucun modèle n'est choisi. */
  placeholder?: string
  className?: string
}

/** Choix du modèle d'IA à côté d'un bouton de génération : nom, badge et prix en crédits. */
export function ModelPicker({
  choice,
  disabled = false,
  label = 'Modèle d’IA',
  placeholder = 'Chargement…',
  className = '',
}: ModelPickerProps) {
  const { models, model, choose, error, retry } = choice
  if (error) return <CatalogError onRetry={retry} />
  return (
    <Select
      aria-label={label}
      className={className}
      disabled={disabled || models.length === 0}
      value={model?.id ?? ''}
      onChange={(event) => {
        if (event.target.value) choose(event.target.value)
      }}
      options={[
        ...(model ? [] : [{ value: '', label: models.length > 0 ? placeholder : 'Chargement…' }]),
        ...models.map(({ id, name, badge, credits }) => ({
          value: id,
          label: [name, badge, costLabel(credits)].filter(Boolean).join(' · '),
        })),
      ]}
    />
  )
}
