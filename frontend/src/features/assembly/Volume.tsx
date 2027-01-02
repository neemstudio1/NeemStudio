import { useRef } from 'react'

import { Chip } from '@/components/ui/Chip'
import { IconButton } from '@/components/ui/IconButton'

/** Un volume, comme dans un logiciel de montage : curseur, son coupé, et automatique si possible. */
export function Volume({
  label,
  value,
  usual,
  max = 100,
  automatic = false,
  disabled,
  onChange,
  onAutomatic,
}: {
  label: string
  value: number
  /** Remis quand on rétablit un son coupé dès l'arrivée. */
  usual: number
  max?: number
  automatic?: boolean
  disabled: boolean
  onChange: (value: number) => void
  onAutomatic?: () => void
}) {
  const before = useRef(usual)
  const muted = value === 0
  return (
    <div className="flex flex-col gap-1 text-[13px] text-t2">
      <div className="flex items-center justify-between gap-2">
        {label}
        <span className="flex items-center gap-2">
          {onAutomatic && (
            <Chip
              selected={automatic}
              disabled={disabled}
              className="h-6 px-2 text-xs"
              onClick={onAutomatic}
            >
              Automatique
            </Chip>
          )}
          <span className="w-11 text-right font-mono text-xs text-t3">{value} %</span>
        </span>
      </div>
      <div className="flex items-center gap-2">
        <IconButton
          icon={muted ? 'mute' : 'volume'}
          size="sm"
          tone="quiet"
          label={`${muted ? 'Rétablir' : 'Couper'} : ${label.toLowerCase()}`}
          disabled={disabled}
          onClick={() => {
            if (!muted) before.current = value
            onChange(muted ? before.current : 0)
          }}
        />
        <input
          type="range"
          aria-label={label}
          min={0}
          max={max}
          step={5}
          value={value}
          disabled={disabled}
          onChange={(event) => {
            onChange(event.target.valueAsNumber)
          }}
          className="h-6 w-full min-w-0 cursor-pointer accent-(--mark)"
        />
      </div>
    </div>
  )
}
