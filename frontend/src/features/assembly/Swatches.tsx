import { Icon } from '@/components/ui/Icon'

const COLORS = [
  ['#ffffff', 'Blanc'],
  ['#121216', 'Noir'],
  ['#ffc633', 'Jaune'],
  ['#f97316', 'Orange'],
  ['#e5342b', 'Rouge'],
  ['#ec4899', 'Rose'],
  ['#6b4df0', 'Violet'],
  ['#2563eb', 'Bleu'],
  ['#1fa855', 'Vert'],
] as const

const dot =
  'relative grid size-7 shrink-0 place-items-center rounded-full border border-line-2 transition-transform hover:scale-110 disabled:pointer-events-none disabled:opacity-50'
const on = 'outline-2 outline-offset-2 outline-mark'

/** Une couleur : quelques-unes toutes prêtes, ou n'importe laquelle. */
export function Swatches({
  label,
  value,
  automatic = false,
  disabled,
  onChange,
}: {
  label: string
  /** null : choisie automatiquement. */
  value: string | null
  automatic?: boolean
  disabled: boolean
  onChange: (color: string | null) => void
}) {
  const other = value !== null && !COLORS.some(([color]) => color === value)
  return (
    <div role="group" aria-label={label} className="flex flex-col gap-2">
      <span className="text-[13px] text-t2">{label}</span>
      <div className="flex flex-wrap items-center gap-2">
        {automatic && (
          <button
            type="button"
            aria-pressed={value === null}
            title="Le plus lisible sur le fond"
            disabled={disabled}
            onClick={() => {
              onChange(null)
            }}
            className={`h-7 rounded-full border border-line-2 px-2.5 text-xs disabled:opacity-50 ${value === null ? on : 'text-t2'}`}
          >
            Auto
          </button>
        )}
        {COLORS.map(([color, name]) => (
          <button
            key={color}
            type="button"
            aria-label={name}
            title={name}
            aria-pressed={value === color}
            disabled={disabled}
            onClick={() => {
              onChange(color)
            }}
            style={{ background: color }}
            className={`${dot} ${value === color ? on : ''}`}
          />
        ))}
        <label
          title="Autre couleur"
          style={other ? { background: value } : undefined}
          className={`${dot} ${disabled ? 'opacity-50' : 'cursor-pointer'} ${other ? on : 'text-t2'}`}
        >
          {!other && <Icon name="plus" size={13} />}
          <input
            type="color"
            aria-label={`${label} : autre couleur`}
            value={value ?? '#ffffff'}
            disabled={disabled}
            onChange={(event) => {
              onChange(event.target.value)
            }}
            className="absolute inset-0 size-full cursor-pointer opacity-0"
          />
        </label>
      </div>
    </div>
  )
}
