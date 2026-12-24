import type { Product } from '@/features/products/api'
import { selectedOf, type ScriptStep } from '@/features/scripts/api'

import type { Project, StepData } from './api'

export function notesOf(data: StepData): string {
  return typeof data.notes === 'string' ? data.notes : ''
}

/** Ce qui reste à faire, affiché à droite du titre. Chaque étape aura sa liste (J12 à J23). */
export function checklistOf(data: StepData): { label: string; done: boolean }[] {
  return [{ label: 'Notes (facultatif)', done: notesOf(data).trim() !== '' }]
}

/** Étape Produit : ce que la validation exige (au moins 1 photo, nom, durée, ratio). */
export function productChecklist(
  project: Project,
  product: Product | undefined,
): { label: string; done: boolean }[] {
  return [
    { label: 'Photo du produit', done: (product?.photos.length ?? 0) > 0 },
    { label: 'Nom', done: (product?.name.trim() ?? '') !== '' },
    { label: 'Durée', done: project.target_duration_s !== null },
    { label: 'Ratio', done: true },
    { label: 'Prix confirmé (facultatif)', done: product?.price_status === 'confirmed' },
  ]
}

/** Étape Script : une version choisie, sans réplique vide, à la bonne durée. */
export function scriptChecklist(step: ScriptStep | undefined): { label: string; done: boolean }[] {
  const chosen = selectedOf(step)
  const seconds = chosen ? Math.round(chosen.duration_s) : 0
  return [
    { label: 'Version choisie', done: chosen !== undefined },
    {
      label: 'Aucune réplique vide',
      done: chosen !== undefined && chosen.beats.every((beat) => beat.text.trim() !== ''),
    },
    {
      label: chosen ? `Durée ≈ ${String(seconds)} s` : 'Durée',
      done: chosen !== undefined && !chosen.too_long,
    },
  ]
}
