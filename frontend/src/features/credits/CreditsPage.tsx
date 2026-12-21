import { useState } from 'react'

import { PageHeader } from '@/components/layout/PageHeader'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Notice } from '@/components/ui/Notice'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'

import { formatCredits, useBalance, useLedger, type LedgerLine } from './api'

const DATE = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })

function operation(line: LedgerLine): string {
  // Plans lancés ensemble dont une partie a échoué : seuls les réussis sont débités.
  if (line.entry_type === 'capture' && line.jobs < line.jobs_launched) {
    return `${line.reason} · ${String(line.jobs)} réussis sur ${String(line.jobs_launched)}`
  }
  return line.reason
}

/** Solde et historique de l'espace actif. L'achat arrive en J26. */
export function CreditsPage() {
  const [page, setPage] = useState(1)
  const balance = useBalance()
  const ledger = useLedger(page)
  const items = ledger.data?.items ?? []

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Crédits & abonnement"
        description="Les crédits sont mis de côté au lancement d’une génération, débités si elle réussit et rendus si elle échoue."
        actions={
          <Button
            onClick={() => {
              toast('L’achat de crédits arrive bientôt.')
            }}
          >
            Acheter des crédits
          </Button>
        }
      />

      <Card className="flex flex-col gap-2">
        <span className="eyebrow">Solde</span>
        {balance.data ? (
          <>
            <span className="font-mono text-[44px] leading-none font-semibold tracking-[-0.04em]">
              {formatCredits(balance.data.available)}
            </span>
            <span className="text-[13px] text-t3">
              {Number(balance.data.reserved) > 0
                ? `${formatCredits(balance.data.reserved)} crédits réservés par des générations en cours`
                : 'Aucune génération en cours'}
            </span>
          </>
        ) : (
          <Skeleton className="h-11 w-40" />
        )}
      </Card>

      <section className="flex flex-col gap-3" aria-labelledby="historique">
        <h2 id="historique" className="text-lg font-semibold">
          Historique
        </h2>
        {ledger.error && <Notice tone="error">{ledger.error.message}</Notice>}
        {ledger.data && items.length === 0 && (
          <p className="text-sm text-t3">Aucun mouvement pour l’instant.</p>
        )}
        {items.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-t3">
                <tr>
                  <th className="py-2 pr-4 font-medium">Date</th>
                  <th className="py-2 pr-4 font-medium">Opération</th>
                  <th className="py-2 pr-4 font-medium">Projet</th>
                  <th className="py-2 text-right font-medium">Crédits</th>
                </tr>
              </thead>
              <tbody>
                {items.map((line) => {
                  const amount = Number(line.amount)
                  return (
                    <tr key={`${line.id}-${line.entry_type}`} className="border-t border-hair">
                      <td className="py-2.5 pr-4 whitespace-nowrap text-t3">
                        {DATE.format(new Date(line.created_at))}
                      </td>
                      <td className="py-2.5 pr-4">{operation(line)}</td>
                      <td className="py-2.5 pr-4 text-t2">{line.project_name ?? '—'}</td>
                      <td
                        className={`py-2.5 text-right font-mono font-semibold whitespace-nowrap ${amount > 0 ? 'text-ok' : ''}`}
                      >
                        {amount > 0 ? '+' : '−'}
                        {formatCredits(Math.abs(amount))}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {ledger.data && (page > 1 || ledger.data.has_more) && (
          <div className="flex justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              disabled={page === 1}
              onClick={() => {
                setPage(page - 1)
              }}
            >
              Plus récents
            </Button>
            <Button
              variant="ghost"
              size="sm"
              disabled={!ledger.data.has_more}
              onClick={() => {
                setPage(page + 1)
              }}
            >
              Plus anciens
            </Button>
          </div>
        )}
      </section>
    </div>
  )
}
