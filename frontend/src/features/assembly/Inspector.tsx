import { useRef, type ReactNode } from 'react'

import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Chip } from '@/components/ui/Chip'
import { Field } from '@/components/ui/Field'
import { Icon } from '@/components/ui/Icon'
import { IconButton } from '@/components/ui/IconButton'
import { Input } from '@/components/ui/Input'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { Toggle } from '@/components/ui/Toggle'
import type { VideoQuality } from '@/features/catalog/api'

import type { Clip, ExportQuality, Montage, MontageDraft, SubtitleStyle } from './api'

/** Limites du serveur (assembly/rules.py). */
const CTA_MAX = 40
const CAPTION_MAX = 200

const STYLES: { value: SubtitleStyle; label: string }[] = [
  { value: 'big_center', label: 'Gros, mot surligné' },
  { value: 'discreet_bottom', label: 'Discret, en bas' },
  { value: 'word_by_word', label: 'Mot par mot' },
]

const QUALITIES: { value: ExportQuality; label: string }[] = [
  { value: '480p', label: '480p' },
  { value: '720p', label: '720p' },
  { value: '1080p', label: '1080p' },
]

/** Lignes de l'image, pour comparer. Un 360p sort au moins en 480p : rien à signaler. */
const height = (quality: VideoQuality) =>
  quality === '4k' ? 2160 : Math.max(parseInt(quality), 480)

interface InspectorProps {
  montage: Montage
  draft: MontageDraft
  change: (changes: Partial<MontageDraft>) => void
  clip: Clip | undefined
  index: number
  /** Une ligne est en cours de correction : l'aperçu s'y place (ms depuis le début du plan). */
  onLine: (start: number) => void
  /** Titre de la musique du montage ; null : aucune. */
  music: string | null
  onLibrary: () => void
  readOnly: boolean
}

/** Réglages du montage : sous-titres du plan choisi, bandeau final, sons, qualité du fichier. */
export function Inspector({
  montage,
  draft,
  change,
  clip,
  index,
  onLine,
  music,
  onLibrary,
  readOnly,
}: InspectorProps) {
  const { settings } = montage
  const cta = draft.cta ?? settings.cta
  const quality = draft.quality ?? settings.quality

  const shown = draft.subtitles ?? settings.subtitles
  const style = draft.subtitle_style ?? settings.subtitle_style
  const fixes = (clip && draft.captions?.[clip.shot_id]) ?? {}

  /** Corrige une ligne de ce plan ; son texte d'origine annule la correction. */
  const setLine = (number: number, said: string, shown: string) => {
    if (!clip) return
    const others = Object.fromEntries(
      Object.entries(fixes).filter(([line]) => line !== String(number)),
    )
    change({
      captions: {
        ...draft.captions,
        [clip.shot_id]: shown === said ? others : { ...others, [number]: { said, shown } },
      },
    })
  }

  return (
    <Card padding="none" className="flex flex-col divide-y divide-(--card-line) px-4">
      <Section title="Sous-titres">
        <Toggle
          label="Afficher sur la vidéo"
          checked={shown}
          disabled={readOnly}
          onChange={(subtitles) => {
            change({ subtitles })
          }}
        />
        {shown && (
          <>
            <div role="group" aria-label="Style des sous-titres" className="flex flex-wrap gap-1.5">
              {STYLES.map(({ value, label }) => (
                <Chip
                  key={value}
                  selected={value === style}
                  disabled={readOnly}
                  onClick={() => {
                    change({ subtitle_style: value })
                  }}
                >
                  {label}
                </Chip>
              ))}
            </div>
            {clip && clip.lines.length > 0 && (
              <fieldset className="flex flex-col gap-1.5">
                <legend className="mb-1.5 text-[13px] text-t2">
                  Plan {index + 1} · {clip.title}
                </legend>
                {clip.lines.map(({ said, cue }, number) => {
                  const fix = fixes[number]
                  return (
                    <Input
                      key={number}
                      aria-label={`Ligne ${String(number + 1)}`}
                      maxLength={CAPTION_MAX}
                      readOnly={readOnly}
                      placeholder="Ligne masquée"
                      value={fix?.said === said ? fix.shown : said}
                      onFocus={() => {
                        onLine(cue.start_ms)
                      }}
                      onChange={(event) => {
                        setLine(number, said, event.target.value)
                      }}
                    />
                  )
                })}
                <p className="text-xs text-t3">
                  Change seulement le texte affiché, pas la voix. Videz une ligne pour la masquer.
                </p>
              </fieldset>
            )}
          </>
        )}
      </Section>

      <Section title="Bandeau final">
        <Toggle
          label="Afficher à la fin de la vidéo"
          checked={cta}
          disabled={readOnly}
          onChange={(on) => {
            change({ cta: on })
          }}
        />
        {cta && (
          <Field
            label="Texte du bandeau"
            maxLength={CTA_MAX}
            readOnly={readOnly}
            placeholder={settings.default_cta}
            value={draft.cta_text ?? settings.default_cta}
            onChange={(event) => {
              change({ cta_text: event.target.value })
            }}
          />
        )}
      </Section>

      <Section title="Voix">
        <Volume
          label="Volume des voix"
          value={draft.video_volume ?? settings.video_volume}
          usual={100}
          disabled={readOnly}
          onChange={(video_volume) => {
            change({ video_volume })
          }}
        />
      </Section>

      <Section title="Musique">
        {music ? (
          <>
            <div className="flex items-center gap-2.5 rounded-control bg-panel-2 px-3 py-2">
              <Icon name="music" size={15} className="shrink-0 text-t3" />
              <span className="min-w-0 flex-1 truncate text-sm">{music}</span>
              {!readOnly && (
                <Button variant="quiet" size="sm" onClick={onLibrary}>
                  Changer
                </Button>
              )}
            </div>
            <Volume
              label="Volume de la musique"
              value={draft.music_volume ?? settings.default_music_volume}
              usual={settings.default_music_volume}
              automatic={draft.music_volume == null}
              disabled={readOnly}
              onChange={(music_volume) => {
                change({ music_volume })
              }}
              onAutomatic={() => {
                change({ music_volume: null })
              }}
            />
            <Toggle
              label="Baisser la musique quand le talent parle"
              checked={draft.music_ducking ?? settings.music_ducking}
              disabled={readOnly}
              onChange={(music_ducking) => {
                change({ music_ducking })
              }}
            />
          </>
        ) : readOnly ? (
          <p className="text-sm text-t3">Aucune musique.</p>
        ) : (
          <Button variant="ghost" icon="music" onClick={onLibrary}>
            Choisir une musique
          </Button>
        )}
      </Section>

      <Section title="Qualité de l’export">
        {readOnly ? (
          <p className="text-sm text-t2">MP4 en {quality}</p>
        ) : (
          <SegmentedControl
            label="Qualité de l’export"
            options={QUALITIES}
            value={quality}
            onChange={(chosen) => {
              change({ quality: chosen })
            }}
          />
        )}
        {parseInt(quality) > height(montage.quality) && (
          <p className="text-xs text-t3">
            Vos vidéos ont été générées en {montage.quality} : le fichier sera plus grand, mais pas
            plus net.
          </p>
        )}
      </Section>
    </Card>
  )
}

/** Un volume, comme dans un logiciel de montage : curseur, son coupé, et automatique si possible. */
function Volume({
  label,
  value,
  usual,
  automatic = false,
  disabled,
  onChange,
  onAutomatic,
}: {
  label: string
  value: number
  /** Remis quand on rétablit un son coupé dès l'arrivée. */
  usual: number
  automatic?: boolean
  disabled: boolean
  onChange: (value: number) => void
  onAutomatic?: () => void
}) {
  const before = useRef(usual)
  const muted = value === 0
  return (
    <div className="flex flex-col gap-1 text-[13px] text-t2">
      <div className="flex items-center justify-between gap-2">
        {label}
        <span className="flex items-center gap-2">
          {onAutomatic && (
            <Chip
              selected={automatic}
              disabled={disabled}
              className="h-6 px-2 text-xs"
              onClick={onAutomatic}
            >
              Automatique
            </Chip>
          )}
          <span className="w-10 text-right font-mono text-xs text-t3">{value} %</span>
        </span>
      </div>
      <div className="flex items-center gap-2">
        <IconButton
          icon={muted ? 'mute' : 'volume'}
          size="sm"
          tone="quiet"
          label={`${muted ? 'Rétablir' : 'Couper'} : ${label.toLowerCase()}`}
          disabled={disabled}
          onClick={() => {
            if (!muted) before.current = value
            onChange(muted ? before.current : 0)
          }}
        />
        <input
          type="range"
          aria-label={label}
          min={0}
          max={100}
          step={5}
          value={value}
          disabled={disabled}
          onChange={(event) => {
            onChange(event.target.valueAsNumber)
          }}
          className="h-6 w-full min-w-0 cursor-pointer accent-(--mark)"
        />
      </div>
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="flex flex-col gap-3 py-4">
      <h2 className="text-sm font-semibold">{title}</h2>
      {children}
    </section>
  )
}
