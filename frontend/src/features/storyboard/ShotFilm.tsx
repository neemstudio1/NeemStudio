import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type Announcements,
  type DragEndEvent,
} from '@dnd-kit/core'
import {
  SortableContext,
  arrayMove,
  horizontalListSortingStrategy,
  sortableKeyboardCoordinates,
  useSortable,
} from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'

import { Icon } from '@/components/ui/Icon'

import type { Sheet, Shot } from './api'
import { pictureOf, shotName, startOf } from './picture'

interface ShotFilmProps {
  shots: Shot[]
  sheets: Sheet[]
  duration: number
  /** Durée visée, choisie au départ du projet. */
  target: number | null
  selected: string
  readOnly: boolean
  onSelect: (id: string) => void
  onReorder: (ids: string[]) => void
  onInsert: (afterPosition: number) => void
}

const HELP =
  'Pour déplacer un plan au clavier : Espace pour le prendre, flèches pour le déplacer, Espace pour le poser, Échap pour annuler.'

/** « Tous les plans » : la pellicule, chaque vignette aussi large que sa durée. */
export function ShotFilm({
  shots,
  sheets,
  duration,
  target,
  selected,
  readOnly,
  onSelect,
  onReorder,
  onInsert,
}: ShotFilmProps) {
  const sensors = useSensors(
    // Quelques pixels avant de déplacer : un clic simple choisit le plan.
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
      keyboardCodes: { start: ['Space'], cancel: ['Escape'], end: ['Space', 'Enter'] },
    }),
  )
  const ids = shots.map(({ id }) => id)
  const nameOf = (id: string | number | undefined) => shotName(ids.indexOf(String(id)))
  const announcements: Announcements = {
    onDragStart: ({ active }) => `${nameOf(active.id)} pris.`,
    onDragOver: ({ active, over }) =>
      over ? `${nameOf(active.id)} à la place de ${nameOf(over.id)}.` : undefined,
    onDragEnd: ({ active, over }) =>
      over ? `${nameOf(active.id)} posé à la place de ${nameOf(over.id)}.` : 'Plan reposé.',
    onDragCancel: () => 'Déplacement annulé.',
  }
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return
    onReorder(arrayMove(ids, ids.indexOf(String(active.id)), ids.indexOf(String(over.id))))
  }

  return (
    <section
      aria-label="Tous les plans"
      className="flex min-w-0 flex-col gap-2 rounded-card border border-(--card-line) bg-panel p-3"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h2 className="text-sm font-semibold">Tous les plans</h2>
        <span className="text-xs text-t3">
          <b className="font-medium text-t2">{duration} s au total</b>
          {target !== null && ` pour ${String(target)} s visées`}
          {!readOnly && ' · cliquez pour modifier, glissez pour changer l’ordre'}
        </span>
      </div>
      <DndContext
        sensors={sensors}
        collisionDetection={closestCenter}
        accessibility={{
          announcements,
          screenReaderInstructions: { draggable: HELP },
        }}
        onDragEnd={onDragEnd}
      >
        <SortableContext items={ids} strategy={horizontalListSortingStrategy} disabled={readOnly}>
          <ol className="flex overflow-x-auto pb-1 [scrollbar-width:thin]">
            {shots.map((shot, index) => (
              <FilmCard
                key={shot.id}
                shot={shot}
                index={index}
                start={startOf(shots, index)}
                image={pictureOf(shot, sheets)}
                active={shot.id === selected}
                readOnly={readOnly}
                onSelect={onSelect}
                onInsert={onInsert}
              />
            ))}
          </ol>
        </SortableContext>
      </DndContext>
    </section>
  )
}

interface FilmCardProps {
  shot: Shot
  index: number
  /** Début du plan dans la vidéo, en secondes. */
  start: number
  image: Sheet | undefined
  active: boolean
  readOnly: boolean
  onSelect: (id: string) => void
  onInsert: (afterPosition: number) => void
}

function FilmCard({
  shot,
  index,
  start,
  image,
  active,
  readOnly,
  onSelect,
  onInsert,
}: FilmCardProps) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: shot.id,
  })
  const src = image?.thumbnail_url ?? image?.url
  return (
    <li
      ref={setNodeRef}
      style={{
        flex: `${String(shot.duration_s)} 0 ${String(Math.max(112, shot.duration_s * 22))}px`,
        transform: CSS.Translate.toString(transform),
        transition,
      }}
      className={`group/film flex min-w-0 flex-col gap-1 ${isDragging ? 'relative z-10 opacity-80' : ''}`}
    >
      <span aria-hidden="true" className="font-mono text-[10px] text-t3">
        {start} s
      </span>
      <div className="flex items-center">
        <button
          type="button"
          {...attributes}
          {...listeners}
          aria-roledescription={readOnly ? undefined : 'plan déplaçable'}
          aria-current={active}
          aria-label={`${shotName(index)}, ${shot.title}, ${String(shot.duration_s)} s${shot.approved ? ', approuvé' : ''}`}
          onClick={() => {
            onSelect(shot.id)
          }}
          className={`relative h-[74px] min-w-0 flex-1 overflow-hidden rounded-tile border bg-panel-2 text-left transition-colors ${
            active ? 'border-mark' : 'border-(--card-line) hover:border-line-2'
          } ${readOnly ? '' : 'cursor-grab active:cursor-grabbing'}`}
        >
          {src && (
            <img
              src={src}
              alt=""
              draggable={false}
              className="absolute inset-0 size-full object-cover"
            />
          )}
          <span className="absolute inset-0 flex flex-col justify-end gap-0.5 bg-linear-to-t from-black/85 via-black/45 to-black/10 p-2 text-white">
            <b className="truncate text-xs font-semibold">
              {shot.part} · {shot.title}
            </b>
            <span className="truncate text-[11px] opacity-80">{shot.text || 'Sans parole'}</span>
          </span>
          {shot.approved && (
            <span className="absolute top-1.5 right-1.5 grid size-5 place-items-center rounded-full bg-ok text-black">
              <Icon name="check" size={12} />
            </span>
          )}
        </button>
        {readOnly ? (
          <span className="w-1.5 shrink-0" />
        ) : (
          <button
            type="button"
            aria-label={`Insérer un plan après ${shotName(index)}`}
            onClick={() => {
              onInsert(shot.position)
            }}
            className="mx-0.5 grid size-6 shrink-0 place-items-center rounded-full text-t3 transition-colors hover:bg-hover hover:text-t1"
          >
            <Icon name="plus" size={13} />
          </button>
        )}
      </div>
    </li>
  )
}
