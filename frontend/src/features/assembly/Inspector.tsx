import type { ReactNode } from 'react'

import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Chip } from '@/components/ui/Chip'
import { Field, TextareaField } from '@/components/ui/Field'
import { Icon, type IconName } from '@/components/ui/Icon'
import { IconButton } from '@/components/ui/IconButton'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { Toggle } from '@/components/ui/Toggle'
import type { VideoQuality } from '@/features/catalog/api'
import { clock } from '@/lib/clock'

import {
  USUAL_LOOK,
  volumeOf,
  type BannerLook,
  type Clip,
  type ExportQuality,
  type Montage,
  type MontageDraft,
  type Period,
  type SubtitleStyle,
} from './api'
import { FontPicker } from './FontPicker'
import { useFont } from './fonts'
import { lettersOf } from './letters'
import { nameOf, type Selection } from './selection'
import { spanOf, type Span } from './span'
import { Swatches } from './Swatches'
import type { Edits } from './useEdits'
import { Volume } from './Volume'

/** Limites du serveur (assembly/rules.py). */
const CTA_MAX = 40
const CAPTION_MAX = 4000
const VOICE_MAX = 200

const STYLES: { value: SubtitleStyle; label: string }[] = [
  { value: 'big_center', label: 'Gros, mot surligné' },
  { value: 'discreet_bottom', label: 'Discret, en bas' },
  { value: 'word_by_word', label: 'Mot par mot' },
]

const SHAPES: { value: NonNullable<BannerLook['shape']>; label: string }[] = [
  { value: 'pill', label: 'Arrondi' },
  { value: 'rounded', label: 'Coins doux' },
  { value: 'square', label: 'Carré' },
  { value: 'none', label: 'Sans fond' },
]

const MOMENTS: { value: Period | null; label: string }[] = [
  { value: null, label: 'À la fin' },
  { value: { start_ms: 0, end_ms: null }, label: 'Toute la vidéo' },
]
const same = (a: Span | null, b: Span | null) => a?.start === b?.start && a?.end === b?.end

const QUALITIES: { value: ExportQuality; label: string }[] = [
  { value: '480p', label: '480p' },
  { value: '720p', label: '720p' },
  { value: '1080p', label: '1080p' },
]

/** Lignes de l'image, pour comparer. Un 360p sort au moins en 480p : rien à signaler. */
const height = (quality: VideoQuality) =>
  quality === '4k' ? 2160 : Math.max(parseInt(quality), 480)

interface PanelProps {
  montage: Montage
  draft: MontageDraft
  edits: Edits
  readOnly: boolean
}

interface InspectorProps extends PanelProps {
  selection: Selection | null
  /** Titre de la musique du montage ; null : aucune. */
  music: string | null
  onLibrary: () => void
  onClose: () => void
  onMethod: () => void
}

/** Les réglages de ce qui est choisi, et rien d'autre. */
export function Inspector({
  selection,
  music,
  onLibrary,
  onClose,
  onMethod,
  ...panel
}: InspectorProps) {
  const clip =
    selection && 'shot' in selection
      ? panel.montage.clips.find(({ shot_id }) => shot_id === selection.shot)
      : undefined
  const about = clip && nameOf(clip)

  if (selection?.kind === 'cta')
    return (
      <Panel icon="tag" title="Bandeau" onClose={onClose}>
        <CtaPanel {...panel} />
      </Panel>
    )
  if (selection?.kind === 'music')
    return (
      <Panel icon="music" title="Musique" onClose={onClose}>
        <MusicPanel {...panel} music={music} onLibrary={onLibrary} />
      </Panel>
    )
  if (clip && selection?.kind === 'subtitles')
    return (
      <Panel icon="type" title="Sous-titres" about={about} onClose={onClose}>
        <SubtitlesPanel {...panel} clip={clip} />
      </Panel>
    )
  if (clip && selection?.kind === 'voice')
    return (
      <Panel icon="mic" title="Voix" about={about} onClose={onClose}>
        <VoicePanel {...panel} clip={clip} />
      </Panel>
    )
  if (clip)
    return (
      <Panel icon="video" title="Vidéo" about={about} onClose={onClose}>
        <VideoPanel {...panel} clip={clip} />
      </Panel>
    )
  return (
    <Panel icon="sliders" title="Toute la vidéo">
      {!panel.readOnly && (
        <p className="text-sm text-t2">
          Cliquez sur un sous-titre, une voix ou la musique pour le régler. Sur la vidéo, glissez
          les textes où vous voulez.
        </p>
      )}
      <QualityPanel {...panel} />
      {!panel.readOnly && (
        <Button variant="quiet" size="sm" icon="left" className="self-start" onClick={onMethod}>
          Changer de méthode
        </Button>
      )}
    </Panel>
  )
}

function Panel({
  icon,
  title,
  about,
  onClose,
  children,
}: {
  icon: IconName
  title: string
  about?: string | undefined
  onClose?: () => void
  children: ReactNode
}) {
  return (
    <section aria-label={title}>
      <Card className="flex flex-col gap-4">
        <div className="flex items-start gap-2.5">
          <Icon name={icon} size={16} className="mt-0.5 shrink-0 text-t2" />
          <div className="min-w-0 flex-1">
            <h2 className="text-sm font-semibold">{title}</h2>
            {about && <p className="text-[13px] text-t2">{about}</p>}
          </div>
          {onClose && (
            <IconButton
              icon="x"
              size="sm"
              tone="quiet"
              label="Fermer ces réglages"
              className="-mt-1.5 -mr-1.5"
              onClick={onClose}
            />
          )}
        </div>
        {children}
      </Card>
    </section>
  )
}

/** Retire l'élément choisi (aussi avec la touche Suppr). */
function Remove({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <Button variant="quiet" size="sm" icon="trash" className="self-start" onClick={onClick}>
      {label}
    </Button>
  )
}

function SubtitlesPanel({ montage, draft, edits, readOnly, clip }: PanelProps & { clip: Clip }) {
  const { settings, clips } = montage
  const own = draft.shots?.[clip.shot_id]
  const shown = draft.subtitles ?? settings.subtitles
  const style = draft.subtitle_style ?? settings.subtitle_style
  useFont(draft.subtitle_font ?? null)

  const all = (
    <Toggle
      label="Sous-titres de toute la vidéo"
      checked={shown}
      disabled={readOnly}
      onChange={(subtitles) => {
        edits.change({ subtitles })
      }}
    />
  )
  if (!shown) return all
  if (own?.subtitles === false)
    return (
      <>
        <p className="text-sm text-t2">Les sous-titres de ce passage sont supprimés.</p>
        {!readOnly && (
          <Button
            variant="ghost"
            icon="refresh"
            onClick={() => {
              edits.setShot(clip.shot_id, { subtitles: true })
            }}
          >
            Remettre les sous-titres
          </Button>
        )}
        {all}
      </>
    )

  /** Change le texte affiché ; le texte dit annule la correction. */
  const write = (shown: string) => {
    const others = Object.fromEntries(
      Object.entries(draft.captions ?? {}).filter(([id]) => id !== clip.shot_id),
    )
    edits.change({
      captions:
        shown === clip.text ? others : { ...others, [clip.shot_id]: { said: clip.text, shown } },
    })
  }
  const fix = draft.captions?.[clip.shot_id]
  const text = fix?.said === clip.text ? fix.shown : clip.text
  const sizeOf = (id: string) => draft.shots?.[id]?.text_size ?? 100
  const size = sizeOf(clip.shot_id)
  const place = own?.place ?? null
  const { widest } = lettersOf(montage, draft, clip, place?.x ?? 0.5)
  const aligned = clips.every(
    ({ shot_id }) =>
      JSON.stringify(draft.shots?.[shot_id]?.place ?? null) === JSON.stringify(place),
  )
  return (
    <>
      <div className="flex flex-col gap-1.5">
        <TextareaField
          label="Texte affiché"
          hint="Change seulement le texte à l’écran, pas la voix."
          maxLength={CAPTION_MAX}
          readOnly={readOnly}
          placeholder="Aucun texte affiché"
          value={text}
          className="max-h-52 min-h-24 [field-sizing:content]"
          onChange={(event) => {
            write(event.target.value)
          }}
        />
        {text !== clip.text && !readOnly && (
          <Button
            variant="quiet"
            size="sm"
            icon="refresh"
            className="self-start"
            onClick={() => {
              write(clip.text)
            }}
          >
            Remettre le texte dit
          </Button>
        )}
      </div>
      <FontPicker
        value={draft.subtitle_font ?? null}
        disabled={readOnly}
        onChange={(subtitle_font) => {
          edits.change({ subtitle_font })
        }}
      />
      <div className="flex flex-col gap-2">
        <Size
          label="Taille des sous-titres"
          range={[50, 200]}
          value={size}
          disabled={readOnly}
          onChange={(text_size) => {
            edits.setShot(clip.shot_id, { text_size })
          }}
        />
        {!readOnly && widest && (
          <p className="text-xs text-t3">
            Le mot « {widest.replace(/[.,;:!?…]+$/, '')} » remplit déjà la largeur : le texte ne
            peut pas être plus grand.
          </p>
        )}
        {!readOnly && clips.some(({ shot_id }) => sizeOf(shot_id) !== size) && (
          <Button
            variant="ghost"
            size="sm"
            className="self-start"
            onClick={() => {
              edits.alignSubtitles({ text_size: size })
            }}
          >
            Même taille pour tous les passages
          </Button>
        )}
      </div>
      <div role="group" aria-label="Style des sous-titres" className="flex flex-col gap-1.5">
        <span className="text-[13px] text-t2">Style</span>
        <div className="flex flex-wrap gap-1.5">
          {STYLES.map(({ value, label }) => (
            <Chip
              key={value}
              selected={value === style}
              disabled={readOnly}
              onClick={() => {
                edits.change({ subtitle_style: value })
              }}
            >
              {label}
            </Chip>
          ))}
        </div>
      </div>
      {!readOnly && (
        <Place
          moved={place !== null}
          onReset={() => {
            edits.setShot(clip.shot_id, { place: null })
          }}
        >
          {place && !aligned && (
            <Button
              variant="ghost"
              size="sm"
              className="self-start"
              onClick={() => {
                edits.alignSubtitles({ place })
              }}
            >
              Même place pour tous les passages
            </Button>
          )}
        </Place>
      )}
      {all}
      {!readOnly && (
        <Remove
          label="Supprimer les sous-titres de ce passage"
          onClick={() => {
            edits.setShot(clip.shot_id, { subtitles: false })
          }}
        />
      )}
    </>
  )
}

/** Taille d'un texte, en pour cent de celle prévue. */
function Size({
  label,
  range: [min, max],
  value,
  disabled,
  onChange,
}: {
  label: string
  range: [number, number]
  value: number
  disabled: boolean
  onChange: (size: number) => void
}) {
  return (
    <label className="flex flex-col gap-1 text-[13px] text-t2">
      <span className="flex justify-between">
        Taille <span className="font-mono text-xs text-t3">{value} %</span>
      </span>
      <input
        type="range"
        aria-label={label}
        min={min}
        max={max}
        step={5}
        value={value}
        disabled={disabled}
        onChange={(event) => {
          onChange(event.target.valueAsNumber)
        }}
        className="h-6 w-full min-w-0 cursor-pointer accent-(--mark)"
      />
    </label>
  )
}

/** Comment déplacer un texte, et le remettre où il était. */
function Place({
  moved,
  onReset,
  children,
}: {
  moved: boolean
  onReset: () => void
  children?: ReactNode
}) {
  return (
    <div className="flex flex-col gap-2">
      <span className="text-[13px] text-t2">Place</span>
      <p className="flex items-center gap-2 text-xs text-t3">
        <Icon name="drag" size={14} className="shrink-0" />
        Glissez le texte directement sur la vidéo.
      </p>
      {children}
      {moved && (
        <Button variant="quiet" size="sm" icon="refresh" className="self-start" onClick={onReset}>
          Remettre à sa place
        </Button>
      )}
    </div>
  )
}

function CtaPanel({ montage, draft, edits, readOnly }: PanelProps) {
  const { settings } = montage
  const shown = draft.cta ?? settings.cta
  const look = { ...USUAL_LOOK, ...draft.cta_look }
  const span = spanOf(montage.clips, draft.cta_time)
  const style = (changes: BannerLook) => {
    edits.change({ cta_look: { ...draft.cta_look, ...changes } })
  }
  return (
    <>
      <Toggle
        label="Afficher le bandeau"
        checked={shown}
        disabled={readOnly}
        onChange={(cta) => {
          edits.change({ cta })
        }}
      />
      {shown && (
        <>
          <Field
            label="Texte du bandeau"
            maxLength={CTA_MAX}
            readOnly={readOnly}
            placeholder={settings.default_cta}
            value={draft.cta_text ?? settings.default_cta}
            onChange={(event) => {
              edits.change({ cta_text: event.target.value })
            }}
          />
          <div role="group" aria-label="Moment du bandeau" className="flex flex-col gap-1.5">
            <span className="text-[13px] text-t2">Moment</span>
            <div className="flex flex-wrap gap-1.5">
              {MOMENTS.map(({ value, label }) => (
                <Chip
                  key={label}
                  selected={same(span, spanOf(montage.clips, value))}
                  disabled={readOnly}
                  onClick={() => {
                    edits.change({ cta_time: value })
                  }}
                >
                  {label}
                </Chip>
              ))}
            </div>
            {!readOnly && (
              <p className="flex items-center gap-2 text-xs text-t3">
                <Icon name="drag" size={14} className="shrink-0" />
                Ou tirez ses deux bouts dans la ligne de temps.
              </p>
            )}
          </div>
          <FontPicker
            value={look.font}
            disabled={readOnly}
            onChange={(font) => {
              style({ font })
            }}
          />
          <div role="group" aria-label="Forme du bandeau" className="flex flex-col gap-1.5">
            <span className="text-[13px] text-t2">Forme</span>
            <div className="flex flex-wrap gap-1.5">
              {SHAPES.map(({ value, label }) => (
                <Chip
                  key={value}
                  selected={value === look.shape}
                  disabled={readOnly}
                  onClick={() => {
                    style({ shape: value })
                  }}
                >
                  {label}
                </Chip>
              ))}
            </div>
          </div>
          {look.shape !== 'none' && (
            <Swatches
              label="Couleur du fond"
              value={look.background}
              disabled={readOnly}
              onChange={(background) => {
                if (background) style({ background })
              }}
            />
          )}
          <Swatches
            label="Couleur du texte"
            value={look.color}
            automatic
            disabled={readOnly}
            onChange={(color) => {
              style({ color })
            }}
          />
          <Size
            label="Taille du bandeau"
            range={[70, 160]}
            value={look.size}
            disabled={readOnly}
            onChange={(size) => {
              style({ size })
            }}
          />
          {!readOnly && (
            <Place
              moved={draft.cta_place != null}
              onReset={() => {
                edits.change({ cta_place: null })
              }}
            />
          )}
        </>
      )}
    </>
  )
}

function VoicePanel({ montage, draft, edits, readOnly, clip }: PanelProps & { clip: Clip }) {
  const volume = volumeOf(montage, draft, clip)
  const usual = (draft.video_volume ?? montage.settings.video_volume) || 100
  const set = (volume: number) => {
    edits.setShot(clip.shot_id, { volume })
  }
  if (volume === 0)
    return (
      <>
        <p className="text-sm text-t2">La voix de ce passage est supprimée.</p>
        {!readOnly && (
          <Button
            variant="ghost"
            icon="refresh"
            onClick={() => {
              set(usual)
            }}
          >
            Remettre la voix
          </Button>
        )}
      </>
    )
  return (
    <>
      <blockquote className="text-sm text-t2">« {clip.text} »</blockquote>
      <Volume
        label="Volume de cette voix"
        value={volume}
        usual={usual}
        max={VOICE_MAX}
        disabled={readOnly}
        onChange={set}
      />
      {!readOnly && (
        <>
          {montage.clips.length > 1 && (
            <Button
              variant="ghost"
              size="sm"
              className="self-start"
              onClick={() => {
                edits.levelVoices(volume)
              }}
            >
              Même volume pour toutes les voix
            </Button>
          )}
          <Remove
            label="Supprimer cette voix"
            onClick={() => {
              set(0)
            }}
          />
          {!clip.voice_media_id && (
            <p className="text-xs text-t3">
              La voix est enregistrée dans la vidéo : la supprimer coupe aussi les bruits du lieu.
            </p>
          )}
        </>
      )}
    </>
  )
}

function VideoPanel({ montage, draft, edits, readOnly, clip }: PanelProps & { clip: Clip }) {
  const volume = volumeOf(montage, draft, clip)
  return (
    <>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
        <dt className="text-t3">Partie</dt>
        <dd>{clip.part}</dd>
        <dt className="text-t3">Durée</dt>
        <dd>{clock(clip.duration_ms)}</dd>
        <dt className="text-t3">Qualité</dt>
        <dd>{montage.quality}</dd>
      </dl>
      {clip.text ? (
        <p className="text-xs text-t3">
          Sa voix et ses sous-titres se règlent sur leurs lignes, dans la ligne de temps.
        </p>
      ) : (
        <Volume
          label="Son de cette vidéo"
          value={volume}
          usual={100}
          max={VOICE_MAX}
          disabled={readOnly}
          onChange={(volume) => {
            edits.setShot(clip.shot_id, { volume })
          }}
        />
      )}
    </>
  )
}

function MusicPanel({
  montage,
  draft,
  edits,
  readOnly,
  music,
  onLibrary,
}: PanelProps & Pick<InspectorProps, 'music' | 'onLibrary'>) {
  const { settings } = montage
  if (!music) return <p className="text-sm text-t3">Aucune musique.</p>
  return (
    <>
      <div className="flex items-center gap-2.5 rounded-control bg-panel-2 px-3 py-2">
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
          edits.change({ music_volume })
        }}
        onAutomatic={() => {
          edits.change({ music_volume: null })
        }}
      />
      <Toggle
        label="Baisser la musique quand le talent parle"
        checked={draft.music_ducking ?? settings.music_ducking}
        disabled={readOnly}
        onChange={(music_ducking) => {
          edits.change({ music_ducking })
        }}
      />
      {!readOnly && (
        <Remove
          label="Supprimer la musique"
          onClick={() => {
            edits.change({ music_id: null })
          }}
        />
      )}
    </>
  )
}

function QualityPanel({ montage, draft, edits, readOnly }: PanelProps) {
  const quality = draft.quality ?? montage.settings.quality
  return (
    <div className="flex flex-col gap-2">
      <span className="text-[13px] text-t2">Qualité de l’export</span>
      {readOnly ? (
        <p className="text-sm">MP4 en {quality}</p>
      ) : (
        <SegmentedControl
          label="Qualité de l’export"
          options={QUALITIES}
          value={quality}
          onChange={(chosen) => {
            edits.change({ quality: chosen })
          }}
        />
      )}
      {parseInt(quality) > height(montage.quality) && (
        <p className="text-xs text-t3">
          Vos vidéos ont été générées en {montage.quality} : le fichier sera plus grand, mais pas
          plus net.
        </p>
      )}
    </div>
  )
}
