import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import type { Clip } from './api'
import { setLevel, wakeSound } from './level'

/** Le bruit du lieu sous une voix off, et la musique sous la voix (comme dans le fichier). */
const UNDER_VOICE = 0.35
const FADE_MS = 1500
/** Sous-titres et curseur : vingt fois par seconde suffisent. */
const REFRESH_MS = 50

interface Music {
  url: string
  /** De 0 à 1. */
  volume: number
  /** Elle baisse quand le talent parle. */
  ducks: boolean
}

const lengthOf = (clips: readonly Clip[]) =>
  clips.reduce((sum, { duration_ms }) => sum + duration_ms, 0)

/** Rang du plan affiché à cet instant. */
const at = (starts: readonly number[], time: number) =>
  Math.max(starts.filter((start) => start <= time).length - 1, 0)

interface Voices {
  /** Volume de la voix de chaque plan, 1 : normal. */
  levels: readonly number[]
  /** Son des vidéos dont la voix est posée par-dessus. */
  place: number
}

/** Lecture des plans à la suite, comme une seule vidéo. Temps en millisecondes. */
export function usePlayback(clips: readonly Clip[], music: Music | null, sound: Voices) {
  const videos = useRef(new Map<string, HTMLVideoElement>())
  const voices = useRef(new Map<string, HTMLAudioElement>())
  const song = useRef<HTMLAudioElement | null>(null)
  const [moment, setMoment] = useState(0)
  const [playing, setPlaying] = useState(false)

  const starts = useMemo(
    () => clips.map((_, position) => lengthOf(clips.slice(0, position))),
    [clips],
  )
  const total = lengthOf(clips)
  const time = Math.min(moment, total)
  const index = at(starts, time)
  const clip = clips[index]
  const start = starts[index] ?? 0
  const inside = time - start
  // De la première à la dernière ligne : la musique ne remonte pas entre deux mots.
  const talking =
    !!clip?.text &&
    inside >= (clip.lines[0]?.start_ms ?? 0) &&
    inside < (clip.lines.at(-1)?.end_ms ?? clip.duration_ms)

  const seek = useCallback(
    (wanted: number) => {
      const to = Math.min(Math.max(wanted, 0), total)
      const position = at(starts, to)
      const id = clips[position]?.shot_id ?? ''
      const seconds = (to - (starts[position] ?? 0)) / 1000
      const video = videos.current.get(id)
      if (video) video.currentTime = seconds
      const voice = voices.current.get(id)
      if (voice) voice.currentTime = seconds
      if (song.current?.duration) song.current.currentTime = (to / 1000) % song.current.duration
      setMoment(to)
    },
    [clips, starts, total],
  )

  const toggle = () => {
    wakeSound()
    if (!playing && time >= total) seek(0)
    setPlaying(!playing)
  }

  const play = useCallback(() => {
    wakeSound()
    setPlaying(true)
  }, [])

  const pause = useCallback(() => {
    setPlaying(false)
  }, [])

  // Le plan affiché joue ; à sa fin, le suivant prend la suite.
  const shotId = clip?.shot_id
  const length = clip?.duration_ms ?? 0
  const nextId = clips[index + 1]?.shot_id
  useEffect(() => {
    const video = shotId ? videos.current.get(shotId) : undefined
    if (!playing || !shotId || !video) return
    const voice = voices.current.get(shotId)
    let live = true
    let frame = 0
    let shown = -Infinity
    const tick = () => {
      const now = video.currentTime * 1000
      if (video.ended || now >= length) {
        if (!nextId) setPlaying(false)
        else {
          const next = videos.current.get(nextId)
          if (next) next.currentTime = 0
          const nextVoice = voices.current.get(nextId)
          if (nextVoice) nextVoice.currentTime = 0
        }
        setMoment(start + length)
        return
      }
      // Vidéo ralentie par la connexion : la voix l'attend.
      if (voice && voice.currentTime > video.currentTime + 0.3)
        voice.currentTime = video.currentTime
      if (Math.abs(now - shown) >= REFRESH_MS) {
        shown = now
        setMoment(start + now)
      }
      frame = requestAnimationFrame(tick)
    }
    video
      .play()
      .then(() => {
        if (!live) return
        if (voice) void voice.play().catch(() => undefined)
        frame = requestAnimationFrame(tick)
      })
      .catch(() => {
        // Lecture refusée par le navigateur, ou fichier illisible.
        if (live) setPlaying(false)
      })
    return () => {
      live = false
      cancelAnimationFrame(frame)
      video.pause()
      voice?.pause()
    }
  }, [playing, shotId, nextId, start, length])

  const musicUrl = music?.url
  useEffect(() => {
    const audio = song.current
    if (!playing || !audio || !musicUrl) return
    void audio.play().catch(() => undefined)
    return () => {
      audio.pause()
    }
  }, [playing, musicUrl])

  const level =
    (music?.volume ?? 0) *
    (music?.ducks && talking && (sound.levels[index] ?? 0) > 0 ? UNDER_VOICE : 1) *
    Math.min(Math.max((total - time) / FADE_MS, 0), 1)
  useEffect(() => {
    if (song.current) song.current.volume = level
  }, [level])

  // Relu quand un plan change de fichier : sa balise vient d'apparaître.
  useEffect(() => {
    for (const [position, { shot_id, voice_media_id }] of clips.entries()) {
      const level = sound.levels[position] ?? 1
      const video = videos.current.get(shot_id)
      if (video) setLevel(video, voice_media_id ? sound.place * UNDER_VOICE : level)
      const voice = voices.current.get(shot_id)
      if (voice) setLevel(voice, level)
    }
  })

  const bindVideo = useCallback((id: string, element: HTMLVideoElement | null) => {
    if (!element) {
      videos.current.delete(id)
      return
    }
    videos.current.set(id, element)
  }, [])
  const bindVoice = useCallback((id: string, element: HTMLAudioElement | null) => {
    if (element) voices.current.set(id, element)
    else voices.current.delete(id)
  }, [])
  const bindMusic = useCallback((element: HTMLAudioElement | null) => {
    song.current = element
  }, [])

  return {
    time,
    total,
    index,
    inside,
    starts,
    playing,
    toggle,
    play,
    pause,
    seek,
    bindVideo,
    bindVoice,
    bindMusic,
  }
}

export type Playback = ReturnType<typeof usePlayback>
