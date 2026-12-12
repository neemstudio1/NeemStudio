interface ProgressBarProps {
  /** De 0 à 100. */
  value: number
  label: string
  showValue?: boolean
}

export function ProgressBar({ value, label, showValue = false }: ProgressBarProps) {
  const clamped = Math.min(100, Math.max(0, Math.round(value)))
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex justify-between text-xs text-t2">
        <span>{label}</span>
        {showValue && <span className="font-mono">{clamped} %</span>}
      </div>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={clamped}
        className="h-2 overflow-hidden rounded-full bg-s3"
      >
        <div
          className="h-full rounded-full bg-mark transition-[width] duration-300 ease-neem"
          style={{ width: `${String(clamped)}%` }}
        />
      </div>
    </div>
  )
}
