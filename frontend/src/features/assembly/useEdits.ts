import type { Montage, MontageDraft, ShotSettings } from './api'
import type { Selection } from './selection'

/** Les gestes du montage. `onChange` reçoit ce qui change dans la saisie de l'étape. */
export function useEdits(
  { clips }: Montage,
  draft: MontageDraft,
  onChange: (changes: Partial<MontageDraft>) => void,
) {
  const shots = draft.shots ?? {}
  const setShots = (ids: string[], changes: ShotSettings) => {
    onChange({
      shots: {
        ...shots,
        ...Object.fromEntries(ids.map((id) => [id, { ...shots[id], ...changes }])),
      },
    })
  }
  const setShot = (id: string, changes: ShotSettings) => {
    setShots([id], changes)
  }

  return {
    change: onChange,
    setShot,
    /** Les sous-titres de tous les plans à cette place, ou à cette taille. */
    alignSubtitles: (same: Pick<ShotSettings, 'place' | 'text_size'>) => {
      setShots(
        clips.map(({ shot_id }) => shot_id),
        same,
      )
    },
    /** Le même volume pour toutes les voix, sauf celles qui sont supprimées. */
    levelVoices: (video_volume: number) => {
      onChange({
        video_volume,
        shots: Object.fromEntries(
          Object.entries(shots).map(([id, own]) => [
            id,
            own.volume === 0 ? own : { ...own, volume: null },
          ]),
        ),
      })
    },
    /** Supprime ce qui est choisi ; une vidéo ne se supprime pas ici. */
    remove: (selection: Selection) => {
      if (selection.kind === 'subtitles') setShot(selection.shot, { subtitles: false })
      else if (selection.kind === 'voice') setShot(selection.shot, { volume: 0 })
      else if (selection.kind === 'cta') onChange({ cta: false })
      else if (selection.kind === 'music') onChange({ music_id: null })
    },
  }
}

export type Edits = ReturnType<typeof useEdits>
