import { useEffect, useState, type ReactNode } from 'react'

import { Button } from '@/components/ui/Button'
import { Chip } from '@/components/ui/Chip'
import { Input } from '@/components/ui/Input'
import { Select } from '@/components/ui/Select'
import { Skeleton } from '@/components/ui/Skeleton'
import type { Gender } from '@/features/talents/api'

import {
  NO_FILTER,
  useVoiceFilters,
  useVoices,
  type Voice,
  type VoiceAge,
  type VoiceSearch,
  type VoiceUse,
} from './api'
import {
  accentLabel,
  AGE_LABEL,
  capitalize,
  GENDER_LABEL,
  languageLabel,
  originLabel,
  profileLabel,
  splitName,
  USE_LABEL,
} from './labels'
import { useStopVoiceOnLeave } from './player'
import { PlayButton } from './VoicePlayer'

const SEARCH_MS = 300
const USES: readonly VoiceUse[] = [
  'advertisement',
  'conversational',
  'narrative_story',
  'social_media',
  'informative_educational',
  'characters_animation',
]

const choices = (all: string, labels: Record<string, string>) => [
  { value: '', label: all },
  ...Object.entries(labels).map(([value, label]) => ({ value, label })),
]

interface VoiceBrowserProps {
  /** Filtres de départ ; l'utilisateur peut les enlever. */
  initial?: Partial<VoiceSearch>
  /** Voix mise en avant dans la liste. */
  activeId?: string | null | undefined
  onSelect?: (voice: Voice) => void
  /** Bouton à droite de chaque ligne (« Utiliser », « Choisir »). */
  action: (voice: Voice) => ReactNode
  /** À côté de la liste : reçoit les voix affichées. */
  aside?: (voices: Voice[]) => ReactNode
}

/** Recherche, filtres et liste de voix à écouter : onglet Audio et étape Casting. */
export function VoiceBrowser({ initial, activeId, onSelect, action, aside }: VoiceBrowserProps) {
  const [search, setSearch] = useState<VoiceSearch>({ ...NO_FILTER, ...initial })
  const [text, setText] = useState('')
  const voices = useVoices(search)
  const { data: filters } = useVoiceFilters(search.language)
  useStopVoiceOnLeave()

  useEffect(() => {
    const timer = setTimeout(() => {
      setSearch((old) => (old.q === text.trim() ? old : { ...old, q: text.trim() }))
    }, SEARCH_MS)
    return () => {
      clearTimeout(timer)
    }
  }, [text])

  const change = (changes: Partial<VoiceSearch>) => {
    setSearch((old) => ({ ...old, ...changes }))
  }
  const items = voices.data?.pages.flatMap((page) => page.items) ?? []
  const total = voices.data?.pages[0]?.total ?? 0
  const filtered = Object.values(search).some(Boolean)

  // La valeur choisie reste proposée, même si la liste reçue ne la contient pas (encore).
  const listed = (values: { value: string }[] | undefined, chosen: string) => {
    const codes = (values ?? []).map(({ value }) => value)
    return chosen && !codes.includes(chosen) ? [chosen, ...codes] : codes
  }
  const byLabel = (a: { label: string }, b: { label: string }) =>
    a.label.localeCompare(b.label, 'fr')
  const languages = listed(filters?.languages, search.language).map((value) => ({
    value,
    label: languageLabel(value),
  }))
  const accents = listed(filters?.accents, search.accent).map((value) => ({
    value,
    label: capitalize(accentLabel(value)),
  }))

  return (
    <div className="@container flex min-w-0 flex-col gap-4">
      <div className="grid grid-cols-2 gap-2 @2xl:grid-cols-4 @5xl:grid-cols-[minmax(0,1fr)_repeat(4,auto)]">
        <Input
          type="search"
          aria-label="Rechercher une voix"
          placeholder="Un prénom, un mot en anglais (warm, deep…)"
          maxLength={80}
          className="col-span-full @5xl:col-span-1"
          value={text}
          onChange={(event) => {
            setText(event.target.value)
          }}
        />
        <Select
          aria-label="Langue"
          options={[{ value: '', label: 'Toutes les langues' }, ...languages.sort(byLabel)]}
          value={search.language}
          onChange={(event) => {
            // Les accents dépendent de la langue.
            change({ language: event.target.value, accent: '' })
          }}
        />
        <Select
          aria-label="Accent"
          options={[{ value: '', label: 'Tous les accents' }, ...accents.sort(byLabel)]}
          value={search.accent}
          onChange={(event) => {
            change({ accent: event.target.value, african: false })
          }}
        />
        <Select
          aria-label="Genre"
          options={choices('Tous les genres', GENDER_LABEL)}
          value={search.gender}
          onChange={(event) => {
            change({ gender: event.target.value as Gender | '' })
          }}
        />
        <Select
          aria-label="Âge"
          options={choices('Tous les âges', AGE_LABEL)}
          value={search.age}
          onChange={(event) => {
            change({ age: event.target.value as VoiceAge | '' })
          }}
        />
      </div>

      <div role="group" aria-label="Filtrer les voix" className="flex flex-wrap gap-1.5">
        <Chip
          selected={search.african}
          onClick={() => {
            change({ african: !search.african, accent: '' })
          }}
        >
          Accents d’Afrique
        </Chip>
        {USES.map((use) => (
          <Chip
            key={use}
            selected={search.use === use}
            onClick={() => {
              change({ use: search.use === use ? '' : use })
            }}
          >
            {USE_LABEL[use]}
          </Chip>
        ))}
      </div>

      <div className={aside ? 'grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_340px]' : ''}>
        <div className="flex min-w-0 flex-col gap-3">
          {voices.isPending ? (
            <div className="flex flex-col gap-2" aria-label="Chargement des voix">
              {Array.from({ length: 6 }, (_, index) => (
                <Skeleton key={index} className="h-16 w-full rounded-tile" />
              ))}
            </div>
          ) : voices.isError ? (
            <p className="text-sm text-t2">
              Les voix n’ont pas pu être chargées.{' '}
              <button
                type="button"
                className="font-semibold text-t1 underline"
                onClick={() => void voices.refetch()}
              >
                Réessayer
              </button>
            </p>
          ) : items.length === 0 ? (
            <div className="flex flex-wrap items-center gap-3 text-sm text-t2">
              Aucune voix ne correspond.
              {filtered && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setText('')
                    setSearch(NO_FILTER)
                  }}
                >
                  Enlever les filtres
                </Button>
              )}
            </div>
          ) : (
            <>
              <p className="text-xs text-t3" role="status">
                {total.toLocaleString('fr-FR')} voix · accents d’Afrique d’abord, puis les plus
                populaires
              </p>
              <ul aria-label="Voix" className="@container flex flex-col gap-1">
                {items.map((voice) => (
                  <VoiceRow
                    key={voice.id}
                    voice={voice}
                    active={voice.id === activeId}
                    onSelect={onSelect}
                    action={action(voice)}
                  />
                ))}
              </ul>
              {voices.hasNextPage && (
                <Button
                  variant="ghost"
                  className="self-center"
                  disabled={voices.isFetchingNextPage}
                  onClick={() => void voices.fetchNextPage()}
                >
                  {voices.isFetchingNextPage ? 'Chargement…' : 'Afficher plus de voix'}
                </Button>
              )}
            </>
          )}
        </div>
        {aside?.(items)}
      </div>
    </div>
  )
}

function VoiceRow({
  voice,
  active,
  onSelect,
  action,
}: {
  voice: Voice
  active: boolean
  onSelect: ((voice: Voice) => void) | undefined
  action: ReactNode
}) {
  const { name, tone } = splitName(voice.name)
  const title = (
    <>
      <b className="block truncate text-sm font-semibold">{name}</b>
      <span className="block truncate text-xs text-t3">{tone || originLabel(voice)}</span>
    </>
  )
  return (
    <li
      className={`flex items-center gap-3 rounded-tile border px-3 py-2.5 ${
        active ? 'border-mark bg-(--chip-on)' : 'border-transparent hover:bg-hover'
      }`}
    >
      <PlayButton voice={voice} />
      {onSelect ? (
        <button
          type="button"
          aria-pressed={active}
          onClick={() => {
            onSelect(voice)
          }}
          className="min-w-0 flex-1 text-left"
        >
          {title}
        </button>
      ) : (
        <span className="min-w-0 flex-1">{title}</span>
      )}
      <span className="hidden w-44 shrink-0 text-xs text-t2 @md:block">
        <span className="block truncate">{profileLabel(voice)}</span>
        <span className="block truncate text-t3">{originLabel(voice)}</span>
      </span>
      <span className="hidden w-28 shrink-0 truncate text-xs text-t2 @2xl:block">
        {voice.use && USE_LABEL[voice.use]}
      </span>
      {action}
    </li>
  )
}
