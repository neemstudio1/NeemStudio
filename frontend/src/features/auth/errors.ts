import { isAuthError } from '@supabase/supabase-js'

const MESSAGES: Record<string, string> = {
  invalid_credentials: 'E-mail ou mot de passe incorrect.',
  email_not_confirmed: 'Confirmez d’abord votre adresse avec le lien reçu par e-mail.',
  user_already_exists: 'Un compte existe déjà avec cette adresse. Connectez-vous.',
  email_exists: 'Un compte existe déjà avec cette adresse. Connectez-vous.',
  weak_password: 'Mot de passe trop faible. Choisissez-en un plus long ou plus varié.',
  same_password: 'Choisissez un mot de passe différent de l’ancien.',
  email_address_invalid: 'Cette adresse e-mail n’est pas valide.',
  validation_failed: 'Vérifiez l’adresse e-mail et le mot de passe.',
  signup_disabled: 'Les inscriptions sont fermées pour le moment.',
  user_banned: 'Ce compte est suspendu.',
  over_email_send_rate_limit: 'Trop d’e-mails envoyés. Réessayez dans quelques minutes.',
  over_request_rate_limit: 'Trop de tentatives. Réessayez dans quelques minutes.',
}

export function authErrorMessage(error: unknown): string {
  if (isAuthError(error)) {
    const message = error.code ? MESSAGES[error.code] : undefined
    if (message) return message
    if (error.name === 'AuthRetryableFetchError')
      return 'Connexion impossible. Vérifiez votre accès à Internet.'
  }
  return 'Une erreur est survenue. Réessayez.'
}
