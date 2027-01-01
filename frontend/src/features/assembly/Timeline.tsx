import type { CSSProperties, ReactNode } from 'react'

import { Icon, type IconName } from '@/components/ui/Icon'
import type { Media } from '@/features/media/api'

import type { Clip } from './api'
import { clock } from './time'
import type { Playback } from './usePlayback'

interface TimelineProps {
  clips: Clip[]
  medias: Map<string, Media>
  playback: Playback
  subtitles: boolean
  musicName: string | null
}

/** Les plans dans l'ordre, et ce qui est posé dessus. */
export function Timeline({ clips, medias, playback, subtitles, musicName }: TimelineProps) {
  const { time, total, starts, seek } = playback
  const width = (clip: Clip) => ({ flex: `${String(clip.duration_ms)} 1 0` })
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
      <div className="relative grid grid-cols-[26px_minmax(0,1fr)] gap-y-1.5 sm:grid-cols-[100px_minmax(0,1fr)]">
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
          className="h-5 w-full cursor-pointer accent-(--mark)"
        />
        <Track icon="video" label="Vidéo" height="h-[46px]">
          {clips.map((clip, index) => (
            <button
              key={clip.shot_id}
              type="button"
              aria-pressed={index === playback.index}
              aria-label={`Plan ${String(index + 1)}, ${clip.title}`}
              onClick={() => {
                seek(starts[index] ?? 0)
              }}
              style={width(clip)}
              className="relative min-w-0 overflow-hidden rounded-[7px] border border-line bg-s3 transition-colors hover:border-line-2 aria-pressed:border-mark"
            >
              <Poster media={medias.get(clip.media_id)} />
              <span className="absolute top-1 left-1.5 rounded-sm bg-black/60 px-1 font-mono text-[10px] text-white">
                {clip.part}
              </span>
            </button>
          ))}
        </Track>
        <Track icon="type" label="Sous-titres" height="h-[26px]">
          {clips.map((clip) => (
            <Block key={clip.shot_id} style={width(clip)} off={!subtitles}>
              {clip.lines
                .map(({ cue }) => cue.text)
                .filter(Boolean)
                .join(' ')}
            </Block>
          ))}
        </Track>
        <Track icon="mic" label="Voix" height="h-[26px]">
          {clips.map((clip) => (
            <Block key={clip.shot_id} style={width(clip)} off={!clip.text}>
              {clip.voice_media_id ? 'Voix off' : clip.text ? 'Dans la vidéo' : 'Aucune'}
            </Block>
          ))}
        </Track>
        <Track icon="music" label="Musique" height="h-[26px]">
          <Block style={{ flex: 1 }} off={!musicName}>
            {musicName ?? 'Aucune'}
          </Block>
        </Track>
        <div
          aria-hidden="true"
          className="pointer-events-none absolute top-5 right-0 bottom-0 left-[26px] sm:left-[100px]"
        >
          <span
            className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-mark"
            style={{ left: `${String(total ? (100 * time) / total : 0)}%` }}
          />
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
  height,
  children,
}: {
  icon: IconName
  label: string
  height: string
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
  off,
  style,
  children,
}: {
  off: boolean
  style: CSSProperties
  children: ReactNode
}) {
  return (
    <div
      style={style}
      className={`min-w-0 truncate rounded-[7px] border border-line bg-panel-2 px-1.5 text-[11px] leading-6 text-t2 ${off ? 'opacity-40' : ''}`}
    >
      {children}
    </div>
  )
}
