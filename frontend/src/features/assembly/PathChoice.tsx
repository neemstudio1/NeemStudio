import { useState } from 'react'

import { Badge } from '@/components/ui/Badge'
import { Icon, type IconName } from '@/components/ui/Icon'

import type { Montage, MontageDraft } from './api'
import { Preview } from './Preview'
import { useSoundtrack } from './useSoundtrack'

/** Arrivée à l'étape : les vidéos à la suite, sans musique, et deux façons de finir. */
export function PathChoice({
  montage,
  draft,
  onChoose,
}: {
  montage: Montage
  draft: MontageDraft
  onChoose: (path: 'quick' | 'editor') => void
}) {
  const { settings } = montage
  const [safe, setSafe] = useState(false)
  const sound = useSoundtrack(montage, draft, null)
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
      <Preview
        clips={montage.clips}
        ratio={montage.ratio}
        layout={montage.layout}
        medias={sound.medias}
        music={null}
        onMusicError={sound.onMusicError}
        playback={sound.playback}
        subtitles={settings.subtitles ? settings.subtitle_style : null}
        cta={settings.cta ? settings.cta_text : null}
        safe={safe}
        onSafe={setSafe}
      />
      <section aria-label="Comment finir la vidéo" className="flex flex-col gap-3">
        <h2 className="font-semibold">Comment voulez-vous finir ?</h2>
        <PathCard
          icon="bolt"
          title="Rapide"
          advised
          text="Choisissez une musique : votre vidéo se prépare toute seule."
          onClick={() => {
            onChoose('quick')
          }}
        />
        <PathCard
          icon="sliders"
          title="Monter ma vidéo"
          text="Réglez les sous-titres, le bandeau final, les volumes et la musique."
          onClick={() => {
            onChoose('editor')
          }}
        />
      </section>
    </div>
  )
}

function PathCard({
  icon,
  title,
  text,
  advised = false,
  onClick,
}: {
  icon: IconName
  title: string
  text: string
  advised?: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex items-start gap-3.5 rounded-card border bg-panel p-4 text-left transition-colors hover:border-mark ${advised ? 'border-mark' : 'border-(--card-line)'}`}
    >
      <span className="grid size-10 shrink-0 place-items-center rounded-control bg-panel-2 text-t1">
        <Icon name={icon} size={18} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2 font-semibold">
          {title} {advised && <Badge variant="new">Conseillé</Badge>}
        </span>
        <span className="mt-0.5 block text-sm text-t2">{text}</span>
      </span>
      <Icon name="right" size={16} className="mt-3 shrink-0 text-t3" />
    </button>
  )
}
