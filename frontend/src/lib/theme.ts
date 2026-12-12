import { useEffect, useSyncExternalStore } from 'react'
import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type ThemePreference = 'dark' | 'light' | 'system'
export type Theme = 'dark' | 'light'

/** Clé lue aussi par le script de index.html, qui pose le thème avant le premier affichage. */
export const THEME_STORAGE_KEY = 'neem-theme'

interface ThemeState {
  preference: ThemePreference
  setPreference: (preference: ThemePreference) => void
}

export const useThemeStore = create<ThemeState>()(
  persist(
    (set) => ({
      preference: 'dark',
      setPreference: (preference) => {
        set({ preference })
      },
    }),
    { name: THEME_STORAGE_KEY },
  ),
)

const lightQuery = () => window.matchMedia('(prefers-color-scheme: light)')

export function resolveTheme(preference: ThemePreference): Theme {
  if (preference !== 'system') return preference
  return lightQuery().matches ? 'light' : 'dark'
}

function applyTheme(theme: Theme) {
  const root = document.documentElement
  if (root.dataset.theme === theme) return
  // fondu court pendant le changement (désactivé par prefers-reduced-motion)
  root.classList.add('theming')
  root.dataset.theme = theme
  window.setTimeout(() => {
    root.classList.remove('theming')
  }, 400)
}

function subscribeSystem(onChange: () => void) {
  const query = lightQuery()
  query.addEventListener('change', onChange)
  return () => {
    query.removeEventListener('change', onChange)
  }
}

/** Thème affiché en ce moment : la préférence, ou celle du système si elle vaut « system ». */
export function useResolvedTheme(): Theme {
  const preference = useThemeStore((state) => state.preference)
  const systemLight = useSyncExternalStore(subscribeSystem, () => lightQuery().matches)
  if (preference !== 'system') return preference
  return systemLight ? 'light' : 'dark'
}

/** Applique le thème au document ; à appeler une fois, à la racine. */
export function useApplyTheme() {
  const theme = useResolvedTheme()
  useEffect(() => {
    applyTheme(theme)
  }, [theme])
}
