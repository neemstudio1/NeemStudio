import { useState } from 'react'

import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { toast } from '@/components/ui/toastStore'
import { useMedia, type Media } from '@/features/media/api'
import { MediaDropzone } from '@/features/media/MediaDropzone'

import { IMPORT_MAX_S, TITLE_MAX, useImportTrack } from './api'

/** « afro_ete-2026.mp3 » → « afro ete 2026 ». */
const titleFrom = (name: string | null) =>
  (name ?? '')
    .replace(/\.[^.]+$/, '')
    .replace(/[_-]+/g, ' ')
    .trim()
    .slice(0, TITLE_MAX)

/** Le client ajoute sa musique : fichier, écoute, titre, puis accord sur les droits. */
export function ImportMusicModal({ onClose }: { onClose: () => void }) {
  const [media, setMedia] = useState<Media | null>(null)
  const [title, setTitle] = useState('')
  const [rights, setRights] = useState(false)
  const add = useImportTrack()
  const { data: files } = useMedia(media ? [media.id] : [])
  const tooLong = (media?.duration_ms ?? 0) > IMPORT_MAX_S * 1000

  const onAdd = () => {
    if (!media) return
    add.mutate(
      { media_id: media.id, title: title.trim(), rights_confirmed: rights },
      {
        onSuccess: (track) => {
          toast(`« ${track.title} » est dans vos musiques`, 'ok')
          onClose()
        },
        onError: (error) => {
          toast(error.message, 'err')
        },
      },
    )
  }

  return (
    <Modal title="Importer ma musique" onClose={onClose}>
      <div className="flex flex-col gap-4">
        {media && !tooLong ? (
          <>
            <audio
              controls
              src={files?.[0]?.url ?? undefined}
              aria-label="Écouter ma musique"
              className="w-full"
            />
            <Field
              label="Titre"
              maxLength={TITLE_MAX}
              value={title}
              onChange={(event) => {
                setTitle(event.target.value)
              }}
            />
          </>
        ) : (
          <>
            <MediaDropzone
              kinds={['audio']}
              multiple={false}
              title="Choisissez un fichier"
              onUploaded={(uploaded) => {
                setMedia(uploaded)
                setTitle(titleFrom(uploaded.original_name))
              }}
            />
            {tooLong ? (
              <p role="alert" className="text-sm text-err">
                Cette musique est trop longue : {IMPORT_MAX_S / 60} minutes au plus.
              </p>
            ) : (
              <p className="text-xs text-t3">{IMPORT_MAX_S / 60} minutes au plus.</p>
            )}
          </>
        )}
        <label className="flex cursor-pointer items-start gap-2.5 text-sm text-t2">
          <input
            type="checkbox"
            checked={rights}
            onChange={(event) => {
              setRights(event.target.checked)
            }}
            className="mt-0.5 size-4 shrink-0 accent-(--mark)"
          />
          J’ai le droit d’utiliser cette musique dans une publicité.
        </label>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button
            disabled={!media || tooLong || !rights || title.trim() === '' || add.isPending}
            onClick={onAdd}
          >
            Ajouter
          </Button>
        </div>
      </div>
    </Modal>
  )
}
