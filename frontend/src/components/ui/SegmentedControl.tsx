import { useRef, type KeyboardEvent } from 'react'

interface SegmentedControlProps<T extends string> {
  label: string
  options: readonly { value: T; label: string }[]
  value: T
  onChange: (value: T) => void
  className?: string
}

/**
 * Groupe d'options exclusives (role="radiogroup") : Tab entre dans le groupe,
 * les flèches changent la valeur, comme des boutons radio natifs.
 */
export function SegmentedControl<T extends string>({
  label,
  options,
  value,
  onChange,
  className = '',
}: SegmentedControlProps<T>) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])

  function onKeyDown(event: KeyboardEvent, index: number) {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key]
    let next: number | undefined
    if (step) next = (index + step + options.length) % options.length
    if (event.key === 'Home') next = 0
    if (event.key === 'End') next = options.length - 1
    const option = next === undefined ? undefined : options[next]
    if (next === undefined || !option) return
    event.preventDefault()
    onChange(option.value)
    refs.current[next]?.focus()
  }

  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={`inline-flex gap-0.5 rounded-control border border-hair bg-(--seg) p-[3px] ${className}`}
    >
      {options.map((option, index) => {
        const on = option.value === value
        return (
          <button
            key={option.value}
            ref={(element) => {
              refs.current[index] = element
            }}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            onClick={() => {
              onChange(option.value)
            }}
            onKeyDown={(event) => {
              onKeyDown(event, index)
            }}
            className={`h-[30px] flex-1 rounded-[8px] px-3 text-[13px] font-medium whitespace-nowrap transition-colors ${
              on
                ? 'bg-(--seg-on) text-t1 shadow-(--seg-on-shadow)'
                : 'text-t2 hover:bg-hover hover:text-t1'
            }`}
          >
            {option.label}
          </button>
        )
      })}
    </div>
  )
}
