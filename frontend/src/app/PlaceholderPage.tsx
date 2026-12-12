import type { ReactNode } from 'react'

import { PageHeader } from '@/components/layout/PageHeader'
import { Card } from '@/components/ui/Card'
import { Icon } from '@/components/ui/Icon'

interface PlaceholderPageProps {
  title: string
  eyebrow?: string | undefined
  /** Ce que contiendra la page, et quand. */
  upcoming: string
  children?: ReactNode
}

/** Page vide du shell (J05) : le contenu réel arrive avec les tâches suivantes. */
export function PlaceholderPage({ title, eyebrow, upcoming, children }: PlaceholderPageProps) {
  return (
    <div className="mx-auto flex w-full max-w-[1120px] flex-col gap-8">
      <PageHeader title={title} eyebrow={eyebrow} />
      <Card className="flex items-start gap-3 text-t2">
        <Icon name="clock" size={18} className="mt-0.5 shrink-0 text-t3" />
        <p>{upcoming}</p>
      </Card>
      {children}
    </div>
  )
}
