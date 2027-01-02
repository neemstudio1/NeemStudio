import { USUAL_LOOK, type BannerLook, type Layout } from './api'
import { familyOf, lengthOf, useFont, type FontName } from './fonts'
import { widthAt } from './place'

const DARK = '#121216'
const LIGHT = '#ffffff'
/** Marge de chaque côté, en hauteurs de lettres. */
const PAD = 1.03
/** Arrondi des coins, en hauteurs de lettres. */
const CORNERS = { pill: '1.09em', rounded: '.545em', square: '0', none: '0' }

/** Noir ou blanc : ce qui se lit le mieux sur cette couleur. */
function readableOn(color: string) {
  const [red = 0, green = 0, blue = 0] = [1, 3, 5].map((n) => parseInt(color.slice(n, n + 2), 16))
  return 0.299 * red + 0.587 * green + 0.114 * blue > 150 ? DARK : LIGHT
}

/** Les lignes du bandeau et la hauteur de ses lettres. Un texte long est écrit plus petit ; s'il
 *  devient bien plus petit que voulu, il passe sur deux lignes. Même calcul dans subtitles.py. */
function fold(
  text: string,
  wanted: number,
  room: number,
  font: FontName | null,
): [string[], number] {
  const longest = (lines: string[]) => Math.max(...lines.map((line) => lengthOf(line, font)))
  const fit = (lines: string[]) => Math.min(wanted, room / (longest(lines) + 2 * PAD))
  const words = text.split(/\s+/)
  const one = [text]
  if (fit(one) >= 0.75 * wanted || words.length < 2) return [one, fit(one)]
  const two = words
    .slice(1)
    .map((_, n) => [words.slice(0, n + 1).join(' '), words.slice(n + 1).join(' ')])
    .reduce((best, lines) => (longest(lines) < longest(best) ? lines : best))
  return [two, fit(two)]
}

/** Le bandeau, comme dans le fichier. `x` : son milieu ; `shape` : largeur de l'image sur sa
 *  hauteur. */
export function Banner({
  text,
  look,
  layout,
  x,
  shape,
}: {
  text: string
  look: BannerLook
  layout: Layout
  x: number
  shape: number
}) {
  const chosen = { ...USUAL_LOOK, ...look }
  useFont(chosen.font)
  const plain = chosen.shape === 'none'
  const color = chosen.color ?? (plain ? LIGHT : readableOn(chosen.background))
  const [lines, size] = fold(
    text,
    (layout.cta_size * chosen.size) / 100,
    widthAt(layout, x) * Math.max(shape, 1),
    chosen.font,
  )
  return (
    <span
      data-testid="bandeau"
      className="block px-[1.03em] py-[.415em] text-center leading-[1.35] font-bold whitespace-pre [paint-order:stroke_fill]"
      style={{
        fontFamily: familyOf(chosen.font),
        fontSize: `${String(size * 100)}cqmin`,
        borderRadius: CORNERS[chosen.shape],
        color,
        ...(plain
          ? // Un contour garde le texte lisible sur n'importe quelle image.
            { WebkitTextStroke: `.16em ${readableOn(color)}` }
          : { background: chosen.background }),
      }}
    >
      {lines.join('\n')}
    </span>
  )
}
