import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { create } from 'zustand'

import { toast } from '@/components/ui/toastStore'

import { sampleQuery } from './api'

export type PlayerStatus = 'idle' | 'loading' | 'playing' | 'paused' | 'error'

interface PlayerState {
  voiceId: string | null
  status: PlayerStatus
  /** Part déjà écoutée, de 0 à 1. */
  progress: number
}

const IDLE: PlayerState = { voiceId: null, status: 'idle', progress: 0 }
const usePlayerStore = create<PlayerState>(() => IDLE)

/** Un seul lecteur pour toute l'application : écouter une voix arrête la précédente. */
let audio: HTMLAudioElement | null = null

function stop() {
  audio?.pause()
  audio = null
  usePlayerStore.setState(IDLE)
}

async function start(player: HTMLAudioElement) {
  try {
    await player.play()
    if (audio === player) usePlayerStore.setState({ status: 'playing' })
  } catch {
    // Mis en pause ou remplacé avant d'avoir commencé : rien à signaler.
    if (audio === player) usePlayerStore.setState({ status: 'paused' })
  }
}

async function open(voiceId: string, load: () => Promise<{ url: string }>) {
  stop()
  usePlayerStore.setState({ voiceId, status: 'loading' })
  // Une autre voix a pu être demandée pendant le chargement.
  const current = () => usePlayerStore.getState().voiceId === voiceId && audio === null
  let url: string
  try {
    url = (await load()).url
  } catch {
    if (current()) {
      usePlayerStore.setState({ status: 'error' })
      toast('Cet extrait n’a pas pu être chargé. Réessayez.', 'err')
    }
    return
  }
  if (!current()) return
  const player = new Audio(url)
  audio = player
  player.addEventListener('timeupdate', () => {
    if (audio !== player) return
    usePlayerStore.setState({
      progress: player.duration ? player.currentTime / player.duration : 0,
    })
  })
  player.addEventListener('ended', () => {
    if (audio === player) stop()
  })
  player.addEventListener('error', () => {
    if (audio !== player) return
    audio = null
    usePlayerStore.setState({ status: 'error', progress: 0 })
  })
  await start(player)
}

/** Lecture d'une voix : son état, et le bouton « Écouter / Pause ». */
export function useVoicePlayer(voiceId: string) {
  const queryClient = useQueryClient()
  const status = usePlayerStore((state) => (state.voiceId === voiceId ? state.status : 'idle'))
  const toggle = () => {
    if (audio && status === 'playing') {
      audio.pause()
      usePlayerStore.setState({ status: 'paused' })
    } else if (audio && status === 'paused') {
      void start(audio)
    } else if (status !== 'loading') {
      void open(voiceId, () => queryClient.query(sampleQuery(voiceId)))
    }
  }
  return { status, toggle }
}

export function useVoiceProgress(voiceId: string): number {
  return usePlayerStore((state) => (state.voiceId === voiceId ? state.progress : 0))
}

/** À poser sur un écran qui fait écouter des voix : le quitter coupe le son. */
export function useStopVoiceOnLeave() {
  useEffect(() => stop, [])
}
