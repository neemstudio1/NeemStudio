import type { ButtonHTMLAttributes } from 'react'

import { Icon, type IconName } from './Icon'

export type ButtonVariant = 'primary' | 'white' | 'ghost' | 'quiet' | 'danger'
export type ButtonSize = 'sm' | 'md' | 'lg'

const VARIANTS: Record<ButtonVariant, string> = {
  // action principale : jaune plein la nuit (ombre interne basse), noir le jour
  primary: 'bg-acc text-acc-ink font-[650] shadow-(--btn-primary-shadow) hover:brightness-106',
  white: 'bg-(--btn-white) text-(--btn-white-ink) border border-(--btn-line) hover:opacity-90',
  ghost: 'bg-(--btn-ghost) text-t1 border border-(--btn-line) hover:bg-(--btn-ghost-h)',
  quiet: 'text-t2 hover:bg-hover hover:text-t1',
  danger: 'text-err hover:bg-err/10',
}

/** Hauteurs du prototype : 30 · 36 · 44 px. */
const SIZES: Record<ButtonSize, string> = {
  sm: 'h-[30px] px-3 text-[13px] gap-1.5 rounded-[9px]',
  md: 'h-9 px-4 text-sm gap-2 rounded-control',
  lg: 'h-11 px-5 text-[15px] gap-2 rounded-xl',
}

function buttonClass(variant: ButtonVariant = 'primary', size: ButtonSize = 'md') {
  return `inline-flex shrink-0 items-center justify-center font-semibold whitespace-nowrap transition-[background-color,opacity,filter,transform] duration-150 active:scale-[.98] disabled:pointer-events-none disabled:opacity-50 ${SIZES[size]} ${VARIANTS[variant]}`
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
  icon?: IconName
}

export function Button({
  variant = 'primary',
  size = 'md',
  icon,
  type = 'button',
  className = '',
  children,
  ...props
}: ButtonProps) {
  return (
    <button type={type} className={`${buttonClass(variant, size)} ${className}`} {...props}>
      {icon && <Icon name={icon} size={size === 'lg' ? 18 : 16} />}
      {children}
    </button>
  )
}
