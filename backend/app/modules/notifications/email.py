"""E-mails transactionnels, envoyés par l'API Brevo."""

from dataclasses import dataclass
from html import escape

import httpx
import structlog

from app.core.config import get_settings
from app.core.errors import AppError

logger = structlog.get_logger("app.email")

BREVO_URL = "https://api.brevo.com/v3/smtp/email"


@dataclass(frozen=True, slots=True)
class Email:
    to: str
    subject: str
    html: str
    text: str


async def send_email(email: Email) -> bool:
    """Envoie l'e-mail. Renvoie False si l'envoi n'est pas configuré (poste de développement)."""
    settings = get_settings()
    api_key = settings.KEY_API_BREVO.get_secret_value()
    if not api_key or not settings.EMAIL_FROM:
        if settings.ENV in ("local", "test"):
            # Permet de suivre le lien sans compte Brevo ; jamais hors développement.
            logger.warning("email_not_configured", to=email.to, text=email.text)
            return False
        raise AppError("email_unavailable", "L'envoi d'e-mails n'est pas configuré.", 503)

    payload = {
        "sender": {"name": settings.EMAIL_FROM_NAME, "email": settings.EMAIL_FROM},
        "to": [{"email": email.to}],
        "subject": email.subject,
        "htmlContent": email.html,
        "textContent": email.text,
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(BREVO_URL, json=payload, headers={"api-key": api_key})
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        logger.error(
            "email_rejected", status=exc.response.status_code, body=exc.response.text[:300]
        )
        raise AppError("email_failed", "L'e-mail n'a pas pu être envoyé. Réessayez.", 502) from exc
    except httpx.HTTPError as exc:
        logger.error("email_failed", error=repr(exc))
        raise AppError("email_failed", "L'e-mail n'a pas pu être envoyé. Réessayez.", 502) from exc
    return True


def invitation_email(
    *, to: str, workspace: str, inviter: str, role: str, url: str, days: int
) -> Email:
    """Invitation à rejoindre un espace. Les noms, saisis par les utilisateurs, sont échappés."""
    html = f"""\
<!doctype html>
<html lang="fr">
<body style="margin:0;padding:32px 16px;background:#f4f4f6;font-family:Arial,sans-serif;color:#121216">
  <table role="presentation" align="center" width="100%" style="max-width:520px;background:#ffffff;border-radius:16px">
    <tr><td style="padding:32px">
      <p style="margin:0 0 24px;font-weight:bold">NEEM STUDIO</p>
      <h1 style="margin:0 0 16px;font-size:22px">Rejoignez l’espace {escape(workspace)}</h1>
      <p style="margin:0 0 24px;line-height:1.5">{escape(inviter)} vous invite à rejoindre l’espace
        <strong>{escape(workspace)}</strong> avec le rôle <strong>{escape(role)}</strong>.</p>
      <p style="margin:0 0 24px"><a href="{escape(url)}" style="display:inline-block;padding:12px 28px;background:#ffc531;color:#1a1300;border-radius:999px;text-decoration:none;font-weight:bold">Rejoindre</a></p>
      <p style="margin:0;font-size:13px;line-height:1.5;color:#55555f">Ce lien est valable {days} jours et ne fonctionne
        qu’avec l’adresse {escape(to)}. Si vous n’attendiez pas cette invitation, ignorez cet e-mail.</p>
    </td></tr>
  </table>
</body>
</html>
"""  # noqa: E501
    text = (
        f"{inviter} vous invite à rejoindre l'espace « {workspace} » sur NEEM STUDIO "
        f"avec le rôle {role}.\n\nRejoindre : {url}\n\n"
        f"Ce lien est valable {days} jours et ne fonctionne qu'avec l'adresse {to}."
    )
    return Email(to=to, subject=f"Rejoignez « {workspace} » sur NEEM STUDIO", html=html, text=text)
