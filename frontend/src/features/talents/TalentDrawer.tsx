import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { Badge } from '@/components/ui/Badge'
import { Drawer } from '@/components/ui/Drawer'
import { Icon } from '@/components/ui/Icon'
import { Skeleton } from '@/components/ui/Skeleton'
import { CatalogImage } from '@/features/catalog/CatalogImage'

import { toast } from '@/components/ui/toastStore'

import {
  TAG_LABEL,
  useChooseVoice,
  useTalent,
  useVoiceOptions,
  useVoiceSample,
  type SheetImage,
  type Talent,
} from './api'

/** Fiche d'un talent : portrait, identité, voix (« Écouter »), fiche personnage. */
export function TalentDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { data: talent, isPending, isError } = useTalent(id)
  return (
    <Drawer title={talent?.name ?? 'Talent'} onClose={onClose}>
      {isPending ? (
        <div className="flex flex-col gap-3" aria-label="Chargement de la fiche">
          <Skeleton className="h-72 w-full rounded-card" />
          <Skeleton className="h-24 w-full rounded-card" />
        </div>
      ) : isError ? (
        <p className="text-sm text-t2">Ce talent est introuvable.</p>
      ) : (
        <TalentSheet talent={talent} />
      )}
    </Drawer>
  )
}

function TalentSheet({ talent }: { talent: Talent }) {
  return (
    <div className="flex flex-col gap-5">
      <div className="relative -mx-5 h-[340px] overflow-hidden max-[420px]:h-[300px]">
        <CatalogImage src={talent.portrait_url} className="size-full [&_img]:object-[50%_15%]" />
        <span
          aria-hidden="true"
          className="absolute inset-0 bg-[linear-gradient(0deg,var(--bg)_0%,transparent_55%)]"
        />
        <span className="absolute inset-x-5 bottom-3 flex flex-wrap gap-1.5">
          {talent.tags.map((tag) => (
            <Badge key={tag} variant="code">
              {TAG_LABEL[tag]}
            </Badge>
          ))}
        </span>
      </div>

      <div>
        <p className="eyebrow">
          {talent.role_label} · {talent.city}
        </p>
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
          <Fact label="Âge apparent" value={`${String(talent.age)} ans`} />
          <Fact label="Langues" value={talent.languages.join(' · ')} />
          <Fact label="Style" value={talent.style} />
          <Fact label="Personnalité" value={talent.personality} />
          <Fact
            label="Utilisations"
            value={
              talent.usage_count === 0
                ? 'Aucun projet pour l’instant'
                : `${String(talent.usage_count)} projet${talent.usage_count > 1 ? 's' : ''}`
            }
          />
          <Fact label="Origine" value={talent.is_public ? 'Talent NEEM' : 'Votre espace'} />
        </dl>
      </div>

      <section aria-label="Voix" className="flex flex-col gap-2">
        <h3 className="text-xs font-semibold tracking-wide text-t3 uppercase">Voix</h3>
        {talent.has_voice ? (
          <VoicePlayer key={talent.voice_label} talent={talent} />
        ) : (
          <p className="text-sm text-t3">Pas encore de voix pour ce talent.</p>
        )}
        {talent.can_edit && <VoiceChooser talent={talent} />}
      </section>

      {(talent.views.length > 0 || talent.expressions.length > 0) && (
        <section aria-label="Fiche personnage" className="flex flex-col gap-3">
          <h3 className="text-xs font-semibold tracking-wide text-t3 uppercase">
            Fiche personnage
          </h3>
          <Gallery images={talent.views} tall />
          {talent.expressions.length > 0 && (
            <>
              <h4 className="text-xs text-t3">Expressions</h4>
              <Gallery images={talent.expressions} />
            </>
          )}
        </section>
      )}

      <p className="flex items-start gap-2 rounded-tile bg-panel-2 px-3 py-2.5 text-xs text-t2">
        <Icon name="shield" size={14} className="mt-0.5 shrink-0 text-ok" />
        Talent synthétique : son visage et sa voix sont générés, ce n’est pas une personne réelle.
      </p>

      <Link
        to={`/studios?talent=${talent.id}`}
        className="inline-flex h-11 items-center justify-center gap-2 rounded-control bg-acc px-4 font-semibold text-acc-ink"
      >
        Utiliser dans un projet
        <Icon name="arrowR" size={15} />
      </Link>
    </div>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-t3">{label}</dt>
      <dd className="font-medium break-words">{value}</dd>
    </div>
  )
}

/** Talent de l'espace : choisir sa voix parmi les 3 proposées à sa création. */
function VoiceChooser({ talent }: { talent: Talent }) {
  const { data: options = [] } = useVoiceOptions(talent.id, true)
  const choose = useChooseVoice(talent.id)
  if (options.length < 2) return null
  return (
    <div role="group" aria-label="Voix proposées" className="flex flex-wrap gap-1.5">
      {options.map((voice) => (
        <button
          key={voice.id}
          type="button"
          aria-pressed={voice.is_current}
          disabled={choose.isPending}
          onClick={() => {
            if (voice.is_current) return
            choose.mutate(voice.id, {
              onSuccess: () => {
                toast(`Voix « ${voice.label} » choisie`, 'ok')
              },
              onError: (error) => {
                toast(error.message, 'err')
              },
            })
          }}
          className={`inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-xs ${
            voice.is_current
              ? 'border-acc bg-acc/10 font-semibold text-t1'
              : 'border-(--card-line) bg-panel text-t2 hover:text-t1'
          }`}
        >
          {voice.is_current && <Icon name="check" size={12} />}
          {voice.label}
        </button>
      ))}
    </div>
  )
}

export function Gallery({ images, tall = false }: { images: SheetImage[]; tall?: boolean }) {
  return (
    <ul className={`grid gap-2 ${tall ? 'grid-cols-4 max-[420px]:grid-cols-2' : 'grid-cols-3'}`}>
      {images.map((image) => (
        <li key={image.slot}>
          <figure className="flex flex-col gap-1">
            <CatalogImage
              src={image.url}
              className={`w-full rounded-tile ${tall ? 'aspect-[3/4]' : 'aspect-[6/5]'} [&_img]:object-[50%_20%]`}
            />
            <figcaption className="text-center text-xs text-t3">{image.label}</figcaption>
          </figure>
        </li>
      ))}
    </ul>
  )
}

const BARS = 48

/** Hauteurs (25 à 100 %) d'une forme d'onde décorative, toujours la même pour un identifiant. */
function waveform(id: string): number[] {
  let seed = 0
  for (let i = 0; i < id.length; i += 1) seed += id.charCodeAt(i)
  const heights: number[] = []
  for (let i = 0; i < BARS; i += 1) {
    seed = (seed * 9301 + 49297) % 233280
    heights.push(25 + (seed / 233280) * 75)
  }
  return heights
}

/** « Écouter » : demande l'extrait au 1er clic (généré une fois côté serveur), puis le joue ;
 * la forme d'onde avance pendant la lecture. */
export function VoicePlayer({ talent }: { talent: Pick<Talent, 'id' | 'voice_label'> }) {
  const [wanted, setWanted] = useState(false)
  const [playing, setPlaying] = useState(false)
  const [progress, setProgress] = useState(0)
  const audio = useRef<HTMLAudioElement | null>(null)
  const sample = useVoiceSample(talent.id, wanted)

  // Hauteurs des barres : stables pour un talent donné.
  const bars = useMemo(() => waveform(talent.id), [talent.id])

  useEffect(() => {
    if (!wanted || !sample.data || audio.current) return
    const player = new Audio(sample.data.url)
    audio.current = player
    player.addEventListener('timeupdate', () => {
      setProgress(player.duration ? player.currentTime / player.duration : 0)
    })
    player.addEventListener('ended', () => {
      setPlaying(false)
      setProgress(0)
    })
    void player.play().then(
      () => {
        setPlaying(true)
      },
      () => {
        setPlaying(false)
      },
    )
  }, [wanted, sample.data])

  useEffect(
    () => () => {
      audio.current?.pause()
    },
    [],
  )

  const toggle = () => {
    const player = audio.current
    if (!player) {
      setWanted(true)
      return
    }
    if (playing) {
      player.pause()
      setPlaying(false)
    } else {
      void player.play().then(() => {
        setPlaying(true)
      })
    }
  }

  const loading = wanted && sample.isFetching && !sample.data
  return (
    <div className="flex items-center gap-3 rounded-tile border border-(--card-line) bg-panel px-3 py-2.5">
      <button
        type="button"
        onClick={toggle}
        disabled={loading}
        aria-label={playing ? 'Pause' : 'Écouter'}
        className="grid size-9 shrink-0 place-items-center rounded-full bg-acc text-acc-ink disabled:opacity-60"
      >
        <Icon name={playing ? 'pause' : 'play'} size={14} />
      </button>
      <span aria-hidden="true" className="flex h-8 flex-1 items-center gap-[2px]">
        {bars.map((height, index) => (
          <i
            key={index}
            style={{ height: `${String(height)}%` }}
            className={`w-full rounded-full ${
              index / BARS < progress ? 'bg-acc' : 'bg-s4'
            } ${loading ? 'animate-pulse' : ''}`}
          />
        ))}
      </span>
      <span className="shrink-0 text-xs text-t3">
        {sample.isError ? (
          <span className="text-err">Voix indisponible</span>
        ) : loading ? (
          'Préparation…'
        ) : (
          talent.voice_label
        )}
      </span>
    </div>
  )
}
