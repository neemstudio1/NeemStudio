import { useRef, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'

import { clock } from '@/lib/clock'

import type { Span } from './span'

/** Durée minimale du bandeau. */
const SHORTEST = 500
/** À moins de tant de pixels d'un repère, le bout s'y colle. */
const SNAP = 7

/** Le bandeau sur sa piste. Ses deux bouts se tirent, avec la souris, le doigt ou les flèches. */
export function BannerTrack({
  span,
  total,
  marks,
  onGrab,
  onStretch,
  children,
}: {
  span: Span
  total: number
  /** Repères où les bouts se collent : débuts des vidéos, lecture. */
  marks: number[]
  onGrab: () => void
  /** Absent : les bouts ne se tirent pas. `at` : le bout tiré, à montrer dans l'aperçu. */
  onStretch?: ((span: Span, at: number) => void) | undefined
  children: ReactNode
}) {
  const lane = useRef<HTMLDivElement>(null)
  const held = useRef<number[] | null>(null)
  const part = (ms: number) => `${String(total ? (100 * ms) / total : 0)}%`

  const pull = (side: keyof Span, at: number) => {
    // Entier, comme ce qui est enregistré : l'aperçu se place juste où le bandeau commence.
    const wanted = Math.round(at)
    const short = Math.min(SHORTEST, total)
    if (side === 'start') {
      const start = Math.min(Math.max(wanted, 0), span.end - short)
      onStretch?.({ ...span, start }, start)
    } else {
      const end = Math.max(Math.min(wanted, total), span.start + short)
      onStretch?.({ ...span, end }, end - 1)
    }
  }
  const grab = (event: PointerEvent<HTMLElement>) => {
    // La lecture, elle, ne bouge pas.
    event.stopPropagation()
    if (event.button !== 0) return
    event.currentTarget.setPointerCapture(event.pointerId)
    held.current = [0, total, ...marks]
    onGrab()
  }
  const drag = (side: keyof Span) => (event: PointerEvent<HTMLElement>) => {
    const frame = lane.current?.getBoundingClientRect()
    if (!held.current || !frame?.width) return
    event.stopPropagation()
    const scale = total / frame.width
    const at = (event.clientX - frame.left) * scale
    const near = held.current.find((mark) => Math.abs(mark - at) < SNAP * scale)
    pull(side, near ?? at)
  }
  const drop = () => {
    held.current = null
  }
  const nudge = (side: keyof Span) => (event: KeyboardEvent) => {
    const step = { ArrowLeft: -100, ArrowRight: 100 }[event.key]
    if (!step) return
    event.preventDefault()
    pull(side, span[side] + step)
  }

  return (
    <div ref={lane} className="relative min-w-0 flex-1">
      <div
        className="absolute inset-y-0 flex"
        style={{ left: part(span.start), width: part(span.end - span.start) }}
      >
        {children}
        {onStretch &&
          (['start', 'end'] as const).map((side) => (
            <span
              key={side}
              role="slider"
              tabIndex={0}
              aria-label={side === 'start' ? 'Début du bandeau' : 'Fin du bandeau'}
              aria-valuemin={0}
              aria-valuemax={Math.round(total)}
              aria-valuenow={Math.round(span[side])}
              aria-valuetext={clock(span[side])}
              title="Tirez pour choisir quand il s’affiche"
              onPointerDown={grab}
              onPointerMove={drag(side)}
              onPointerUp={drop}
              onPointerCancel={drop}
              onKeyDown={nudge(side)}
              className={`absolute inset-y-0 grid w-3 cursor-ew-resize touch-none place-items-center bg-mark outline-offset-1 after:h-3 after:w-0.5 after:rounded-full after:bg-panel ${
                side === 'start' ? 'left-0 rounded-l-[7px]' : 'right-0 rounded-r-[7px]'
              }`}
            />
          ))}
      </div>
    </div>
  )
}
