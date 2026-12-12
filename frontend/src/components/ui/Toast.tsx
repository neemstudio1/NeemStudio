import { useEffect } from 'react'

import { Icon, type IconName } from './Icon'
import { useToasts, type ToastItem, type Tone } from './toastStore'

const ICON: Record<Tone, { name: IconName; className: string }> = {
  info: { name: 'info', className: 'text-t2' },
  ok: { name: 'check', className: 'text-ok' },
  err: { name: 'warn', className: 'text-err' },
}

const DURATION = 4500

function ToastView({ item }: { item: ToastItem }) {
  const dismiss = useToasts((state) => state.dismiss)
  useEffect(() => {
    const timer = window.setTimeout(() => {
      dismiss(item.id)
    }, DURATION)
    return () => {
      window.clearTimeout(timer)
    }
  }, [dismiss, item.id])

  return (
    <li className="glass pointer-events-auto flex max-w-[min(440px,calc(100vw-24px))] animate-pop items-center gap-2.5 rounded-xl py-2 pr-2 pl-3.5 text-[13px] text-t1">
      <Icon
        name={ICON[item.tone].name}
        size={16}
        className={`shrink-0 ${ICON[item.tone].className}`}
      />
      <span className="min-w-0 flex-1">{item.message}</span>
      <button
        type="button"
        aria-label="Fermer le message"
        onClick={() => {
          dismiss(item.id)
        }}
        className="grid size-7 shrink-0 place-items-center rounded-lg text-t3 hover:bg-hover hover:text-t1"
      >
        <Icon name="x" size={14} />
      </button>
    </li>
  )
}

/** Pile de toasts, centrée en bas ; à placer une seule fois à la racine de l'app. */
export function Toaster() {
  const toasts = useToasts((state) => state.toasts)
  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-none fixed inset-x-0 bottom-[calc(18px+env(safe-area-inset-bottom))] z-[200] flex justify-center px-3 max-[760px]:bottom-[calc(84px+env(safe-area-inset-bottom))]"
    >
      <ul className="flex flex-col items-center gap-2">
        {toasts.map((item) => (
          <ToastView key={item.id} item={item} />
        ))}
      </ul>
    </div>
  )
}
