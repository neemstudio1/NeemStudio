import { useModels, type VideoQuality } from '@/features/catalog/api'
import { costLabel } from '@/features/catalog/labels'
import type { ModelChoice } from '@/features/catalog/useModelChoice'

/** Modèles vidéo de la qualité du projet, avec leur prix pour ces plans. `modelId` : celui choisi,
 *  ou null quand les plans n'ont pas tous le même. */
export function useVideoModels(
  quality: VideoQuality,
  durations: number[],
  modelId: string | null,
  choose: (id: string) => void,
): ModelChoice {
  const { data = [], isError, refetch } = useModels('video_ref', { quality, durations })
  const models = data.map((model) => ({
    ...model,
    credits: model.duration_credits ?? model.credits,
  }))
  const model = models.find(({ id }) => id === modelId)
  return {
    kind: 'video_ref',
    models,
    model,
    choose,
    error: isError,
    retry: () => void refetch(),
    withCost: (action) => (model ? `${action} · ${costLabel(model.credits)}` : action),
  }
}
