import { useMemo } from 'react'

import { Icon } from '@/components/ui/Icon'

import type { Voice } from './api'
import { splitName } from './labels'
import { useVoicePlayer, useVoiceProgress } from './player'

// Une erreur montre « réessayer », pas un avertissement : un nouveau clic suffit souvent.
const ICON = {
  idle: 'play',
  paused: 'play',
  playing: 'pause',
  loading: 'refresh',
  error: 'refresh',
} as const

/** Bouton rond « Écouter / Pause » d'une voix. */
export function PlayButton({ voice, size = 'md' }: { voice: Voice; size?: 'md' | 'lg' }) {
  const { status, toggle } = useVoicePlayer(voice.id)
  const playing = status === 'playing'
  const { name } = splitName(voice.name)
  return (
    <button
      type="button"
      onClick={toggle}
      disabled={status === 'loading'}
      aria-label={playing ? `Mettre ${name} en pause` : `Écouter ${name}`}
      title={status === 'error' ? 'Extrait indisponible, réessayez' : undefined}
      className={`grid shrink-0 place-items-center rounded-full transition-[filter] hover:brightness-110 ${
        size === 'lg' ? 'size-14' : 'size-10'
      } ${status === 'error' ? 'bg-err/15 text-err' : 'bg-acc text-acc-ink'}`}
    >
      <Icon
        name={ICON[status]}
        size={size === 'lg' ? 18 : 14}
        className={status === 'loading' ? 'animate-spin' : ''}
      />
    </button>
  )
}

const BARS = 44

/** Hauteurs (25 à 100 %) d'une forme d'onde décorative, toujours la même pour une voix. */
function waveform(id: string): number[] {
  let seed = 0
  for (let i = 0; i < id.length; i += 1) seed += id.charCodeAt(i) * (i + 1)
  const heights: number[] = []
  for (let i = 0; i < BARS; i += 1) {
    seed = (seed * 9301 + 49297) % 233280
    heights.push(25 + (seed / 233280) * 75)
  }
  return heights
}

/** Forme d'onde qui se remplit pendant l'écoute. */
export function Waveform({ voiceId, className = 'h-10' }: { voiceId: string; className?: string }) {
  const progress = useVoiceProgress(voiceId)
  const bars = useMemo(() => waveform(voiceId), [voiceId])
  return (
    <span aria-hidden="true" className={`flex items-center gap-[2px] ${className}`}>
      {bars.map((height, index) => (
        <i
          key={index}
          style={{ height: `${String(height)}%` }}
          className={`w-full rounded-full ${index / BARS < progress ? 'bg-acc' : 'bg-s4'}`}
        />
      ))}
    </span>
  )
}
