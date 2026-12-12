import type { InputHTMLAttributes, TextareaHTMLAttributes } from 'react'

/** Champ 40 px du prototype ; focus jaune la nuit, violet avec halo le jour. */
export const fieldClass =
  'w-full rounded-control border border-line bg-(--field) px-3.5 text-sm text-t1 outline-none transition-[border-color,box-shadow] placeholder:text-t3 hover:border-line-2 focus:border-mark focus-visible:outline-none focus:shadow-[0_0_0_3px_var(--sec-soft)] aria-invalid:border-err disabled:opacity-60'

export function Input({ className = '', ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={`h-10 ${fieldClass} ${className}`} {...props} />
}

export function Textarea({
  className = '',
  rows = 4,
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      rows={rows}
      className={`resize-y py-2.5 leading-normal ${fieldClass} ${className}`}
      {...props}
    />
  )
}
