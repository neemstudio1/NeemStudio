import { IconButton } from '@/components/ui/IconButton'
import { useResolvedTheme, useThemeStore } from '@/lib/theme'

/** Soleil / lune : bascule entre Nuit et Jour (le mode Système se choisit dans le menu profil). */
export function ThemeToggle() {
  const theme = useResolvedTheme()
  const setPreference = useThemeStore((state) => state.setPreference)
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <IconButton
      icon={theme === 'dark' ? 'sun' : 'moon'}
      label={theme === 'dark' ? 'Passer en thème Jour' : 'Passer en thème Nuit'}
      size="md"
      onClick={() => {
        setPreference(next)
      }}
    />
  )
}
