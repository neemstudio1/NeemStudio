import { useCallback, useEffect, useRef, useState } from 'react'

import type { Track } from './api'

export type ListenStatus = 'idle' | 'loading' | 'playing' | 'paused' | 'error'

interface State {
  trackId: string | null
  status: ListenStatus
  /** Part déjà écoutée, de 0 à 1. */
  progress: number
}

const IDLE: State = { trackId: null, status: 'idle', progress: 0 }

/** Écoute d'une musique seule ; en lancer une arrête la précédente, quitter l'écran aussi. */
export function useTrackPlayer() {
  const audio = useRef<HTMLAudioElement | null>(null)
  const [state, setState] = useState(IDLE)

  const stop = useCallback(() => {
    audio.current?.pause()
    audio.current = null
    setState(IDLE)
  }, [])
  useEffect(
    () => () => {
      audio.current?.pause()
      audio.current = null
    },
    [],
  )

  const start = async (player: HTMLAudioElement) => {
    const show = (status: ListenStatus) => {
      // Remplacée ou illisible entre-temps : rien à changer.
      if (audio.current === player) setState((old) => ({ ...old, status }))
    }
    try {
      await player.play()
      show('playing')
    } catch {
      show('paused')
    }
  }

  const toggle = (track: Track) => {
    const player = audio.current
    if (player && state.trackId === track.id) {
      if (state.status === 'playing') {
        player.pause()
        setState((old) => ({ ...old, status: 'paused' }))
      } else void start(player)
      return
    }
    stop()
    if (!track.url) {
      setState({ trackId: track.id, status: 'error', progress: 0 })
      return
    }
    const next = new Audio(track.url)
    audio.current = next
    setState({ trackId: track.id, status: 'loading', progress: 0 })
    const listen = (event: string, change: () => void) => {
      next.addEventListener(event, () => {
        if (audio.current === next) change()
      })
    }
    listen('timeupdate', () => {
      const progress = next.duration ? next.currentTime / next.duration : 0
      setState((old) => ({ ...old, progress }))
    })
    listen('ended', stop)
    listen('error', () => {
      audio.current = null
      setState({ trackId: track.id, status: 'error', progress: 0 })
    })
    void start(next)
  }

  return { ...state, toggle, stop }
}
