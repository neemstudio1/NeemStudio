import { create } from 'zustand'

export type Tone = 'info' | 'ok' | 'err'

export interface ToastItem {
  id: number
  message: string
  tone: Tone
}

interface ToastState {
  toasts: ToastItem[]
  push: (message: string, tone?: Tone) => void
  dismiss: (id: number) => void
}

let nextId = 1

export const useToasts = create<ToastState>((set) => ({
  toasts: [],
  push: (message, tone = 'info') => {
    const id = nextId++
    // au plus 4 visibles : la plus ancienne part
    set((state) => ({ toasts: [...state.toasts, { id, message, tone }].slice(-4) }))
  },
  dismiss: (id) => {
    set((state) => ({ toasts: state.toasts.filter((toast) => toast.id !== id) }))
  },
}))

/** Affiche un message éphémère en bas de l'écran. */
export function toast(message: string, tone: Tone = 'info') {
  useToasts.getState().push(message, tone)
}
