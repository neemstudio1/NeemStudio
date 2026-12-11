import { useState } from 'react'
import { Link } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Notice } from '@/components/ui/Notice'
import { supabase } from '@/lib/supabase'

import { AuthLayout } from './AuthLayout'
import { field, useAuthForm } from './useAuthForm'

export function ForgotPasswordPage() {
  const [sent, setSent] = useState(false)
  const form = useAuthForm(async (data) => {
    const result = await supabase.auth.resetPasswordForEmail(field(data, 'email').trim(), {
      redirectTo: `${window.location.origin}/nouveau-mot-de-passe`,
    })
    if (!result.error) setSent(true)
    return result
  })

  return (
    <AuthLayout title="Mot de passe oublié">
      {sent ? (
        <Notice tone="success">
          Si un compte existe avec cette adresse, un lien de réinitialisation vient d’être envoyé.
        </Notice>
      ) : (
        <form onSubmit={form.onSubmit} className="flex flex-col gap-4">
          {form.error && <Notice tone="error">{form.error}</Notice>}
          <Field label="E-mail" name="email" type="email" autoComplete="email" required />
          <Button type="submit" className="h-11" disabled={form.pending}>
            Recevoir un lien
          </Button>
        </form>
      )}
      <Link to="/connexion" className="text-center text-sm text-ink-2 hover:text-ink">
        Retour à la connexion
      </Link>
    </AuthLayout>
  )
}
