import { Link, useNavigate } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Notice } from '@/components/ui/Notice'
import { supabase } from '@/lib/supabase'

import { AuthLayout } from './AuthLayout'
import { useAuth } from './useAuth'
import { field, useAuthForm } from './useAuthForm'

/** Ouverte par le lien reçu par e-mail, qui crée une session temporaire. */
export function ResetPasswordPage() {
  const { session } = useAuth()
  const navigate = useNavigate()
  const form = useAuthForm(async (data) => {
    const result = await supabase.auth.updateUser({ password: field(data, 'password') })
    if (!result.error) await navigate('/', { replace: true })
    return result
  })

  return (
    <AuthLayout title="Nouveau mot de passe">
      {session === null && (
        <>
          <Notice tone="error">Ce lien a expiré ou a déjà été utilisé.</Notice>
          <Link to="/mot-de-passe-oublie" className="text-center text-sm font-semibold text-accent">
            Demander un nouveau lien
          </Link>
        </>
      )}
      {session && (
        <form onSubmit={form.onSubmit} className="flex flex-col gap-4">
          {form.error && <Notice tone="error">{form.error}</Notice>}
          <Field
            label="Nouveau mot de passe"
            name="password"
            type="password"
            autoComplete="new-password"
            minLength={8}
            hint="8 caractères minimum."
            required
          />
          <Button type="submit" className="h-11" disabled={form.pending}>
            Enregistrer
          </Button>
        </form>
      )}
    </AuthLayout>
  )
}
