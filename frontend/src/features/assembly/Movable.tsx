import { useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'

import type { Layout, Spot } from './api'
import { spotAt, widthAt } from './place'

interface MovableProps {
  label: string
  /** Place actuelle. */
  spot: Spot
  layout: Layout
  /** Hauteur à ne pas dépasser, en part de l'image. */
  top: number
  selected: boolean
  /** Absents : le texte ne se déplace pas. */
  onSelect?: (() => void) | undefined
  onMove?: ((spot: Spot) => void) | undefined
  /** Un déplacement est en cours : au milieu, ou non ; null : fini. */
  onDrag: (middle: boolean | null) => void
  opacity?: number
  children: (spot: Spot) => ReactNode
}

const ARROWS: Record<string, [number, number]> = {
  ArrowLeft: [-0.01, 0],
  ArrowRight: [0.01, 0],
  ArrowUp: [0, 0.01],
  ArrowDown: [0, -0.01],
}

/** Un texte posé sur la vidéo, à glisser avec la souris, le doigt ou les flèches du clavier. */
export function Movable({
  label,
  spot,
  layout,
  top,
  selected,
  onSelect,
  onMove,
  onDrag,
  opacity = 1,
  children,
}: MovableProps) {
  const [moving, setMoving] = useState<Spot | null>(null)
  const grip = useRef<{ x: number; y: number; from: Spot } | null>(null)
  const at = moving ?? spot

  const grab = (event: PointerEvent<HTMLDivElement>) => {
    event.stopPropagation()
    onSelect?.()
    if (!onMove || event.button !== 0) return
    event.currentTarget.setPointerCapture(event.pointerId)
    grip.current = { x: event.clientX, y: event.clientY, from: spot }
  }
  const drag = (event: PointerEvent<HTMLDivElement>) => {
    const frame = event.currentTarget.parentElement?.getBoundingClientRect()
    if (!grip.current || !frame) return
    const { x, y, from } = grip.current
    const [right, down] = [event.clientX - x, event.clientY - y]
    // Un simple clic tremble un peu : il ne déplace rien.
    if (!moving && Math.hypot(right, down) < 4) return
    const next = spotAt(from.x + right / frame.width, from.bottom - down / frame.height, top)
    setMoving(next)
    onDrag(next.x === 0.5)
  }
  const drop = () => {
    grip.current = null
    if (!moving) return
    onMove?.(moving)
    setMoving(null)
    onDrag(null)
  }
  const nudge = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Enter') onSelect?.()
    const step = ARROWS[event.key]
    if (!step || !onMove) return
    event.preventDefault()
    onSelect?.()
    onMove(spotAt(spot.x + step[0], spot.bottom + step[1], top, false))
  }

  return (
    <div
      {...(onSelect && { role: 'button', tabIndex: 0, 'aria-pressed': selected })}
      aria-label={onSelect && label}
      onPointerDown={grab}
      onPointerMove={drag}
      onPointerUp={drop}
      onPointerCancel={drop}
      onKeyDown={nudge}
      className={`absolute flex w-max -translate-x-1/2 touch-none justify-center rounded-md outline-offset-4 outline-white select-none ${
        onSelect ? '' : 'pointer-events-none'
      } ${onMove ? (moving ? 'cursor-grabbing' : 'cursor-grab') : ''} ${
        selected || moving
          ? 'outline-2 outline-dashed'
          : 'hover:outline-1 hover:outline-dashed focus-visible:outline-2'
      }`}
      style={{
        left: `${String(at.x * 100)}%`,
        bottom: `${String(at.bottom * 100)}%`,
        maxWidth: `${String(widthAt(layout, at.x) * 100)}%`,
        opacity,
      }}
    >
      {children(at)}
    </div>
  )
}
