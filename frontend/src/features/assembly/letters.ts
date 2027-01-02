import type { Clip, Montage, MontageDraft } from './api'
import { lengthOf } from './fonts'
import { widthAt } from './place'

/** Hauteur des lettres des sous-titres d'un plan, en part du plus petit côté de l'image. Comme dans
 *  le fichier, un mot plus large que la place libre fait écrire plus petit : c'est `widest`. */
export function lettersOf(
  { layout, ratio, settings }: Montage,
  draft: MontageDraft,
  clip: Clip,
  x: number,
) {
  const [across = 9, down = 16] = ratio.split(':').map(Number)
  const { text_size = 100 } = draft.shots?.[clip.shot_id] ?? {}
  const wanted =
    (layout.styles[draft.subtitle_style ?? settings.subtitle_style].size * text_size) / 100
  const room = widthAt(layout, x) * Math.max(across / down, 1)
  let size = wanted
  let widest: string | null = null
  for (const { text } of clip.lines.flatMap((line) => line.words)) {
    const most = room / lengthOf(text, draft.subtitle_font ?? null)
    if (most < size) [size, widest] = [most, text]
  }
  return { size, widest }
}
