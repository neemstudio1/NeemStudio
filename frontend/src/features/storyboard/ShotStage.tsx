import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Field, TextareaField } from '@/components/ui/Field'
import { Icon } from '@/components/ui/Icon'
import { IconButton } from '@/components/ui/IconButton'
import { Modal } from '@/components/ui/Modal'
import { Toggle } from '@/components/ui/Toggle'
import { ModelPicker } from '@/features/catalog/ModelPicker'
import type { ProjectRatio } from '@/features/projects/api'

import type { Shot, ShotChanges, Storyboard } from './api'
import { pictureOf, shotName, startOf } from './picture'
import { useVideoModels } from './useVideoModels'

interface ShotStageProps {
  board: Storyboard
  shot: Shot
  ratio: ProjectRatio
  readOnly: boolean
  update: (changes: ShotChanges) => void
  onMove: (step: -1 | 1) => void
  onApprove: () => void
  onDelete: () => void
}

/** Zone centrale : le plan en grand, et sa carte d'édition. Monter ce composant avec
 *  key={shot.id} : les champs repartent du plan affiché. */
export function ShotStage(props: ShotStageProps) {
  const { board, shot, ratio } = props
  const image = pictureOf(shot, board.sheets)
  const index = board.shots.indexOf(shot)
  const wide = ratio === '16:9'
  return (
    <div className="relative isolate grid min-w-0 items-center gap-4 overflow-hidden rounded-card border border-(--card-line) bg-panel-2 p-4 md:grid-cols-[auto_minmax(0,1fr)]">
      {image?.url && (
        <img
          src={image.thumbnail_url ?? image.url}
          alt=""
          className="absolute -inset-10 -z-10 size-[calc(100%+5rem)] max-w-none object-cover opacity-25 blur-3xl"
        />
      )}
      <figure
        style={{ aspectRatio: ratio.replace(':', ' / ') }}
        className={`relative mx-auto overflow-hidden rounded-card border border-line-2 bg-black ${wide ? 'w-full md:w-[360px]' : 'h-[420px] max-w-full'}`}
      >
        {image?.url ? (
          <img
            src={image.url}
            alt={`Fiche de référence : ${image.label}`}
            className="size-full object-contain"
          />
        ) : (
          <span className="grid size-full place-items-center p-6 text-center text-sm text-white/60">
            L’image du plan sera créée à l’étape Génération.
          </span>
        )}
        <span className="absolute top-3 left-3 inline-flex items-center gap-1.5 rounded-full bg-black/60 px-2.5 py-1 text-xs font-medium text-white backdrop-blur">
          <Icon name="image" size={12} />
          {shotName(index)} · {shot.part}
        </span>
        <span className="absolute top-3 right-3 rounded-full bg-black/60 px-2.5 py-1 font-mono text-xs text-white backdrop-blur">
          {shot.duration_s} s
        </span>
        <figcaption className="absolute inset-x-3 bottom-3 rounded-tile bg-black/60 px-3 py-2 text-center text-[13px] leading-snug text-white backdrop-blur empty:hidden">
          {shot.text}
        </figcaption>
      </figure>
      <ShotCard {...props} index={index} />
    </div>
  )
}

function ShotCard({
  board,
  shot,
  index,
  readOnly,
  update,
  onMove,
  onApprove,
  onDelete,
}: ShotStageProps & { index: number }) {
  const [title, setTitle] = useState(shot.title)
  const [text, setText] = useState(shot.text)
  const [camera, setCamera] = useState(shot.camera)
  const [deleting, setDeleting] = useState(false)
  const models = useVideoModels(board.quality, [shot.duration_s], shot.model.id, (model_id) => {
    update({ model_id })
  })
  const count = board.shots.length
  const tooLong = shot.needed_s > shot.duration_s
  const start = startOf(board.shots, index)

  /** Enregistre un texte court quand on quitte son champ ; vide, il revient à sa valeur. */
  const saveShort = (field: 'title' | 'camera', value: string, reset: (value: string) => void) => {
    const next = value.trim()
    if (next === '') reset(shot[field])
    else if (next !== shot[field]) update({ [field]: next })
  }

  return (
    <div className="glass flex min-w-0 flex-col gap-3.5 self-stretch rounded-card p-4">
      <div className="flex items-center gap-2">
        <h2 className="min-w-0 flex-1 truncate font-semibold">{shot.title}</h2>
        <IconButton
          icon="left"
          label="Plan précédent"
          disabled={index === 0}
          onClick={() => {
            onMove(-1)
          }}
        />
        <span className="font-mono text-xs whitespace-nowrap text-t2">
          {index + 1}/{count}
        </span>
        <IconButton
          icon="right"
          label="Plan suivant"
          disabled={index === count - 1}
          onClick={() => {
            onMove(1)
          }}
        />
      </div>
      <p className="-mt-2 text-xs text-t3">
        Dans la publicité : de {start} à {start + shot.duration_s} s, sur {board.duration_s} s
      </p>

      <TextareaField
        label={shot.speaker ? `Réplique de ${shot.speaker}` : 'Texte / voix off'}
        rows={3}
        maxLength={4000}
        readOnly={readOnly}
        value={text}
        {...(tooLong
          ? {
              error: `Il faut environ ${String(shot.needed_s)} s pour le dire : allongez le plan ou raccourcissez le texte.`,
            }
          : { hint: `Partie ${shot.part} du script : le texte y change aussi.` })}
        onChange={(event) => {
          setText(event.target.value)
        }}
        onBlur={() => {
          if (text.trim() !== shot.text) update({ text: text.trim() })
        }}
      />

      {shot.voice && (
        <p className="flex items-center gap-1.5 text-[13px] text-t2">
          <Icon name="mic" size={13} className="shrink-0 text-t3" />
          <span>
            <span className="text-t3">Voix :</span> {shot.voice}{' '}
            <span className="text-t3">(choisie au Casting)</span>
          </span>
        </p>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <Field
          label="Titre du plan"
          maxLength={80}
          readOnly={readOnly}
          value={title}
          onChange={(event) => {
            setTitle(event.target.value)
          }}
          onBlur={() => {
            saveShort('title', title, setTitle)
          }}
        />
        <Field
          label="Caméra"
          maxLength={120}
          readOnly={readOnly}
          value={camera}
          onChange={(event) => {
            setCamera(event.target.value)
          }}
          onBlur={() => {
            saveShort('camera', camera, setCamera)
          }}
        />
      </div>

      {board.roles.length > 0 && (
        <fieldset disabled={readOnly} className="flex flex-col gap-1.5">
          <legend className="mb-1.5 text-[13px] font-medium text-t2">
            {board.roles.length > 1 ? 'Personnages à l’image' : 'Personnage à l’image'}
          </legend>
          <div className="flex flex-wrap gap-1.5">
            {board.roles.map(({ key, label }) => {
              const shown = shot.characters.includes(key)
              return (
                <label
                  key={key}
                  className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-full border border-(--card-line) px-3 text-[13px] text-t2 has-checked:border-mark has-checked:text-t1 has-disabled:cursor-default has-focus-visible:outline-2 has-focus-visible:outline-mark"
                >
                  <input
                    type="checkbox"
                    className="sr-only"
                    checked={shown}
                    onChange={() => {
                      update({
                        characters: shown
                          ? shot.characters.filter((item) => item !== key)
                          : [...shot.characters, key],
                      })
                    }}
                  />
                  {shown && <Icon name="check" size={13} />}
                  {label}
                </label>
              )
            })}
          </div>
        </fieldset>
      )}

      {board.setting && (
        <p className="text-[13px] text-t2">
          <span className="text-t3">Décor :</span> {board.setting}{' '}
          <span className="text-t3">(le même dans toute la vidéo)</span>
        </p>
      )}

      {board.has_product && (
        <Toggle
          label="Produit dans le plan"
          checked={shot.shows_product}
          disabled={readOnly}
          onChange={(shows_product) => {
            update({ shows_product })
          }}
        />
      )}

      <div className="flex flex-col gap-1.5">
        <span aria-hidden="true" className="text-[13px] font-medium text-t2">
          Modèle vidéo du plan
        </span>
        <ModelPicker
          choice={models}
          label="Modèle vidéo du plan"
          disabled={readOnly}
          placeholder={
            shot.model.is_available
              ? 'Chargement…'
              : `${shot.model.name} n’est plus proposé : choisissez-en un autre`
          }
          className="w-full"
        />
      </div>

      {!readOnly && (
        <div className="mt-auto flex flex-wrap items-center justify-end gap-2 pt-1">
          <Button
            variant="quiet"
            size="sm"
            icon="trash"
            className="mr-auto"
            disabled={count === 1}
            onClick={() => {
              setDeleting(true)
            }}
          >
            Supprimer
          </Button>
          {shot.approved ? (
            <span className="inline-flex items-center gap-1.5 text-sm font-medium text-ok">
              <Icon name="check" size={15} />
              Plan approuvé
            </span>
          ) : (
            <Button variant="white" icon="check" onClick={onApprove}>
              Approuver
            </Button>
          )}
        </div>
      )}

      {deleting && (
        <Modal
          title={`Supprimer « ${shot.title} » ?`}
          onClose={() => {
            setDeleting(false)
          }}
        >
          <p className="text-sm text-t2">
            {shot.text
              ? 'Son texte sera aussi retiré du script.'
              : 'Ce plan n’a pas de texte : le script ne change pas.'}
          </p>
          <div className="mt-5 flex justify-end gap-2">
            <Button
              variant="ghost"
              onClick={() => {
                setDeleting(false)
              }}
            >
              Annuler
            </Button>
            <Button
              variant="danger"
              onClick={() => {
                setDeleting(false)
                onDelete()
              }}
            >
              Supprimer le plan
            </Button>
          </div>
        </Modal>
      )}
    </div>
  )
}
