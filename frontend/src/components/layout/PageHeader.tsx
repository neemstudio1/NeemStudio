import { useEffect, type ReactNode } from 'react'

interface PageHeaderProps {
  title: string
  /** Fil d'Ariane ou sur-titre en petites capitales. */
  eyebrow?: string | undefined
  description?: ReactNode | undefined
  actions?: ReactNode
}

/** En-tête de page : titre (h1), sur-titre, phrase d'aide, actions ; met aussi à jour l'onglet. */
export function PageHeader({ title, eyebrow, description, actions }: PageHeaderProps) {
  useEffect(() => {
    document.title = `${title} · NEEM STUDIO`
  }, [title])

  return (
    <header className="flex flex-wrap items-end justify-between gap-4">
      <div className="flex min-w-0 flex-col gap-1.5">
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1 className="text-[28px] leading-tight font-semibold tracking-[-0.025em] sm:text-[32px]">
          {title}
        </h1>
        {description && <p className="max-w-2xl text-[15px] text-t2">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
    </header>
  )
}
