import '@/assets/fonts/montage/fonts.css'

import { useEffect, useState } from 'react'

import choices from '@/assets/fonts/montage/fonts.json'

/** Identifiant d'une police au choix (backend/scripts/make_fonts.py). null partout : Geist, celle de
 *  NEEM. */
export type FontName = string

export const KINDS = [
  { value: 'modern', label: 'Modernes' },
  { value: 'impact', label: 'Fortes' },
  { value: 'round', label: 'Rondes' },
  { value: 'hand', label: 'Manuscrites' },
  { value: 'elegant', label: 'Élégantes' },
  { value: 'fun', label: 'Originales' },
]

export const FONTS: { value: FontName | null; label: string; kind: string }[] = [
  { value: null, label: 'Geist', kind: 'modern' },
  ...choices.map(({ id, label, kind }) => ({ value: id, label, kind })),
]

const families = new Map(choices.map(({ id, family }) => [id, family]))

/** Une lettre absente d'une police est prise dans Geist. */
export function familyOf(font: FontName | null) {
  const family = font && families.get(font)
  return family ? `'${family}', Geist, sans-serif` : 'Geist, sans-serif'
}

let pen: CanvasRenderingContext2D | null = null

/** Largeur d'un texte, en hauteurs de lettres. */
export function lengthOf(text: string, font: FontName | null) {
  if (typeof CanvasRenderingContext2D === 'undefined') return text.length * 0.55
  pen ??= document.createElement('canvas').getContext('2d')
  if (!pen) return text.length * 0.55
  pen.font = `700 100px ${familyOf(font)}`
  return pen.measureText(text).width / 100
}

/** Redessine quand cette police est arrivée : les largeurs mesurées avant étaient fausses. */
export function useFont(font: FontName | null) {
  const [, setReady] = useState<FontName | null>(null)
  useEffect(() => {
    if (!('fonts' in document)) return
    let live = true
    void document.fonts
      .load(`700 100px ${familyOf(font)}`)
      .then(() => {
        if (live) setReady(font)
      })
      .catch(() => undefined)
    return () => {
      live = false
    }
  }, [font])
}
