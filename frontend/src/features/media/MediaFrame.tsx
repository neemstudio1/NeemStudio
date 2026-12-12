import type { ReactNode } from 'react'

import { Icon } from '@/components/ui/Icon'

export function MediaFrame({ className, children }: { className: string; children: ReactNode }) {
  return <div className={`relative overflow-hidden bg-s2 ${className}`}>{children}</div>
}

export function MediaFailed({ label = 'Média illisible' }: { label?: string }) {
  return (
    <div className="absolute inset-0 grid place-items-center p-2 text-center text-xs text-t3">
      <span className="flex flex-col items-center gap-1">
        <Icon name="warn" size={16} />
        {label}
      </span>
    </div>
  )
}
