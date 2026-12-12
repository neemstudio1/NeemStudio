interface ToggleProps {
  checked: boolean
  onChange: (checked: boolean) => void
  /** Libellé visible à côté de l'interrupteur. */
  label: string
  description?: string
  disabled?: boolean
}

/** Interrupteur 34×20 du prototype, exposé comme role="switch". */
export function Toggle({ checked, onChange, label, description, disabled }: ToggleProps) {
  return (
    <label
      className={`flex items-center gap-3 text-sm ${disabled ? 'opacity-50' : 'cursor-pointer'}`}
    >
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="text-t1">{label}</span>
        {description && <span className="text-xs text-t3">{description}</span>}
      </span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => {
          onChange(!checked)
        }}
        className="relative h-5 w-[34px] shrink-0 rounded-full bg-(--toggle-off) transition-colors duration-200 aria-checked:bg-mark"
      >
        <span
          aria-hidden="true"
          className={`absolute top-0.5 left-0.5 size-4 rounded-full transition-transform duration-200 ease-neem ${checked ? 'translate-x-3.5 bg-mark-ink' : 'bg-(--toggle-knob)'}`}
        />
      </button>
    </label>
  )
}
