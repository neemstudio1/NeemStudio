import { Button } from '@/components/ui/Button'
import { Notice } from '@/components/ui/Notice'

import { useInvitations, useResendInvitation, useRevokeInvitation } from './api'
import { emailSentMessage } from './messages'
import { roleLabel } from './roles'

const DATE = new Intl.DateTimeFormat('fr', { day: 'numeric', month: 'long' })

export function PendingInvitations({ workspaceId }: { workspaceId: string }) {
  const { data: invitations, error, dataUpdatedAt } = useInvitations(workspaceId, true)
  const resend = useResendInvitation(workspaceId)
  const revoke = useRevokeInvitation(workspaceId)
  const failure = error ?? resend.error ?? revoke.error
  const busy = resend.isPending || revoke.isPending

  if (!failure && !resend.data && !invitations?.length) return null

  return (
    <section aria-labelledby="invitations-title" className="flex flex-col gap-3">
      <h2 id="invitations-title" className="text-sm font-medium text-t2">
        Invitations en attente
      </h2>
      {failure && <Notice tone="error">{failure.message}</Notice>}
      {!failure && resend.data && <Notice tone="success">{emailSentMessage(resend.data)}</Notice>}
      <ul className="divide-y divide-hair rounded-card border border-(--card-line) bg-panel">
        {invitations?.map(({ id, email, role, expires_at }) => {
          const expires = new Date(expires_at)
          const expired = expires.getTime() <= dataUpdatedAt
          return (
            <li key={id} className="flex flex-wrap items-center gap-3 p-4">
              <div className="min-w-40 flex-1">
                <p className="truncate font-medium">{email}</p>
                <p className="text-sm text-t2">
                  {roleLabel(role)} ·{' '}
                  {expired ? (
                    <span className="text-red-400">expirée</span>
                  ) : (
                    `expire le ${DATE.format(expires)}`
                  )}
                </p>
              </div>
              <Button
                variant="ghost"
                disabled={busy}
                aria-label={`Renvoyer l’invitation à ${email}`}
                onClick={() => {
                  revoke.reset()
                  resend.mutate(id)
                }}
              >
                Renvoyer
              </Button>
              <Button
                variant="danger"
                className="px-3"
                disabled={busy}
                aria-label={`Annuler l’invitation de ${email}`}
                onClick={() => {
                  resend.reset()
                  revoke.mutate(id)
                }}
              >
                Annuler
              </Button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
