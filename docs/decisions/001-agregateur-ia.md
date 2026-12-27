# 001 : agrégateurs d'IA

- **Date** : 20 décembre 2026
- **Statut** : accepté. Depuis le 27 décembre 2026 : **fal.ai** pour les images et les vidéos,
  Gemini en direct pour les textes, ElevenLabs en direct pour les voix

## Décision

**Aucun agrégateur n'est imposé, ni écrit dans le code.** La passerelle accepte n'importe lequel, et
plusieurs à la fois : un pour les vidéos, un autre pour les images, un troisième pour les textes.

Un agrégateur est décrit par un fichier
`backend/app/modules/ai_gateway/aggregators/<nom>.yaml` : adresses, authentification, paramètres de
chaque modèle, endroit où lire le résultat, le coût et les erreurs.

## Brancher un agrégateur

1. Copier `aggregators/_modele.yaml` (commenté) en `<nom>.yaml` et l'adapter avec la documentation
   de l'agrégateur.
2. Mettre sa clé dans `backend/.env` : `AI_KEYS__<NOM>=…`
3. Relier nos modèles dans `catalog/data/models.yaml` : `provider_ref: "<nom>:<modèle>"`, puis
   relancer `scripts/seed_catalog.py`.
4. Essayer : `uv run python scripts/try_provider.py --mode real …` (payant).

Changer d'agrégateur pour un modèle revient à changer son `provider_ref`. `ai_models.provider` reste
la marque affichée au client.

## Ce qu'un fichier sait décrire

- Génération en file d'attente (dépôt, suivi, résultat) ou réponse immédiate.
- Images envoyées par adresse ou dans la demande ; fichiers reçus par adresse ou dans la réponse.
- Erreurs signalées par le code HTTP ou dans une réponse 200.
- Coût annoncé par l'agrégateur, sinon calculé avec son tarif public.
- Textes : réponse JSON garantie par l'agrégateur, sinon demandée dans la consigne et contrôlée.

Une API impossible à décrire ainsi (signature particulière, envoi de fichiers en plusieurs parties)
demande une petite classe Python, déclarée dans `adapters`. Les webhooks signés en
HMAC-SHA256 se décrivent dans la section `webhook` ; sans elle, l'agrégateur est interrogé toutes
les 10 s.

## Pour choisir

À vérifier chez un candidat : modèles du catalogue proposés, prix, générations simultanées,
coût réel par demande, durée de conservation des fichiers, webhooks signés.

## Comparaison, pour information

| | fal.ai | Replicate | kie.ai |
|---|---|---|---|
| Modèles du catalogue | 13 sur 13 | Introuvables aux adresses essayées : Wan 3.0, MAGI-2, Eleven v4 | Introuvables dans la documentation : Seedance 2.5 (cité sur leur site), MAGI-2, FLUX 3 (seule la version Klein y est), MiniMax Speech, Seed Speech |
| Prix | Tarif public par modèle | Tarif public par modèle | Souvent annoncé moins cher (Nano Banana 2 : 0,04 $ contre 0,08 $ chez fal) |
| Webhook | Oui, signé (ED25519) | Oui, signé | Oui, vérifiable |
| Limites | 2 générations simultanées au départ, jusqu'à 40 selon les achats ; le surplus attend en file, sans être perdu | 600 créations par minute ; beaucoup moins quand le solde est bas | 20 créations par 10 s ; le surplus est refusé |
| Coût réel par demande | Oui : unités facturées x tarif de notre compte | Non étudié | Crédits consommés |
| Fiabilité annoncée | Relance automatique ; erreurs serveur non facturées | Non étudiée | Reconnaît des instabilités occasionnelles |

**Soul 2.0**, cité dans la tâche, n'est ni dans notre catalogue ni trouvé chez fal.ai.

## Ordre de grandeur des coûts

> Tableau d'époque, gardé pour mémoire. Les modèles retenus et leurs prix à jour sont dans
> `catalog/data/models.yaml` : le prix client se calcule maintenant à partir de notre coût.

Prix publics relevés chez fal.ai le 20 décembre 2026, en 720p (1080p pour MAGI-2) et sans son. Ils
changent souvent, et d'un agrégateur à l'autre.

| Modèle | Identifiant chez fal.ai | Coût pour nous | Prix client |
|---|---|---|---|
| Nano Banana 2 | `fal-ai/nano-banana-2` | 0,08 $ par image | 1,5 crédit |
| GPT Image 2 | `openai/gpt-image-2` | selon les jetons, qualité moyenne | 4 crédits |
| Seedream 5 | `bytedance/seedream/v5/pro/text-to-image` | 0,0675 $ par image (provisoire) | 2 crédits |
| Kling Image 4 | `kling/v4/text-to-image` | 0,063 $ par image | 2 crédits |
| FLUX 3 | `blackforestlabs/flux-3/text-to-image` | 0,048 $ par image | 3 crédits |
| Seedance 2.5 | `bytedance/seedance-2.5/image-to-video` | **2,37 $ les 5 s** | 6 crédits |
| Kling 3.0 | `fal-ai/kling-video/v3/standard/image-to-video` | 0,42 $ les 5 s | 8 crédits |
| Wan 3.0 | `alibaba/wan-3.0/image-to-video` | 0,50 $ les 5 s | 4 crédits |
| MAGI-2 | `sand-ai/magi-2/image-to-video` | 0,50 $ les 5 s | 2,5 crédits |
| Veo 3 | `fal-ai/veo3/image-to-video` | 1,00 $ les 5 s | 12 crédits |
| Eleven v4 | `elevenlabs/tts/eleven-v4` | 0,08 $ les 1 000 caractères | 3 crédits |
| MiniMax Speech HD | `fal-ai/minimax/speech-2.8-hd` | 0,10 $ les 1 000 caractères | 2 crédits |
| Seed Speech | `fal-ai/bytedance/seed-speech/tts/v2` | 0,03 $ les 1 000 caractères | 1,5 crédit |

Autres points à surveiller :

- **Veo 3** : un article de blog annonce le retrait de Veo chez fal.ai au 17 novembre 2026. Le
  catalogue officiel le donnait encore actif le 20 décembre.
- **Seed Speech** : le français fait partie des langues annoncées, les voix restent à écouter (J19).

## Sources

[Catalogue fal.ai](https://fal.ai/models) ·
[limites fal.ai](https://fal.ai/docs/documentation/model-apis/concurrency-limits) ·
[facturation fal.ai](https://fal.ai/docs/documentation/model-apis/billing) ·
[limites Replicate](https://replicate.com/docs/topics/predictions/rate-limits) ·
[documentation kie.ai](https://docs.kie.ai/) ·
[prix kie.ai](https://kie.ai/pricing)
