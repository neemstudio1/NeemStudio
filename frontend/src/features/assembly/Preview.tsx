import { useRef, useState, type CSSProperties } from 'react'

import { Chip } from '@/components/ui/Chip'
import { Icon } from '@/components/ui/Icon'
import { IconButton } from '@/components/ui/IconButton'
import { Skeleton } from '@/components/ui/Skeleton'
import type { Media } from '@/features/media/api'
import { useDataSaverStore } from '@/features/media/dataSaver'
import { useRenewOnError } from '@/features/media/useRenewOnError'
import { clock } from '@/lib/clock'

import {
  subtitled,
  type Clip,
  type Layout,
  type Line,
  type Montage,
  type MontageDraft,
  type Spot,
  type SubtitleStyle,
} from './api'
import { Banner } from './Banner'
import { familyOf, useFont, type FontName } from './fonts'
import { lettersOf } from './letters'
import { Movable } from './Movable'
import { TOP } from './place'
import { isSelected, type Selection } from './selection'
import { spanOf } from './span'
import { useFullScreen } from './useFullScreen'
import type { Playback } from './usePlayback'

interface PreviewProps {
  montage: Montage
  /** Réglages à l'écran, même pas encore enregistrés. */
  draft: MontageDraft
  medias: Map<string, Media>
  music: string | null
  onMusicError: () => void
  playback: Playback
  safe: boolean
  onSafe: (shown: boolean) => void
  /** Montage complet : textes et vidéo se choisissent à l'écran. */
  selection?: Selection | null
  onSelect?: (selection: Selection) => void
  /** Absent : rien ne se déplace. */
  onMove?: ((kind: 'subtitles' | 'cta', spot: Spot) => void) | undefined
}

/** Durée du fondu du bandeau (comme dans le fichier). */
const FADE_MS = 400

const percent = (part: number) => `${String(part * 100)}%`
/** Part du plus petit côté de l'image. */
const unit = (part: number) => `${String(part * 100)}cqmin`

/** Le montage, tel qu'il sera exporté : vidéos à la suite, textes, voix off et musique. */
export function Preview({
  montage,
  draft,
  medias,
  music,
  onMusicError,
  playback,
  safe,
  onSafe,
  selection: picked = null,
  onSelect: select,
  onMove: move,
}: PreviewProps) {
  const { clips, ratio, layout, settings } = montage
  const frame = useRef<HTMLDivElement>(null)
  const screen = useFullScreen(frame, playback.toggle)
  // En plein écran, on regarde : rien ne se choisit ni ne se déplace.
  const [selection, onSelect, onMove] = screen.open
    ? [null, undefined, undefined]
    : [picked, select, move]
  // null : aucun texte n'est en train d'être déplacé ; sinon, il est au milieu ou non.
  const [drag, setDrag] = useState<boolean | null>(null)
  const dataSaver = useDataSaverStore((state) => state.enabled)
  const { index, inside, playing, time, total, bindVideo, bindVoice, bindMusic } = playback
  const [across = 9, down = 16] = ratio.split(':').map(Number)
  const clip = clips[index]
  const cue = clip?.lines.find((line) => line.start_ms <= inside && inside < line.end_ms)
  const style = draft.subtitle_style ?? settings.subtitle_style
  const font = draft.subtitle_font ?? null
  useFont(font)
  const span = (draft.cta ?? settings.cta) ? spanOf(clips, draft.cta_time) : null
  const banner =
    span && span.start <= time && (time < span.end || span.end === total)
      ? (draft.cta_text ?? '').trim() || settings.default_cta
      : null
  const { bottom, over_cta } = layout.styles[style]
  // Resté à sa place, le bandeau pousse les sous-titres de tout le plan vers le haut.
  const from = time - inside
  const crossed = span && span.start < from + (clip?.duration_ms ?? 0) && span.end > from
  const usual = crossed && !draft.cta_place ? over_cta : bottom
  const opacity = span ? Math.min((time - span.start) / FADE_MS, 1) : 1

  return (
    <div
      ref={frame}
      data-testid="lecteur"
      className={`flex min-w-0 flex-col bg-[#050505] ${
        screen.open
          ? 'fixed inset-0 z-100'
          : 'overflow-hidden rounded-card border border-(--card-line)'
      }`}
    >
      <div className="grid flex-1 place-items-center bg-[radial-gradient(ellipse_at_50%_40%,#151515,#050505_70%)] p-3.5">
        <div
          role="group"
          aria-label="Aperçu de la vidéo"
          onClick={screen.open ? playback.toggle : undefined}
          onPointerDown={() => {
            if (clip) onSelect?.({ kind: 'video', shot: clip.shot_id })
          }}
          // Dans le montage complet, la vidéo laisse la ligne de temps à l'écran.
          className={`relative overflow-hidden rounded-xl bg-black shadow-[0_20px_60px_rgba(0,0,0,.6)] [container-type:size] ${
            screen.open
              ? '[--tall:calc(100dvh-88px)]'
              : `[--tall:min(56dvh,600px)] ${select ? 'lg:[--tall:clamp(360px,calc(100dvh-612px),600px)]' : ''}`
          }`}
          style={{
            aspectRatio: `${String(across)} / ${String(down)}`,
            width: `min(100%, calc(var(--tall) * ${String(across / down)}))`,
          }}
        >
          {clips.map((clip, position) => (
            <ClipVideo
              key={clip.shot_id}
              clip={clip}
              media={medias.get(clip.media_id)}
              shown={position === index}
              preload={dataSaver ? 'metadata' : 'auto'}
              bind={bindVideo}
            />
          ))}
          {clips.map((clip) => {
            const url = clip.voice_media_id && medias.get(clip.voice_media_id)?.url
            return url ? (
              <audio
                key={clip.shot_id}
                crossOrigin="anonymous"
                src={url}
                preload="auto"
                ref={(element) => {
                  bindVoice(clip.shot_id, element)
                }}
              />
            ) : null
          })}
          {music && (
            <audio src={music} loop preload="auto" ref={bindMusic} onError={onMusicError} />
          )}

          {clip && cue && subtitled(montage, draft, clip) && (
            <Movable
              label="Sous-titres, à déplacer"
              spot={draft.shots?.[clip.shot_id]?.place ?? { x: 0.5, bottom: usual }}
              layout={layout}
              top={TOP.subtitles}
              selected={isSelected(selection, 'subtitles', clip.shot_id)}
              onDrag={setDrag}
              onSelect={
                onSelect &&
                (() => {
                  onSelect({ kind: 'subtitles', shot: clip.shot_id })
                })
              }
              onMove={
                onMove &&
                ((spot) => {
                  onMove('subtitles', spot)
                })
              }
            >
              {({ x }) => (
                <Subtitle
                  cue={cue}
                  now={inside}
                  style={style}
                  font={font}
                  size={unit(lettersOf(montage, draft, clip, x).size)}
                />
              )}
            </Movable>
          )}
          {banner && (
            <Movable
              label="Bandeau, à déplacer"
              spot={draft.cta_place ?? { x: 0.5, bottom: layout.cta_bottom }}
              layout={layout}
              top={TOP.cta}
              selected={isSelected(selection, 'cta')}
              onDrag={setDrag}
              opacity={selection?.kind === 'cta' ? 1 : opacity}
              onSelect={
                onSelect &&
                (() => {
                  onSelect({ kind: 'cta' })
                })
              }
              onMove={
                onMove &&
                ((spot) => {
                  onMove('cta', spot)
                })
              }
            >
              {({ x }) => (
                <Banner
                  text={banner}
                  look={draft.cta_look ?? {}}
                  layout={layout}
                  x={x}
                  shape={across / down}
                />
              )}
            </Movable>
          )}
          {drag && (
            <span
              aria-hidden="true"
              className="pointer-events-none absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-[#ffc633]"
            />
          )}
          {(safe || drag !== null) && layout.covered_bottom > 0 && <Covered layout={layout} />}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2.5 border-t border-white/10 px-3 py-2">
        <IconButton
          icon="left"
          label="Revenir au début"
          tone="quiet"
          className="text-white/70 hover:bg-white/10 hover:text-white"
          onClick={() => {
            playback.seek(0)
          }}
        />
        <button
          type="button"
          aria-label={playing ? 'Pause' : 'Lecture'}
          onClick={playback.toggle}
          className="grid size-10 place-items-center rounded-full bg-white text-black transition-transform hover:scale-105"
        >
          <Icon name={playing ? 'pause' : 'play'} size={16} />
        </button>
        <span className="font-mono text-xs text-white/70">
          {clock(time)} / {clock(total)}
        </span>
        {screen.open && (
          <input
            type="range"
            aria-label="Avancer dans la vidéo"
            aria-valuetext={clock(time)}
            min={0}
            max={total}
            step={100}
            value={time}
            onChange={(event) => {
              playback.seek(event.target.valueAsNumber)
            }}
            className="h-6 min-w-24 flex-1 cursor-pointer accent-white"
          />
        )}
        {layout.covered_bottom > 0 && !screen.open && (
          <Chip
            icon="shield"
            selected={safe}
            className="ml-auto"
            onClick={() => {
              onSafe(!safe)
            }}
          >
            Zones cachées par TikTok
          </Chip>
        )}
        <IconButton
          icon={screen.open ? 'x' : 'expand'}
          label={screen.open ? 'Quitter le plein écran' : 'Voir en plein écran'}
          tone="quiet"
          className={`text-white/70 hover:bg-white/10 hover:text-white ${layout.covered_bottom > 0 || screen.open ? '' : 'ml-auto'}`}
          onClick={screen.toggle}
        />
      </div>
    </div>
  )
}

const OUTLINE: Record<SubtitleStyle, string> = {
  big_center: '[-webkit-text-stroke:.22em_#121216]',
  discreet_bottom: '[-webkit-text-stroke:.16em_#121216]',
  word_by_word: '[-webkit-text-stroke:.22em_#121216]',
}

/** Une ligne, dans le style choisi : mêmes tailles et mêmes moments que dans le fichier. */
function Subtitle({
  cue,
  now,
  style,
  font,
  size,
}: {
  cue: Line
  now: number
  style: SubtitleStyle
  font: FontName | null
  size: string
}) {
  const spoken = Math.max(cue.words.filter(({ start_ms }) => start_ms <= now).length - 1, 0)
  return (
    <p
      data-testid="sous-titre"
      className={`text-center leading-[1.35] font-bold text-balance text-white [paint-order:stroke_fill] ${OUTLINE[style]}`}
      style={{ fontFamily: familyOf(font), fontSize: size }}
    >
      {style === 'discreet_bottom' ? (
        cue.text
      ) : style === 'word_by_word' ? (
        <span key={spoken} className="inline-block animate-[neem-word_120ms_ease-out]">
          {cue.words[spoken]?.text}
        </span>
      ) : (
        cue.words.map((word, number) => (
          <span key={number} className={number === spoken ? 'text-[#ffc633]' : undefined}>
            {number > 0 && ' '}
            {word.text}
          </span>
        ))
      )}
    </p>
  )
}

function ClipVideo({
  clip,
  media,
  shown,
  preload,
  bind,
}: {
  clip: Clip
  media: Media | undefined
  shown: boolean
  preload: 'auto' | 'metadata'
  bind: Playback['bindVideo']
}) {
  const renew = useRenewOnError(media?.url ?? null)
  if (!media?.url)
    return shown ? <Skeleton className="absolute inset-0 size-full rounded-none" /> : null
  return (
    <video
      ref={(element) => {
        bind(clip.shot_id, element)
      }}
      // Demandé par l'amplificateur (level.ts) pour un fichier d'une autre adresse.
      crossOrigin="anonymous"
      src={media.url}
      poster={media.thumbnail_url ?? undefined}
      aria-label={clip.title}
      aria-hidden={!shown}
      playsInline
      preload={preload}
      onError={renew}
      className={`absolute inset-0 size-full object-cover ${shown ? '' : 'invisible'}`}
    />
  )
}

const STRIPES =
  'bg-[repeating-linear-gradient(135deg,rgba(244,145,35,.3)_0_8px,rgba(244,145,35,.12)_8px_16px)] border-dashed border-[#f49123]'

/** Ce que l'application de TikTok ou de Reels recouvre : textes en bas, boutons à droite. */
function Covered({ layout }: { layout: Layout }) {
  const sides: CSSProperties = { height: percent(layout.covered_bottom) }
  return (
    <div aria-hidden="true" className="pointer-events-none">
      <div
        className={`absolute inset-x-0 bottom-0 flex items-start justify-center border-t pt-1.5 ${STRIPES}`}
        style={sides}
      >
        <span className="rounded-sm bg-black/70 px-1.5 text-[10px] leading-4 font-semibold text-white">
          Caché par TikTok
        </span>
      </div>
      <div
        className={`absolute right-0 h-1/3 border-t border-l ${STRIPES}`}
        style={{ bottom: percent(layout.covered_bottom), width: percent(layout.covered_right) }}
      />
    </div>
  )
}
