import type { Layout, Spot } from './api'

/** Limites du serveur (assembly/rules.py). Un sous-titre garde la place de ses lignes au-dessus. */
const SIDES = [0.25, 0.75] as const
const BOTTOM = 0.02
export const TOP = { subtitles: 0.8, cta: 0.9 }
/** Près du milieu, le texte s'y colle. */
const SNAP = 0.02

const between = (value: number, low: number, high: number) =>
  Math.min(Math.max(Math.round(value * 1000) / 1000, low), high)

/** La place permise la plus proche. */
export function spotAt(x: number, bottom: number, top: number, snap = true): Spot {
  const middle = snap && Math.abs(x - 0.5) < SNAP
  return { x: middle ? 0.5 : between(x, ...SIDES), bottom: between(bottom, BOTTOM, top) }
}

/** Largeur libre, en part de l'image : près d'un bord, le texte passe à la ligne (comme dans le
 *  fichier, rules.width_at). */
export function widthAt(layout: Layout, x: number) {
  return Math.min(1 - 2 * layout.side, 2 * Math.min(x, 1 - x) - 0.06)
}
