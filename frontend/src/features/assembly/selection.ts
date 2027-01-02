import type { Clip } from './api'

/** Ce qui est choisi dans le montage : le panneau de droite ne montre que ses réglages. */
export type Selection =
  { kind: 'video' | 'subtitles' | 'voice'; shot: string } | { kind: 'cta' | 'music' }

export const isSelected = (selection: Selection | null, kind: Selection['kind'], shot?: string) =>
  selection?.kind === kind && (!('shot' in selection) || selection.shot === shot)

/** « Hook · Titre du plan ». */
export const nameOf = (clip: Clip) => `${clip.part} · ${clip.title}`
