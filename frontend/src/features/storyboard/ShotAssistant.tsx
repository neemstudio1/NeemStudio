import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { TextareaField } from '@/components/ui/Field'
import { Icon } from '@/components/ui/Icon'
import { Modal } from '@/components/ui/Modal'
import { Select } from '@/components/ui/Select'
import { useModels } from '@/features/catalog/api'
import { costLabel } from '@/features/catalog/labels'
import type { ProjectRatio } from '@/features/projects/api'
import { qualityLabel } from '@/features/projects/quality'

import { AngleIcon } from './AngleIcon'
import { ANGLES } from './angles'
import type { Shot, ShotChanges, Storyboard } from './api'
import { shotName } from './picture'

const ALL_DURATIONS = Array.from({ length: 60 }, (_, index) => index + 1)

interface ShotAssistantProps {
  board: Storyboard
  shot: Shot
  ratio: ProjectRatio
  readOnly: boolean
  update: (changes: ShotChanges) => void
}

/** Panneau de droite : déroulé de la vidéo, durée, angle de caméra et fiches de référence. */
export function ShotAssistant({ board, shot, ratio, readOnly, update }: ShotAssistantProps) {
  return (
    <aside
      aria-label="Assistant IA"
      className="flex min-w-0 flex-col gap-5 rounded-card border border-(--card-line) bg-panel p-4"
    >
      <div className="flex items-center gap-2">
        <Icon name="spark" size={16} className="text-acc" />
        <h2 className="flex-1 font-semibold">Assistant IA</h2>
        <span className="text-xs text-t2">{costLabel(shot.credits)}</span>
      </div>

      {/* Le déroulé automatique suit les autres champs : le champ repart de sa nouvelle valeur. */}
      <PromptField
        key={shot.prompt}
        board={board}
        shot={shot}
        readOnly={readOnly}
        update={update}
      />

      <div className="flex flex-wrap items-center gap-1.5">
        <Pill icon="ratio" label="Ratio" value={ratio} />
        <Pill icon="hd" label="Qualité" value={qualityLabel(board.quality)} />
        <Pill icon="video" label="Modèle" value={shot.model.name} />
        <DurationSelect board={board} shot={shot} readOnly={readOnly} update={update} />
      </div>
      {shot.in_pieces && (
        <p className="text-xs text-warn">
          {shot.model.name} ne fait pas {shot.duration_s} s en une fois : cette vidéo sera tournée
          en plusieurs morceaux enchaînés.
        </p>
      )}

      <fieldset disabled={readOnly} className="flex flex-col">
        <legend className="mb-2 text-[13px] font-medium text-t2">Angle de caméra</legend>
        <div className="grid grid-cols-2 gap-1.5">
          {ANGLES.map(({ value, label, hint }) => (
            <label
              key={value}
              className="flex cursor-pointer flex-col items-center gap-0.5 rounded-tile border border-(--card-line) px-2 py-2.5 text-center text-t2 transition-colors hover:border-line-2 has-checked:border-mark has-checked:text-t1 has-disabled:cursor-default has-focus-visible:outline-2 has-focus-visible:outline-mark"
            >
              <input
                type="radio"
                name={`angle-${shot.id}`}
                className="sr-only"
                checked={shot.angle === value}
                onChange={() => {
                  update({ angle: value })
                }}
              />
              <AngleIcon angle={value} />
              <b className="text-xs font-semibold">{label}</b>
              <small className="text-[11px] text-t3">{hint}</small>
            </label>
          ))}
        </div>
      </fieldset>

      {board.sheets.length > 0 && (
        <section aria-label="Références" className="flex flex-col gap-2">
          <h3 className="text-[13px] font-medium text-t2">Références de la vidéo</h3>
          <ul className="grid grid-cols-2 gap-1.5">
            {board.sheets.map((sheet) => (
              <li
                key={`${sheet.kind}-${sheet.role ?? ''}`}
                className="overflow-hidden rounded-tile border border-(--card-line) bg-panel-2"
              >
                {sheet.url && (
                  <img
                    src={sheet.thumbnail_url ?? sheet.url}
                    alt=""
                    loading="lazy"
                    className="aspect-video w-full object-cover"
                  />
                )}
                <span className="block truncate px-2 py-1 text-[11px] text-t2" title={sheet.label}>
                  {sheet.label}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </aside>
  )
}

function PromptField({ board, shot, readOnly, update }: Omit<ShotAssistantProps, 'ratio'>) {
  const [prompt, setPrompt] = useState(shot.prompt)
  const [showing, setShowing] = useState(false)
  return (
    <div className="flex flex-col gap-1.5">
      <TextareaField
        label="Déroulé de la vidéo"
        rows={9}
        maxLength={6000}
        readOnly={readOnly}
        value={prompt}
        hint={`Ce qu’on voit pendant ces ${String(shot.duration_s)} s, comptées depuis le début de cette vidéo. Le décor, la tenue, la voix et le texte s’y ajoutent.`}
        onChange={(event) => {
          setPrompt(event.target.value)
        }}
        onBlur={() => {
          const next = prompt.trim()
          if (next !== shot.prompt) update({ prompt: next || null })
        }}
      />
      <div>
        <Button
          variant="ghost"
          size="sm"
          icon="eye"
          onClick={() => {
            setShowing(true)
          }}
        >
          Voir le prompt complet
        </Button>
      </div>
      {showing && (
        <Modal
          title={`Prompt complet · ${shotName(board.shots.indexOf(shot))}`}
          onClose={() => {
            setShowing(false)
          }}
        >
          <p className="mb-3 text-sm text-t2">
            Ce que recevra {shot.model.name}, avec les fiches de référence et la voix.
          </p>
          <p className="max-h-[60dvh] overflow-y-auto rounded-tile bg-panel-2 p-3 text-[13px] leading-relaxed whitespace-pre-wrap text-t1">
            {shot.full_prompt}
          </p>
        </Modal>
      )}
    </div>
  )
}

function Pill({
  icon,
  label,
  value,
}: {
  icon: 'ratio' | 'hd' | 'video'
  label: string
  value: string
}) {
  return (
    <span className="inline-flex h-8 max-w-full items-center gap-1.5 rounded-full bg-panel-2 px-3 text-xs text-t2">
      <Icon name={icon} size={12} />
      <span className="sr-only">{label} : </span>
      <span className="truncate">{value}</span>
    </span>
  )
}

/** Durée du plan : celles que son modèle accepte, et celle du texte s'il est plus long. */
function DurationSelect({ board, shot, readOnly, update }: Omit<ShotAssistantProps, 'ratio'>) {
  const { data = [] } = useModels('video_ref', {
    quality: board.quality,
    durations: [shot.duration_s],
  })
  const accepted = data.find(({ id }) => id === shot.model.id)?.durations_s ?? ALL_DURATIONS
  const longer = shot.needed_s > Math.max(...accepted) ? [shot.needed_s] : []
  const options = [...new Set([...accepted, ...longer, shot.duration_s])].sort((a, b) => a - b)
  return (
    <Select
      aria-label="Durée du plan"
      disabled={readOnly}
      value={String(shot.duration_s)}
      onChange={(event) => {
        update({ duration_s: Number(event.target.value) })
      }}
      options={options.map((s) => ({ value: String(s), label: `${String(s)} s` }))}
    />
  )
}
