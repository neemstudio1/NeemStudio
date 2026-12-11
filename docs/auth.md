# Authentification — Supabase

Supabase gère les comptes et signe les jetons ; l'API vérifie ces jetons avec les clés publiques du projet (JWKS, gardées 1 h) et ne voit jamais de mot de passe.

1. Le navigateur se connecte auprès de Supabase (`src/lib/supabase.ts`) et reçoit un jeton.
2. `apiFetch` l'ajoute à chaque appel : `Authorization: Bearer <jeton>`.
3. L'API vérifie signature, expiration, audience et émetteur (`app/core/security.py`), sinon 401.
4. Au premier appel, elle crée la ligne `users` et l'espace personnel « Mon espace ».

Dans un router :

```python
from app.modules.accounts.dependencies import Account      # ligne users, créée au besoin
from app.core.security import AuthenticatedUser            # jeton seul, sans accès à la base
```

Le nom et la photo du jeton (`user_metadata`) sont modifiables par l'utilisateur : affichage uniquement, jamais pour décider d'un droit.

## Réglages du projet Supabase

| Où | Réglage |
|---|---|
| Authentication › URL Configuration | Site URL : `http://localhost:5173` · Redirect URLs : `http://localhost:5173/**` (et le domaine de production) |
| Authentication › Sign In / Providers | Email activé avec *Confirm email* ; Google activé |
| Google Cloud Console › Identifiants OAuth | URI de redirection : `https://<ref>.supabase.co/auth/v1/callback` |
| Authentication › Emails › SMTP Settings | Brevo : `smtp-relay.brevo.com`, port 587, identifiant SMTP Brevo, mot de passe = `KEY_SMTP_BREVO`, expéditeur validé dans Brevo |

Sans l'entrée *Redirect URLs*, Google et les liens reçus par e-mail ramènent toujours à l'accueil au lieu de la page demandée.

## Modèles d'e-mails (Authentication › Emails › Templates)

**Confirm signup** — objet : `Confirmez votre adresse e-mail`

```html
<h2>Bienvenue sur NEEM STUDIO</h2>
<p>Confirmez votre adresse pour activer votre compte.</p>
<p><a href="{{ .ConfirmationURL }}">Confirmer mon adresse</a></p>
<p>Si vous n'avez pas créé de compte, ignorez cet e-mail.</p>
```

**Reset password** — objet : `Réinitialisez votre mot de passe`

```html
<h2>Mot de passe oublié</h2>
<p>Choisissez un nouveau mot de passe pour votre compte NEEM STUDIO.</p>
<p><a href="{{ .ConfirmationURL }}">Choisir un nouveau mot de passe</a></p>
<p>Si vous n'êtes pas à l'origine de cette demande, ignorez cet e-mail.</p>
```
