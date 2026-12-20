# 001 : agrégateur d'IA et modèle de texte

- **Date** : 20 décembre 2026
- **Statut** : proposé ; essai réel avec nos clés à faire

## Décision

- **Images, vidéos et voix : fal.ai.** C'est le seul des trois à proposer les 13 modèles du catalogue.
- **Textes : Claude (Anthropic)**, modèle `claude-opus-5-5`, réglable par `ANTHROPIC_MODEL`.

## Comparaison des agrégateurs

| | fal.ai | Replicate | kie.ai |
|---|---|---|---|
| Modèles du catalogue | 13 sur 13 | Introuvables aux adresses essayées : Wan 3.0, MAGI-2, Eleven v4 | Introuvables dans la documentation : Seedance 2.5 (cité sur leur site), MAGI-2, FLUX 3 (seule la version Klein y est), MiniMax Speech, Seed Speech |
| Prix | Tarif public par modèle | Tarif public par modèle | Souvent annoncé moins cher (Nano Banana 2 : 0,04 $ contre 0,08 $ chez fal) |
| Webhook | Oui, signé (ED25519) | Oui, signé | Oui, vérifiable |
| Limites | 2 générations simultanées au départ, jusqu'à 40 selon les achats ; le surplus attend en file, sans être perdu | 600 créations par minute ; beaucoup moins quand le solde est bas | 20 créations par 10 s ; le surplus est refusé |
| Coût réel par demande | Oui : unités facturées x tarif de notre compte | Non étudié | Crédits consommés |
| Fiabilité annoncée | Relance automatique ; erreurs serveur non facturées | Non étudiée | Reconnaît des instabilités occasionnelles |

Le prix de kie.ai est attractif, mais il manque des modèles et le service est moins prévisible. La
passerelle permet de l'ajouter plus tard pour certains modèles, sans toucher aux Studios.

**Soul 2.0**, cité dans la tâche, n'est pas dans notre catalogue et n'a pas été trouvé chez fal.ai.

## Modèles retenus et coût réel

Prix publics de fal.ai relevés le 20 décembre 2026, aux réglages de la passerelle : 720p (1080p
pour MAGI-2) et sans son. Ils changent souvent.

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

**À revoir avant J11 (débit des crédits) : les prix clients ne suivent pas nos coûts.** Seedance 2.5
nous coûte plus de 5 fois Kling 3.0, mais se vend moins cher (6 crédits contre 8).

Autres points à surveiller :

- **Veo 3** : un article de blog annonce le retrait de Veo chez fal.ai au 17 novembre 2026. Le
  catalogue officiel le donnait encore actif le 20 décembre.
- **Seed Speech** : le français fait partie des langues annoncées, les voix restent à écouter (J19).

## Pourquoi Claude pour les textes

- Réponses JSON contraintes par un schéma, ce que demandent les scripts et storyboards.
- Coût par appel calculable : 4 $ par million de jetons lus, 20 $ par million de jetons écrits.
- La qualité n'a pas été comparée à celle d'OpenAI sur nos textes. L'interface `LLMProvider` permet
  d'ajouter OpenAI sans modifier les Studios.

Le paramètre `temperature` de l'interface est ignoré : les modèles Claude actuels le refusent. Si un
filtre de sécurité refuse une demande, l'API d'Anthropic la relance seule sur un autre modèle Claude
(option `fallbacks`, en bêta).

## Conséquences

- `ai_models.provider_ref` contient `fal:<identifiant>`. Le préfixe choisit l'adaptateur ;
  `ai_models.provider` reste la marque affichée au client.
- fal.ai garde un résultat une heure au plus et les fichiers 7 jours (notre réglage) : ils sont
  copiés dans notre stockage dès la fin.
- La vérification du webhook est prête, mais sa route arrive avec la table `jobs` (J10). D'ici là, la
  passerelle interroge fal.ai.

## Sources

[Catalogue fal.ai](https://fal.ai/models) ·
[limites fal.ai](https://fal.ai/docs/documentation/model-apis/concurrency-limits) ·
[facturation fal.ai](https://fal.ai/docs/documentation/model-apis/billing) ·
[limites Replicate](https://replicate.com/docs/topics/predictions/rate-limits) ·
[documentation kie.ai](https://docs.kie.ai/) ·
[prix kie.ai](https://kie.ai/pricing)
