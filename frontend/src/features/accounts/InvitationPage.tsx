import { Link, useNavigate, useParams } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { Notice } from '@/components/ui/Notice'
import { AuthLayout } from '@/features/auth/AuthLayout'
import { useAuth } from '@/features/auth/useAuth'
import { ApiError } from '@/lib/api/client'

import { useAcceptInvitation, useInvitationPreview } from './api'
import { roleLabel } from './roles'

export function InvitationPage() {
  const { token = '' } = useParams()
  const { session, signOut } = useAuth()
  const navigate = useNavigate()
  const preview = useInvitationPreview(token)
  const accept = useAcceptInvitation(token)
  const error = accept.error ?? preview.error
  const wrongAccount = error instanceof ApiError && error.code === 'invitation_other_email'

  return (
    <AuthLayout title="Invitation">
      {error && <Notice tone="error">{error.message}</Notice>}
      {preview.isPending && <p className="text-sm text-ink-2">Chargement…</p>}
      {preview.data && !accept.error && (
        <>
          <p className="text-ink-2">
            {preview.data.inviter_name ?? 'Un administrateur'} vous invite à rejoindre l’espace{' '}
            <strong className="text-ink">{preview.data.workspace_name}</strong> avec le rôle{' '}
            <strong className="text-ink">{roleLabel(preview.data.role)}</strong>.
          </p>
          <Button
            className="h-11"
            disabled={accept.isPending || accept.isSuccess}
            onClick={() => {
              accept.mutate(undefined, {
                onSuccess: () => void navigate('/', { replace: true }),
              })
            }}
          >
            Rejoindre l’espace
          </Button>
        </>
      )}
      {wrongAccount && (
        // Après la déconnexion, la page de connexion ramène à cette invitation.
        <Button variant="secondary" className="h-11" onClick={() => void signOut()}>
          Changer de compte
        </Button>
      )}
      <p className="text-center text-sm text-ink-2">
        Connecté avec {session?.user.email} ·{' '}
        <Link to="/" className="font-semibold text-ink">
          Accueil
        </Link>
      </p>
    </AuthLayout>
  )
}
