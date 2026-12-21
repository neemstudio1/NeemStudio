import { Icon } from '@/components/ui/Icon'

import { formatCredits, useEstimate, type EstimateItem } from './api'

/** « Estimation 53,2 crédits », pour la barre du bas des étapes. */
export function CostEstimate({ items }: { items: EstimateItem[] }) {
  const { data, isError } = useEstimate(items)
  const value = items.length === 0 ? '0' : data?.total
  return (
    <span className="inline-flex items-center gap-1.5 text-[13px] text-t2" aria-live="polite">
      <Icon name="coin" size={14} />
      Estimation{' '}
      <b className="font-mono font-semibold text-t1">
        {value !== undefined ? formatCredits(value) : isError ? '—' : '…'}
      </b>{' '}
      crédits
    </span>
  )
}
