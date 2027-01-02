import { useRef, type CSSProperties, type PointerEvent, type ReactNode } from 'react'

import { Icon, type IconName } from '@/components/ui/Icon'
import type { Media } from '@/features/media/api'
import { clock } from '@/lib/clock'

import { subtitled, volumeOf, type Clip, type Montage, type MontageDraft, type Period } from './api'
import { BannerTrack } from './BannerTrack'
import { isSelected, nameOf, type Selection } from './selection'
import { periodOf, spanOf } from './span'
import type { Playback } from './usePlayback'

interface TimelineProps {
  montage: Montage
  draft: MontageDraft
  medias: Map<string, Media>
  playback: Playback
  musicName: string | null
  selection: Selection | null
  onSelect: (selection: Selection) => void
  /** Le bandeau est étiré ; absent : rien ne se change. */
  onStretch?: ((time: Period | null) => void) | undefined
}

/** Graduations : au plus huit, à des secondes rondes. */
function marks(total: number) {
  const step = [1, 2, 5, 10, 15, 30].find((seconds) => total / 1000 / seconds <= 8) ?? 60
  return Array.from({ length: Math.floor(total / 1000 / step) + 1 }, (_, n) => n * step)
}

const width = (clip: Clip) => ({ flex: `${String(clip.duration_ms)} 1 0` })

/** Une piste par sorte d'élément. Chaque bloc se choisit ; le panneau de droite le règle. Appuyer
 *  n'importe où y amène la lecture, et glisser la déplace. */
export function Timeline({
  montage,
  draft,
  medias,
  playback,
  musicName,
  selection,
  onSelect,
  onStretch,
}: TimelineProps) {
  const { clips, settings } = montage
  const { time, total, seek } = playback
  const lanes = useRef<HTMLDivElement>(null)
  const grip = useRef<{ x: number; moved: boolean } | null>(null)
  const head = { left: `${String(total ? (100 * time) / total : 0)}%` }

  const follow = (event: PointerEvent) => {
    const frame = lanes.current?.getBoundingClientRect()
    if (frame?.width) seek((total * (event.clientX - frame.left)) / frame.width)
  }
  const press = (event: PointerEvent<HTMLDivElement>) => {
    const start = lanes.current?.getBoundingClientRect().left ?? 0
    // Les noms des pistes, à gauche, ne déplacent rien.
    if (event.button !== 0 || event.clientX < start - 8) return
    playback.pause()
    grip.current = { x: event.clientX, moved: false }
    follow(event)
  }
  const drag = (event: PointerEvent<HTMLDivElement>) => {
    const held = grip.current
    if (!held || (!held.moved && Math.abs(event.clientX - held.x) < 3)) return
    // Le geste continue hors de la ligne de temps, et ne choisit aucun bloc en finissant.
    if (!held.moved) event.currentTarget.setPointerCapture(event.pointerId)
    held.moved = true
    follow(event)
  }
  const release = () => {
    grip.current = null
  }
  const cta = draft.cta ?? settings.cta
  const span = spanOf(clips, draft.cta_time)
  const ctaText = (draft.cta_text ?? '').trim() || settings.default_cta
  const pick = (chosen: Selection) => ({
    selected: isSelected(selection, chosen.kind, 'shot' in chosen ? chosen.shot : undefined),
    onClick: () => {
      onSelect(chosen)
    },
  })

  return (
    <section
      aria-label="Ligne de temps"
      className="rounded-card border border-(--card-line) bg-panel px-3 py-2.5 select-none"
    >
      <div className="mb-1 flex items-baseline gap-2">
        <h2 className="text-sm font-semibold">Ligne de temps</h2>
        <span className="font-mono text-xs text-t3">
          {clips.length} vidéo{clips.length > 1 ? 's' : ''} · {clock(total)}
        </span>
      </div>
      <div
        onPointerDown={press}
        onPointerMove={drag}
        onPointerUp={release}
        onPointerCancel={release}
        className="relative grid touch-pan-y grid-cols-[26px_minmax(0,1fr)] gap-y-1.5 sm:grid-cols-[100px_minmax(0,1fr)]"
      >
        <span />
        <input
          type="range"
          aria-label="Position dans la vidéo"
          aria-valuetext={clock(time)}
          min={0}
          max={total}
          step={100}
          value={time}
          onChange={(event) => {
            seek(event.target.valueAsNumber)
          }}
          // Pour le clavier et les lecteurs d'écran : la règle et la barre le montrent.
          className="peer pointer-events-none col-start-2 row-start-1 h-6 w-full opacity-0"
        />
        <div
          aria-hidden="true"
          className="relative col-start-2 row-start-1 h-6 cursor-ew-resize border-b border-line"
        >
          {marks(total).map((second) => (
            <span
              key={second}
              style={{ left: `${String((100_000 * second) / total)}%` }}
              className="absolute bottom-0 h-1.5 border-l border-line-2"
            >
              {second * 1000 < 0.96 * total && (
                <span className="absolute bottom-1.5 left-0 font-mono text-[10px] leading-3 whitespace-nowrap text-t3">
                  {second} s
                </span>
              )}
            </span>
          ))}
        </div>
        <Track icon="video" label="Vidéo" height="h-[46px]">
          {clips.map((clip) => (
            <Block
              key={clip.shot_id}
              label={`Vidéo, ${nameOf(clip)}`}
              style={width(clip)}
              {...pick({ kind: 'video', shot: clip.shot_id })}
            >
              <Poster media={medias.get(clip.media_id)} />
              <span className="absolute top-1 left-1.5 rounded-sm bg-black/60 px-1 font-mono text-[10px] leading-4 text-white">
                {clip.part}
              </span>
            </Block>
          ))}
        </Track>
        <Track icon="type" label="Sous-titres">
          {clips.map((clip) => {
            const text = clip.lines.map((line) => line.text).join(' ')
            const removed = draft.shots?.[clip.shot_id]?.subtitles === false
            return (
              <Block
                key={clip.shot_id}
                label={`Sous-titres, ${nameOf(clip)}`}
                style={width(clip)}
                off={!subtitled(montage, draft, clip)}
                disabled={!clip.text}
                {...pick({ kind: 'subtitles', shot: clip.shot_id })}
              >
                {!clip.text ? 'Aucun' : removed ? 'Supprimés' : text || 'Sans texte'}
              </Block>
            )
          })}
        </Track>
        <Track icon="tag" label="Bandeau">
          {span && (
            <BannerTrack
              span={span}
              total={total}
              marks={[...playback.starts, time]}
              onGrab={() => {
                playback.pause()
                onSelect({ kind: 'cta' })
              }}
              onStretch={
                cta && onStretch
                  ? (next, at) => {
                      onStretch(periodOf(clips, next))
                      seek(at)
                    }
                  : undefined
              }
            >
              <Block
                label="Bandeau"
                style={{ flex: 1, paddingInline: 18 }}
                off={!cta}
                {...pick({ kind: 'cta' })}
              >
                {cta ? ctaText : 'Supprimé'}
              </Block>
            </BannerTrack>
          )}
        </Track>
        <Track icon="mic" label="Voix">
          {clips.map((clip) => {
            const volume = volumeOf(montage, draft, clip)
            return (
              <Block
                key={clip.shot_id}
                label={`Voix, ${nameOf(clip)}`}
                style={width(clip)}
                off={!clip.text || volume === 0}
                disabled={!clip.text}
                {...pick({ kind: 'voice', shot: clip.shot_id })}
              >
                {!clip.text
                  ? 'Aucune'
                  : volume === 0
                    ? 'Supprimée'
                    : `Voix${volume === 100 ? '' : ` · ${String(volume)} %`}`}
              </Block>
            )
          })}
        </Track>
        <Track icon="music" label="Musique">
          <Block label="Musique" style={{ flex: 1 }} off={!musicName} {...pick({ kind: 'music' })}>
            {musicName ?? 'Aucune'}
          </Block>
        </Track>
        <div
          ref={lanes}
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 right-0 left-[26px] peer-focus-visible:[&>span>span]:outline-2 sm:left-[100px]"
        >
          <span className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-mark" style={head}>
            <span className="absolute top-2 left-1/2 h-4 w-3 -translate-x-1/2 rounded-t-[3px] rounded-b-full bg-mark outline-offset-2 outline-mark" />
          </span>
        </div>
      </div>
    </section>
  )
}

function Poster({ media }: { media: Media | undefined }) {
  return media?.thumbnail_url ? (
    <img
      src={media.thumbnail_url}
      alt=""
      className="absolute inset-0 size-full object-cover object-[50%_35%] opacity-70"
    />
  ) : null
}

function Track({
  icon,
  label,
  height = 'h-7',
  children,
}: {
  icon: IconName
  label: string
  height?: string
  children: ReactNode
}) {
  return (
    <>
      <span className={`flex items-center gap-1.5 text-xs text-t2 ${height}`}>
        <Icon name={icon} size={14} />
        <span className="max-sm:sr-only">{label}</span>
      </span>
      <div className={`flex gap-0.5 ${height}`}>{children}</div>
    </>
  )
}

function Block({
  label,
  selected,
  off = false,
  disabled = false,
  style,
  onClick,
  children,
}: {
  label: string
  selected: boolean
  off?: boolean
  /** Rien à régler ici. */
  disabled?: boolean
  style: CSSProperties
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={selected}
      disabled={disabled}
      style={style}
      onClick={onClick}
      className={`relative min-w-0 truncate overflow-hidden rounded-[7px] border px-2 text-left text-[11px] transition-colors enabled:cursor-pointer ${
        selected
          ? 'border-mark bg-(--chip-on) text-t1 shadow-[inset_0_0_0_1px_var(--mark)]'
          : `border-line bg-panel-2 text-t2 enabled:hover:border-line-2 enabled:hover:text-t1 ${off ? 'border-dashed opacity-60' : ''}`
      }`}
    >
      {children}
    </button>
  )
}
