import { create } from 'zustand'

import { missingCredits, type MissingCredits } from './api'

interface State {
  missing: MissingCredits | null
  close: () => void
}

/** Fenêtre « Crédits insuffisants » ouverte, avec ce qu'il manque. */
export const useInsufficientStore = create<State>((set) => ({
  missing: null,
  close: () => {
    set({ missing: null })
  },
}))

/** À brancher sur toute erreur d'API : ouvre la fenêtre si c'est un refus faute de crédits.
 *  Renvoie true si l'erreur a été prise en charge. */
export function handleInsufficientCredits(error: unknown): boolean {
  const missing = missingCredits(error)
  if (missing) useInsufficientStore.setState({ missing })
  return missing !== null
}
