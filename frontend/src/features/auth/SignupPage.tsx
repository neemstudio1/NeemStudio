import { useState } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Notice } from '@/components/ui/Notice'
import { supabase } from '@/lib/supabase'

import { AuthLayout } from './AuthLayout'
import { GoogleButton } from './GoogleButton'
import { nextPath, withNext } from './redirect'
import { useAuth } from './useAuth'
import { field, useAuthForm } from './useAuthForm'

export function SignupPage() {
  const { session } = useAuth()
  const [params] = useSearchParams()
  const next = nextPath(params)
  const [sentTo, setSentTo] = useState<string | null>(null)
  const form = useAuthForm(async (data) => {
    const email = field(data, 'email').trim()
    const result = await supabase.auth.signUp({
      email,
      password: field(data, 'password'),
      options: {
        data: { full_name: field(data, 'name').trim() },
        emailRedirectTo: window.location.origin + next,
      },
    })
    if (!result.error && !result.data.session) setSentTo(email)
    return result
  })

  if (session) return <Navigate to={next} replace />

  const loginLink = (
    <Link to={withNext('/connexion', next)} className="font-semibold text-accent">
      Se connecter
    </Link>
  )

  if (sentTo) {
    return (
      <AuthLayout title="Vérifiez vos e-mails">
        <Notice tone="success">
          Si {sentTo} n’a pas encore de compte, un lien de confirmation vient d’y être envoyé.
        </Notice>
        <p className="text-sm text-ink-2">
          Rien reçu ? Regardez dans les indésirables. Si vous avez déjà un compte : {loginLink}
        </p>
      </AuthLayout>
    )
  }

  return (
    <AuthLayout title="Créer un compte">
      <GoogleButton next={next} onError={form.showError} />
      <form onSubmit={form.onSubmit} className="flex flex-col gap-4">
        {form.error && <Notice tone="error">{form.error}</Notice>}
        <Field label="Nom" name="name" autoComplete="name" maxLength={120} required />
        <Field label="E-mail" name="email" type="email" autoComplete="email" required />
        <Field
          label="Mot de passe"
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={8}
          hint="8 caractères minimum."
          required
        />
        <Button type="submit" className="h-11" disabled={form.pending}>
          {form.pending ? 'Création…' : 'Créer mon compte'}
        </Button>
      </form>
      <p className="text-center text-sm text-ink-2">Déjà un compte ? {loginLink}</p>
    </AuthLayout>
  )
}
