import { useState } from 'react'

import { useMedia, type Media } from '@/features/media/api'
import { useTracks } from '@/features/music/api'
import type { VideoListening } from '@/features/music/MusicLibrary'

import { volumeOf, type Montage, type MontageDraft } from './api'
import { usePlayback } from './usePlayback'

/** La lecture du montage avec sa musique, ou celle qu'on écoute avant de choisir. `musicId` :
 *  musique du montage. */
export function useSoundtrack(montage: Montage, draft: MontageDraft, musicId: string | null) {
  const { clips, settings } = montage
  const { data: files = [] } = useMedia(
    clips.flatMap(({ media_id, voice_media_id }) =>
      voice_media_id ? [media_id, voice_media_id] : [media_id],
    ),
  )
  const medias = new Map<string, Media>(files.map((media) => [media.id, media]))

  const { data: tracks = [] } = useTracks()
  const [heard, setHeard] = useState<string | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const track = tracks.find(({ id }) => id === (heard ?? musicId))
  const url = track?.url ?? null

  const playback = usePlayback(
    clips,
    url
      ? {
          url,
          volume: (draft.music_volume ?? settings.default_music_volume) / 100,
          ducks: draft.music_ducking ?? settings.music_ducking,
        }
      : null,
    {
      levels: clips.map((clip) => volumeOf(montage, draft, clip) / 100),
      place: (draft.video_volume ?? settings.video_volume) / 100,
    },
  )

  const listening: VideoListening = {
    playing: playback.playing,
    progress: playback.total ? playback.time / playback.total : 0,
    trackId: heard,
    failed: heard !== null && failed === heard,
    start: ({ id }) => {
      setFailed(null)
      setHeard(id)
      playback.seek(0)
      playback.play()
    },
    resume: playback.play,
    pause: playback.pause,
  }
  return {
    medias,
    /** Musique du montage, si elle est encore dans la bibliothèque. */
    chosen: tracks.find(({ id }) => id === musicId),
    music: url,
    playback,
    listening,
    onMusicError: () => {
      setFailed(heard)
    },
    /** Revient à la musique du montage. */
    forget: () => {
      setHeard(null)
    },
  }
}
