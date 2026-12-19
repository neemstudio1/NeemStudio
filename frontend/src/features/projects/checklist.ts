import type { StepData } from './api'

export function notesOf(data: StepData): string {
  return typeof data.notes === 'string' ? data.notes : ''
}

/** Ce qui reste à faire, affiché à droite du titre. Chaque étape aura sa liste (J12 à J23). */
export function checklistOf(data: StepData): { label: string; done: boolean }[] {
  return [{ label: 'Notes (facultatif)', done: notesOf(data).trim() !== '' }]
}
