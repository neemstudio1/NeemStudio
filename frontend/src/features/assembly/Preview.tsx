import type { CSSProperties } from 'react'

import { Chip } from '@/components/ui/Chip'
import { Icon } from '@/components/ui/Icon'
import { IconButton } from '@/components/ui/IconButton'
import { Skeleton } from '@/components/ui/Skeleton'
import type { Media } from '@/features/media/api'
import { useDataSaverStore } from '@/features/media/dataSaver'
import { useRenewOnError } from '@/features/media/useRenewOnError'

import type { Clip, Layout, Line, SubtitleStyle } from './api'
import { clock } from './time'
import type { Playback } from './usePlayback'

interface PreviewProps {
  clips: Clip[]
  ratio: string
  layout: Layout
  medias: Map<string, Media>
  music: string | null
  onMusicError: () => void
  playback: Playback
  /** null : masqués. */
  subtitles: SubtitleStyle | null
  /** Texte du bandeau final ; null : aucun. */
  cta: string | null
  safe: boolean
  onSafe: (shown: boolean) => void
}

/** Durée du fondu du bandeau (comme dans le fichier). */
const FADE_MS = 400

const percent = (part: number) => `${String(part * 100)}%`
/** Part du plus petit côté de l'image. */
const unit = (part: number) => `${String(part * 100)}cqmin`

/** Le montage, tel qu'il sera exporté : vidéos à la suite, textes, voix off et musique. */
export function Preview({
  clips,
  ratio,
  layout,
  medias,
  music,
  onMusicError,
  playback,
  subtitles,
  cta,
  safe,
  onSafe,
}: PreviewProps) {
  const dataSaver = useDataSaverStore((state) => state.enabled)
  const { index, inside, playing, time, total, bindVideo, bindVoice, bindMusic } = playback
  const [across = 9, down = 16] = ratio.split(':').map(Number)
  const clip = clips[index]
  const cue = clip?.lines.find((l) => l.cue.start_ms <= inside && inside < l.cue.end_ms)?.cue
  const banner = clip?.shows_cta ? cta : null
  // Le fondu du bandeau : comme dans le fichier, seulement au premier plan qui le montre.
  const opacity = clips[index - 1]?.shows_cta ? 1 : Math.min(inside / FADE_MS, 1)

  return (
    <div className="flex min-w-0 flex-col overflow-hidden rounded-card border border-(--card-line) bg-[#050505]">
      <div className="grid flex-1 place-items-center bg-[radial-gradient(ellipse_at_50%_40%,#151515,#050505_70%)] p-3.5">
        <div
          role="group"
          aria-label="Aperçu de la vidéo"
          className="relative overflow-hidden rounded-xl bg-black shadow-[0_20px_60px_rgba(0,0,0,.6)] [container-type:size]"
          style={{
            aspectRatio: `${String(across)} / ${String(down)}`,
            width: `min(100%, calc(min(56dvh, 600px) * ${String(across / down)}))`,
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

          {subtitles && cue && cue.text !== '' && (
            <Subtitle
              cue={cue}
              now={inside}
              style={subtitles}
              layout={layout}
              raised={banner !== null}
            />
          )}
          {banner && (
            <div
              className="pointer-events-none absolute flex justify-center"
              style={{
                left: percent(layout.side),
                right: percent(layout.side),
                bottom: percent(layout.cta_bottom),
                opacity,
              }}
            >
              <span
                data-testid="bandeau"
                className="grid h-[2.18em] place-items-center rounded-full bg-white px-[1.03em] font-[750] whitespace-nowrap text-[#121216]"
                style={{ fontSize: ctaSize(banner, layout, across / down) }}
              >
                {banner}
              </span>
            </div>
          )}
          {safe && layout.covered_bottom > 0 && <Covered layout={layout} />}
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
        {layout.covered_bottom > 0 && (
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
      </div>
    </div>
  )
}

/** Comme dans le fichier : sur une seule ligne, un texte long est écrit plus petit. */
function ctaSize(text: string, layout: Layout, shape: number): string {
  const size = layout.cta_size
  // Largeur libre, en parts du plus petit côté.
  const room = (1 - 2 * layout.side) * Math.max(shape, 1) - 2.06 * size
  const width = text.length * 0.5 * size
  return unit(size * Math.min(room / width, 1))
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
  layout,
  raised,
}: {
  cue: Line['cue']
  now: number
  style: SubtitleStyle
  layout: Layout
  raised: boolean
}) {
  const { size, bottom, over_cta } = layout.styles[style]
  const spoken = Math.max(cue.words.filter(({ start_ms }) => start_ms <= now).length - 1, 0)
  return (
    <p
      data-testid="sous-titre"
      className={`pointer-events-none absolute text-center leading-[1.35] font-bold text-balance text-white [paint-order:stroke_fill] ${OUTLINE[style]}`}
      style={{
        left: percent(layout.side),
        right: percent(layout.side),
        bottom: percent(raised ? over_cta : bottom),
        fontSize: unit(size),
      }}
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
