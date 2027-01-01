import { useEffect, useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Chip } from '@/components/ui/Chip'
import { Icon } from '@/components/ui/Icon'
import { IconButton } from '@/components/ui/IconButton'
import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { Toggle } from '@/components/ui/Toggle'

import { MOODS, useRemoveTrack, useTracks, type Mood, type Track } from './api'
import { ImportMusicModal } from './ImportMusicModal'
import { useTrackPlayer, type ListenStatus } from './useTrackPlayer'

/** Le lecteur de la vidéo, pour entendre une musique avec elle. */
export interface VideoListening {
  playing: boolean
  /** Part déjà lue, de 0 à 1. */
  progress: number
  /** Musique entendue avec la vidéo ; null : celle du montage. */
  trackId: string | null
  /** Son fichier n'a pas pu être lu. */
  failed: boolean
  /** Relit la vidéo depuis le début, avec cette musique. */
  start: (track: Track) => void
  resume: () => void
  pause: () => void
}

interface MusicLibraryProps {
  video: VideoListening
  /** Musique du montage ; null : aucune ; undefined : pas encore choisi. */
  chosen: string | null | undefined
  disabled?: boolean
  onUse: (trackId: string | null) => void
}

/** Sans accents ni majuscules, pour chercher. */
const plain = (text: string) =>
  text
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase()

const length = (ms: number) => {
  const seconds = Math.round(ms / 1000)
  return `${String(Math.floor(seconds / 60))}:${String(seconds % 60).padStart(2, '0')}`
}

/** Musiques proposées : chercher, écouter seule ou avec la vidéo, choisir, importer. */
export function MusicLibrary({ video, chosen, disabled = false, onUse }: MusicLibraryProps) {
  const { data: tracks, isPending, isError, refetch } = useTracks()
  const alone = useTrackPlayer()
  const [withVideo, setWithVideo] = useState(true)
  const [search, setSearch] = useState('')
  const [mood, setMood] = useState<Mood | null>(null)
  const [importing, setImporting] = useState(false)
  const [removing, setRemoving] = useState<Track | null>(null)

  // Un seul son à la fois : lancer la vidéo coupe la musique écoutée seule.
  const { stop } = alone
  useEffect(() => {
    if (video.playing) stop()
  }, [video.playing, stop])

  const found = (tracks ?? []).filter(
    (track) => (!mood || track.mood === mood) && plain(track.title).includes(plain(search.trim())),
  )

  const statusOf = (track: Track): ListenStatus => {
    if (!withVideo) return alone.trackId === track.id ? alone.status : 'idle'
    if (video.trackId !== track.id) return 'idle'
    return video.failed ? 'error' : video.playing ? 'playing' : 'paused'
  }
  const listen = (track: Track) => {
    if (!withVideo) {
      video.pause()
      alone.toggle(track)
      return
    }
    const status = statusOf(track)
    if (status === 'playing') video.pause()
    else if (status === 'paused') video.resume()
    else video.start(track)
  }

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div className="relative">
        <Icon
          name="search"
          size={15}
          className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-t3"
        />
        <Input
          type="search"
          aria-label="Chercher une musique"
          placeholder="Chercher un titre"
          className="pl-9"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value)
          }}
        />
      </div>
      <div role="group" aria-label="Ambiance" className="flex flex-wrap gap-1.5">
        <Chip
          selected={mood === null}
          onClick={() => {
            setMood(null)
          }}
        >
          Toutes
        </Chip>
        {Object.entries(MOODS).map(([value, label]) => (
          <Chip
            key={value}
            selected={mood === value}
            onClick={() => {
              setMood(value as Mood)
            }}
          >
            {label}
          </Chip>
        ))}
      </div>
      <Toggle
        label="Écouter avec ma vidéo"
        checked={withVideo}
        onChange={(on) => {
          video.pause()
          stop()
          setWithVideo(on)
        }}
      />

      <ul
        aria-label="Musiques"
        className="flex flex-col divide-y divide-(--card-line) xl:max-h-[440px] xl:overflow-y-auto xl:pr-1 xl:[scrollbar-width:thin]"
      >
        <li className="flex items-center gap-3 py-2">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-panel-2 text-t3">
            <Icon name="x" size={15} />
          </span>
          <span className="min-w-0 flex-1 text-sm">Sans musique</span>
          <UseButton
            label="Continuer sans musique"
            used={chosen === null}
            disabled={disabled}
            onUse={() => {
              onUse(null)
            }}
          />
        </li>
        {isPending &&
          [1, 2, 3, 4].map((row) => (
            <li key={row} className="py-2">
              <Skeleton className="h-9 w-full rounded-control" />
            </li>
          ))}
        {found.map((track) => (
          <TrackRow
            key={track.id}
            track={track}
            status={statusOf(track)}
            progress={withVideo ? video.progress : alone.progress}
            used={chosen === track.id}
            disabled={disabled}
            onListen={() => {
              listen(track)
            }}
            onUse={() => {
              onUse(track.id)
            }}
            onRemove={() => {
              setRemoving(track)
            }}
          />
        ))}
      </ul>
      {isError ? (
        <p role="alert" className="flex flex-wrap items-center gap-2 text-sm text-t2">
          Les musiques n’ont pas pu être chargées.
          <Button variant="ghost" size="sm" onClick={() => void refetch()}>
            Réessayer
          </Button>
        </p>
      ) : (
        !isPending &&
        found.length === 0 && (
          <p className="text-sm text-t3">
            {tracks.length > 0
              ? 'Aucune musique ne correspond.'
              : 'La bibliothèque est encore vide : importez votre musique.'}
          </p>
        )
      )}

      <Button
        variant="ghost"
        icon="upload"
        disabled={disabled}
        onClick={() => {
          setImporting(true)
        }}
      >
        Importer ma musique
      </Button>

      {importing && (
        <ImportMusicModal
          onClose={() => {
            setImporting(false)
          }}
        />
      )}
      {removing && (
        <RemoveModal
          track={removing}
          onClose={() => {
            setRemoving(null)
          }}
        />
      )}
    </div>
  )
}

interface TrackRowProps {
  track: Track
  status: ListenStatus
  progress: number
  used: boolean
  disabled: boolean
  onListen: () => void
  onUse: () => void
  onRemove: () => void
}

function TrackRow({
  track,
  status,
  progress,
  used,
  disabled,
  onListen,
  onUse,
  onRemove,
}: TrackRowProps) {
  const playing = status === 'playing'
  return (
    <li className="flex items-center gap-3 py-2">
      <button
        type="button"
        aria-label={`${playing ? 'Mettre en pause' : 'Écouter'} ${track.title}`}
        aria-busy={status === 'loading'}
        onClick={onListen}
        className={`grid size-9 shrink-0 place-items-center rounded-full transition-colors ${playing ? 'bg-mark text-mark-ink' : 'bg-panel-2 text-t1 hover:bg-hover'}`}
      >
        <Icon name={playing ? 'pause' : 'play'} size={14} />
      </button>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm">{track.title}</p>
        <p className={`truncate text-xs ${status === 'error' ? 'text-err' : 'text-t3'}`}>
          {status === 'error'
            ? 'Lecture impossible'
            : `${track.mood ? MOODS[track.mood] : 'Importée'} · ${length(track.duration_ms)}`}
        </p>
        {(playing || status === 'paused') && (
          <span aria-hidden="true" className="mt-1 block h-0.5 rounded-full bg-s4">
            <span
              className="block h-full rounded-full bg-mark"
              style={{ width: `${String(Math.min(progress, 1) * 100)}%` }}
            />
          </span>
        )}
      </div>
      {track.is_imported && (
        <IconButton
          icon="trash"
          size="sm"
          tone="quiet"
          label={`Supprimer ${track.title}`}
          disabled={disabled}
          onClick={onRemove}
        />
      )}
      <UseButton label={`Utiliser ${track.title}`} used={used} disabled={disabled} onUse={onUse} />
    </li>
  )
}

function UseButton({
  label,
  used,
  disabled,
  onUse,
}: {
  label: string
  used: boolean
  disabled: boolean
  onUse: () => void
}) {
  return used ? (
    <span className="inline-flex h-[30px] items-center gap-1.5 px-2 text-[13px] text-ok">
      <Icon name="check" size={14} /> Choisie
    </span>
  ) : (
    <Button variant="ghost" size="sm" aria-label={label} disabled={disabled} onClick={onUse}>
      Utiliser
    </Button>
  )
}

function RemoveModal({ track, onClose }: { track: Track; onClose: () => void }) {
  const remove = useRemoveTrack()
  return (
    <Modal title={`Supprimer « ${track.title} » ?`} onClose={onClose}>
      <div className="flex flex-col gap-4 text-sm text-t2">
        <p>Elle quitte votre bibliothèque. Vos vidéos déjà exportées la gardent.</p>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() => {
              remove.mutate(track.id, {
                onSuccess: onClose,
                onError: (error) => {
                  toast(error.message, 'err')
                },
              })
            }}
          >
            Supprimer
          </Button>
        </div>
      </div>
    </Modal>
  )
}
