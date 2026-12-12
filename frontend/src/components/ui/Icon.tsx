import { ICONS, type IconName } from './icons'

export type { IconName }

interface IconProps {
  name: IconName
  size?: number
  className?: string
  strokeWidth?: number
}

/**
 * Icône du jeu NEEM (24×24, trait fin, couleur du texte).
 * Toujours décorative : le libellé accessible est porté par le bouton ou le texte voisin.
 */
export function Icon({ name, size = 16, className, strokeWidth = 1.7 }: IconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className={className}
      // Tracés constants générés depuis le prototype (icons.ts), jamais une donnée utilisateur.
      dangerouslySetInnerHTML={{ __html: ICONS[name] }}
    />
  )
}
