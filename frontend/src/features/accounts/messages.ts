import type { SentInvitation } from './api'

export function emailSentMessage({ email, email_sent }: SentInvitation): string {
  return email_sent
    ? `Invitation envoyée à ${email}. Le lien est valable 7 jours.`
    : `Invitation créée pour ${email}, mais l’envoi d’e-mails n’est pas configuré : le lien est dans les logs de l’API.`
}
