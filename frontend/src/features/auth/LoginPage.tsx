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

export function LoginPage() {
  const { session } = useAuth()
  const [params] = useSearchParams()
  const next = nextPath(params)
  const form = useAuthForm((data) =>
    supabase.auth.signInWithPassword({
      email: field(data, 'email').trim(),
      password: field(data, 'password'),
    }),
  )

  if (session) return <Navigate to={next} replace />

  return (
    <AuthLayout title="Connexion">
      <GoogleButton next={next} onError={form.showError} />
      <form onSubmit={form.onSubmit} className="flex flex-col gap-4">
        {form.error && <Notice tone="error">{form.error}</Notice>}
        <Field label="E-mail" name="email" type="email" autoComplete="email" required />
        <Field
          label="Mot de passe"
          name="password"
          type="password"
          autoComplete="current-password"
          required
        />
        <Link to="/mot-de-passe-oublie" className="self-end text-sm text-ink-2 hover:text-ink">
          Mot de passe oublié ?
        </Link>
        <Button type="submit" className="h-11" disabled={form.pending}>
          {form.pending ? 'Connexion…' : 'Se connecter'}
        </Button>
      </form>
      <p className="text-center text-sm text-ink-2">
        Pas encore de compte ?{' '}
        <Link to={withNext('/inscription', next)} className="font-semibold text-accent">
          S’inscrire
        </Link>
      </p>
    </AuthLayout>
  )
}
