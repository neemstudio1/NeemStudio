import { useId, useRef, useState, type DragEvent } from 'react'

import { Icon } from '@/components/ui/Icon'

import type { Media } from './api'
import { acceptAttribute, acceptedLabels, humanSize, MAX_SIZE, type MediaKind } from './rules'
import { useUploadQueue, type UploadItem } from './useUploadQueue'

const KIND_ICON = { image: 'image', video: 'video', audio: 'audio' } as const

interface MediaDropzoneProps {
  /** Natures acceptées. */
  kinds?: readonly MediaKind[]
  multiple?: boolean
  /** Titre de la zone. */
  title?: string
  /** Appelé pour chaque fichier vérifié et enregistré par l'API. */
  onUploaded?: (media: Media) => void
  className?: string
}

function limitsHint(kinds: readonly MediaKind[]): string {
  const limits = kinds.map((kind) => humanSize(MAX_SIZE[kind]))
  const unique = [...new Set(limits)]
  return `${acceptedLabels(kinds)} · ${unique.length === 1 ? `${unique[0] ?? ''} max` : `jusqu’à ${unique.at(-1) ?? ''}`}`
}

/** Zone de dépôt : glisser-déposer ou clic, contrôle immédiat, envoi direct au stockage. */
export function MediaDropzone({
  kinds = ['image'],
  multiple = true,
  title,
  onUploaded,
  className = '',
}: MediaDropzoneProps) {
  const input = useRef<HTMLInputElement>(null)
  const hintId = useId()
  const [over, setOver] = useState(false)
  const { items, add, remove } = useUploadQueue(kinds, onUploaded)

  const pick = (files: FileList | null) => {
    if (!files || files.length === 0) return
    add(multiple ? Array.from(files) : [files[0] as File])
  }
  const onDrop = (event: DragEvent) => {
    event.preventDefault()
    setOver(false)
    pick(event.dataTransfer.files)
  }

  const uploading = items.filter((item) => item.state === 'uploading' || item.state === 'queued')
  const done = items.filter((item) => item.state === 'done').length
  const heading =
    title ??
    (multiple
      ? 'Glissez vos fichiers ici ou cliquez pour importer'
      : 'Glissez un fichier ici ou cliquez pour importer')

  return (
    <div className={`flex flex-col gap-2.5 ${className}`}>
      <button
        type="button"
        aria-describedby={hintId}
        onClick={() => input.current?.click()}
        onDragOver={(event) => {
          event.preventDefault()
          setOver(true)
        }}
        onDragLeave={() => {
          setOver(false)
        }}
        onDrop={onDrop}
        className={`group flex min-h-[150px] flex-col items-center justify-center gap-2 rounded-card border border-dashed p-5 text-center transition-colors duration-200 ${over ? 'border-mark bg-(--sec-soft)' : 'border-line-2 bg-bg-2 hover:border-mark'}`}
      >
        <span className="flex gap-1.5" aria-hidden="true">
          {kinds.map((kind) => (
            <span
              key={kind}
              className="grid size-[30px] place-items-center rounded-full bg-s4 text-t2 transition-colors group-hover:text-t1"
            >
              <Icon name={KIND_ICON[kind]} size={16} />
            </span>
          ))}
        </span>
        <b className="text-sm font-semibold text-t1">{heading}</b>
        <small id={hintId} className="text-xs text-t3">
          {limitsHint(kinds)}
        </small>
      </button>
      <input
        ref={input}
        type="file"
        hidden
        multiple={multiple}
        accept={acceptAttribute(kinds)}
        onChange={(event) => {
          pick(event.target.files)
          event.target.value = ''
        }}
      />

      <p role="status" className="sr-only">
        {uploading.length > 0
          ? `Envoi de ${String(uploading.length)} fichier${uploading.length > 1 ? 's' : ''} en cours.`
          : done > 0
            ? `${String(done)} fichier${done > 1 ? 's' : ''} importé${done > 1 ? 's' : ''}.`
            : ''}
      </p>

      {items.length > 0 && (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(110px,1fr))] gap-2">
          {items.map((item) => (
            <UploadTile key={item.key} item={item} onRemove={remove} />
          ))}
        </ul>
      )}
    </div>
  )
}

function UploadTile({ item, onRemove }: { item: UploadItem; onRemove: (key: string) => void }) {
  const percent = Math.round(item.progress * 100)
  return (
    <li
      className={`relative aspect-square overflow-hidden rounded-tile border ${item.state === 'error' ? 'border-err' : 'border-line'} bg-s2`}
    >
      {item.preview ? (
        <img src={item.preview} alt={item.name} className="size-full object-cover" />
      ) : (
        <div className="grid size-full place-items-center p-2 text-center">
          <span className="flex min-w-0 flex-col items-center gap-1.5 text-xs text-t2">
            <Icon name={item.kind ? KIND_ICON[item.kind] : 'warn'} size={18} />
            <span className="line-clamp-2 break-all">{item.name}</span>
          </span>
        </div>
      )}

      {item.state === 'error' && (
        <div className="absolute inset-0 flex flex-col justify-end bg-(--scrim) p-2">
          <p className="line-clamp-4 text-[11px] leading-snug text-t1" role="alert">
            {item.error}
          </p>
        </div>
      )}

      {(item.state === 'uploading' || item.state === 'queued') && (
        <div className="absolute inset-x-2 bottom-2">
          <div
            role="progressbar"
            aria-label={`Envoi de ${item.name}`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            className="h-1.5 overflow-hidden rounded-full bg-black/50"
          >
            <div
              className="h-full rounded-full bg-mark transition-[width] duration-200"
              style={{ width: `${String(percent)}%` }}
            />
          </div>
        </div>
      )}

      {item.state === 'done' && (
        <span className="absolute bottom-1.5 left-1.5 grid size-5 place-items-center rounded-full bg-ok text-black">
          <Icon name="check" size={12} />
        </span>
      )}

      <button
        type="button"
        aria-label={item.state === 'uploading' ? `Annuler ${item.name}` : `Retirer ${item.name}`}
        title={item.state === 'uploading' ? 'Annuler' : 'Retirer'}
        onClick={() => {
          onRemove(item.key)
        }}
        className="absolute top-1.5 right-1.5 grid size-[22px] place-items-center rounded-badge bg-black/60 text-white hover:bg-black/80"
      >
        <Icon name="x" size={12} />
      </button>
    </li>
  )
}
