import type { VideoQuality } from '@/features/catalog/api'
import { CatalogError } from '@/features/catalog/CatalogError'
import { costLabel } from '@/features/catalog/labels'
import { useBalance } from '@/features/credits/api'

import { useVideoEstimate, type Project } from './api'

/** Durée comptée quand le projet n'en impose pas (même valeur que le script). */
const DEFAULT_DURATION_S = 30

function qualityLabel(quality: VideoQuality) {
  return quality === '4k' ? '4K' : quality
}

interface VideoQualityFieldProps {
  project: Project
  readOnly: boolean
  onChange: (quality: VideoQuality) => void
}

/** « Qualité de la vidéo » : le prix de départ de chaque qualité, et l'estimation du projet. */
export function VideoQualityField({ project, readOnly, onChange }: VideoQualityFieldProps) {
  const duration = project.target_duration_s ?? DEFAULT_DURATION_S
  const { data, isPending, isError, refetch } = useVideoEstimate(duration, project.ratio)
  const balance = useBalance()
  const chosen = data?.qualities.find(({ quality }) => quality === project.video_quality)

  if (isError) return <CatalogError onRetry={() => void refetch()} />
  return (
    <div className="flex flex-col gap-2.5">
      {readOnly ? (
        <p className="text-sm text-t2">Vidéo en {qualityLabel(project.video_quality)}</p>
      ) : (
        <fieldset disabled={!project.can_change_quality} className="flex flex-col gap-1.5">
          <legend className="mb-1.5 text-[13px] font-medium text-t2">Qualité de la vidéo</legend>
          {isPending && <p className="text-xs text-t3">Calcul des prix…</p>}
          {data?.qualities.map(({ quality, credits }) => (
            <label
              key={quality}
              className="flex cursor-pointer items-baseline justify-between gap-3 rounded-control border border-(--card-line) px-3 py-2 transition-colors hover:border-line-2 has-checked:border-mark has-disabled:cursor-default has-disabled:opacity-60 has-focus-visible:outline-2 has-focus-visible:outline-mark"
            >
              <input
                type="radio"
                name={`qualite-${project.id}`}
                className="sr-only"
                checked={quality === project.video_quality}
                onChange={() => {
                  onChange(quality)
                }}
              />
              <b className="text-sm font-semibold">{qualityLabel(quality)}</b>
              <small className="text-xs text-t3">à partir de {costLabel(credits)}</small>
            </label>
          ))}
          {!project.can_change_quality && (
            <p className="text-xs text-t3">
              La génération est lancée : la qualité ne peut plus changer.
            </p>
          )}
        </fieldset>
      )}
      <div className="flex flex-col gap-0.5 rounded-control bg-panel-2 px-3 py-2.5">
        <p className="text-sm font-semibold" aria-live="polite">
          Vidéo : environ {chosen ? costLabel(chosen.credits) : '…'}
        </p>
        <p className="text-xs text-t3">
          Pour {duration} s. Fiches, voix et montage en plus.
          {balance.data && <> Solde : {costLabel(balance.data.available)}.</>}
        </p>
      </div>
    </div>
  )
}
