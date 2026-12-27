import { useState } from 'react'

import type { StepData } from '@/features/projects/api'

import { useModels, type AiModel, type ModelKind } from './api'
import { costLabel } from './labels'

export interface ModelChoice {
  kind: ModelKind
  /** Du plus cher au moins cher. */
  models: AiModel[]
  /** Modèle utilisé au prochain lancement ; undefined tant que la liste n'est pas chargée. */
  model: AiModel | undefined
  choose: (id: string) => void
  error: boolean
  retry: () => void
  /** Texte du bouton avec le prix qui sera débité : « Générer · 4 crédits ». */
  withCost: (action: string) => string
}

/** Modèle choisi à côté d'un bouton de génération : le choix de l'instant, sinon le dernier de
 *  l'étape (retenu par le serveur), sinon celui proposé d'office. */
export function useModelChoice(kind: ModelKind, stepData?: StepData): ModelChoice {
  const { data: models = [], isError, refetch } = useModels(kind)
  const [chosen, setChosen] = useState<string | null>(null)
  const saved = (stepData?.models as Partial<Record<ModelKind, string>> | undefined)?.[kind]
  const model =
    models.find(({ id }) => id === chosen) ??
    models.find(({ id }) => id === saved) ??
    models.find(({ is_default }) => is_default) ??
    models.at(-1)
  return {
    kind,
    models,
    model,
    choose: setChosen,
    error: isError,
    retry: () => void refetch(),
    withCost: (action) => (model ? `${action} · ${costLabel(model.credits)}` : action),
  }
}
