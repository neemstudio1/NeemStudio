import type { Clip, Period } from './api'

export interface Span {
  start: number
  end: number
}

/** Quand le bandeau est affiché, en millisecondes depuis le début de la vidéo : le moment choisi,
 *  sinon pendant la partie CTA. Même calcul dans rules.parts_of. null : nulle part. */
export function spanOf(clips: readonly Clip[], chosen: Period | null | undefined): Span | null {
  let total = 0
  let usual = null as Span | null
  for (const { duration_ms, shows_cta } of clips) {
    if (shows_cta) usual = { start: usual?.start ?? total, end: total + duration_ms }
    total += duration_ms
  }
  const end = Math.min(chosen?.end_ms ?? total, total)
  return chosen && chosen.start_ms < end ? { start: chosen.start_ms, end } : usual
}

/** Ce qu'on enregistre pour ce moment ; null : le moment habituel. */
export function periodOf(clips: readonly Clip[], { start, end }: Span): Period | null {
  const usual = spanOf(clips, null)
  const total = clips.reduce((sum, { duration_ms }) => sum + duration_ms, 0)
  if (usual?.start === start && usual.end === end) return null
  // Jusqu'à la fin, même si une vidéo refaite est plus longue.
  return { start_ms: Math.round(start), end_ms: end >= total ? null : Math.round(end) }
}
