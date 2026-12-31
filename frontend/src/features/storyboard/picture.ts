import type { Shot, Sheet } from './api'

/** L'image d'un plan avant sa génération : la fiche de ce qu'on y voit. */
export function pictureOf(shot: Shot, sheets: Sheet[]): Sheet | undefined {
  return (
    sheets.find(({ kind, role }) => kind === 'character' && shot.characters.includes(role ?? '')) ??
    (shot.shows_product ? sheets.find(({ kind }) => kind === 'product') : undefined) ??
    sheets.find(({ kind }) => kind === 'set')
  )
}

/** Début d'un plan dans la publicité, en secondes. */
export function startOf(shots: Shot[], index: number): number {
  return shots.slice(0, index).reduce((sum, { duration_s }) => sum + duration_s, 0)
}

/** « Plan 01 ». */
export function shotName(index: number): string {
  return `Plan ${String(index + 1).padStart(2, '0')}`
}
