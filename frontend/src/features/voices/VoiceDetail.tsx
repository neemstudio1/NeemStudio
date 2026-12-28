import { Badge } from '@/components/ui/Badge'

import type { Voice } from './api'
import { accentLabel, AGE_LABEL, GENDER_LABEL, languageLabel, splitName, USE_LABEL } from './labels'
import { PlayButton, Waveform } from './VoicePlayer'

/** Une voix en détail : écoute, étiquettes, description. */
export function VoiceDetail({ voice }: { voice: Voice }) {
  const { name, tone } = splitName(voice.name)
  const tags = [
    voice.gender && GENDER_LABEL[voice.gender],
    voice.age && AGE_LABEL[voice.age],
    ...voice.languages.slice(0, 4).map(languageLabel),
    voice.accent && `Accent ${accentLabel(voice.accent)}`,
    voice.use && USE_LABEL[voice.use],
  ].filter((tag): tag is string => Boolean(tag))
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-3">
        <PlayButton voice={voice} size="lg" />
        <div className="min-w-0">
          <b className="block truncate font-semibold">{name}</b>
          {tone && <span className="block text-sm text-t3">{tone}</span>}
        </div>
      </div>
      <Waveform voiceId={voice.id} />
      <div className="flex flex-wrap gap-1.5">
        {tags.map((tag) => (
          <Badge key={tag}>{tag}</Badge>
        ))}
      </div>
      {voice.description && (
        <p className="line-clamp-6 text-sm leading-relaxed text-t2">{voice.description}</p>
      )}
    </div>
  )
}
