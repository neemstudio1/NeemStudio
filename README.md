# NEEM STUDIO

Plateforme de création publicitaire par IA (Meta Ads, TikTok & Reels, Studios vidéo, Creative Lab).

| Couche | Technologies |
|---|---|
| API | Python 3.12 · FastAPI · SQLAlchemy 2 (async) · Alembic · Celery · structlog |
| Web | React 18 · TypeScript strict · Vite · TanStack Query · Zustand · Tailwind CSS |
| Données | PostgreSQL 16 · Redis 7 |

## Démarrage rapide

**Prérequis** : [Docker Desktop](https://www.docker.com/products/docker-desktop/) (ou Docker Engine + Compose ≥ 2.24) et git.

```bash
git clone <url-du-depot> neem-studio && cd neem-studio
cp backend/.env.example backend/.env && cp frontend/.env.example frontend/.env
docker compose -f infra/docker-compose.yml up --build
```

Renseigner les valeurs du projet Supabase dans les deux fichiers `.env` avant la dernière commande (voir [docs/auth.md](docs/auth.md)). Les vraies clés ne vont **jamais** dans `.env.example`, suivi par git.

Puis ouvrir :

| Adresse | Contenu |
|---|---|
| http://localhost:5173 | Application web (connexion, puis accueil avec « API OK ») |
| http://localhost:8000/api/health | Santé de l’API |
| http://localhost:8000/api/docs | Documentation OpenAPI interactive |

Les 5 services démarrent : `api`, `worker` (Celery), `web` (Vite), `postgres`, `redis`. Les migrations en attente sont appliquées au démarrage de l’API. Le code est monté en volume : toute modification du backend ou du frontend est rechargée automatiquement. Les données PostgreSQL et Redis sont conservées dans des volumes Docker (`docker compose -f infra/docker-compose.yml down -v` pour repartir de zéro).

Pour faire tourner l’API et le worker sur la base Supabase de `backend/.env` plutôt que sur le
Postgres du conteneur : `docker compose -f infra/docker-compose.yml -f infra/docker-compose.supabase.yml up`.
Attention : l’API applique alors les migrations en attente **sur Supabase**.

## Développer sans Docker (optionnel)

Prérequis : [uv](https://docs.astral.sh/uv/) et Node.js ≥ 22. PostgreSQL et Redis peuvent rester dans Docker :
`docker compose -f infra/docker-compose.yml up postgres redis`.

```bash
# API — http://localhost:8000
cd backend
uv sync
uv run uvicorn app.main:app --reload --timeout-graceful-shutdown 5

# Worker (tâches de fond ; Redis nécessaire). Sous Windows, ajouter --pool=threads
uv run celery -A app.workers.celery_app worker --loglevel=info

# Web — http://localhost:5173 (le proxy Vite redirige /api vers localhost:8000)
cd frontend
npm install
npm run dev
```

## Base de données et migrations

Conventions à respecter : **[docs/database.md](docs/database.md)**.

Commandes à lancer depuis `backend/` (avec Docker : préfixer par `docker compose -f infra/docker-compose.yml exec api`) :

```bash
# 1. Créer une migration après avoir modifié app/modules/<module>/models.py
#    (numéro suivant : regarder alembic/versions/)
uv run alembic revision --autogenerate --rev-id 0002 -m "<module>"
#    → relire et corriger alembic/versions/0002_<module>.py (voir docs/database.md, règle 6)

# 2. Appliquer les migrations
uv run alembic upgrade head

# 3. Revenir en arrière
uv run alembic downgrade -1      # annule la dernière migration
uv run alembic downgrade base    # supprime toutes les tables

# Où en est la base ? Les modèles et la base sont-ils alignés ?
uv run alembic current
uv run alembic check
```

Les tests utilisent une base séparée (`TEST_DATABASE_URL`, par défaut `neem_test`, créée automatiquement) qu’ils vident et remigrent à chaque lancement. Sans PostgreSQL disponible, les tests de base de données sont ignorés ; en CI, ils sont obligatoires.

## Vérifications (identiques à la CI)

```bash
# backend/
uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest

# frontend/
npm run lint && npm run format:check && npm run typecheck && npm test && npm run build
```

Corriger le formatage automatiquement : `uv run ruff format .` et `npm run format`.

## Organisation du dépôt

```
backend/
  app/
    main.py            création de l’app FastAPI, montage des routers sous /api
    core/              config, db, security, logging, errors
    modules/<module>/  models.py · schemas.py · service.py · router.py · tasks.py
    workers/           application Celery
  alembic/             migrations
  tests/
frontend/
  src/
    app/               routeur, providers, pages de premier niveau
    features/<module>/ composants, hooks et appels API d’un module
    components/ui/     composants d’interface partagés
    lib/api/           client HTTP
    styles/
infra/docker-compose.yml
.github/workflows/ci.yml
```

**Règle d’or** : un service de la plateforme = un module dans `backend/app/modules/` **et** un dossier dans `frontend/src/features/`, avec le même nom.

### Ajouter un module

1. Backend : créer `backend/app/modules/<module>/` (`router.py`, `schemas.py`, `service.py`, puis `models.py`, et `handlers.py` pour une opération longue) et monter le router dans `app/main.py`.
2. Modèles : dans `models.py`, hériter de `Base` (+ `UUIDPrimaryKey`, `Timestamps`) depuis `app.core.db`. Alembic les détecte tout seul. Créer la migration (voir « Base de données et migrations »).
3. Tâches Celery courtes, sans suivi (miniature, nettoyage) : `tasks.py`, et déclarer `app.modules.<module>.tasks` dans `TASK_MODULES` (`app/workers/celery_app.py`).
4. Frontend : créer `frontend/src/features/<module>/` et brancher ses pages dans `src/app/App.tsx`.

### Espaces et droits (obligatoire dans chaque module)

Le frontend envoie l’espace actif dans `X-Workspace-Id`. Toute route qui touche aux données d’un client suit ce modèle :

```python
from app.modules.accounts.context import WorkspaceContext, require_permission, scoped

@router.get("/projects")
async def list_projects(
    ctx: Annotated[WorkspaceContext, Depends(require_permission("projects:read"))],
    db: DbSession,
) -> list[ProjectOut]:
    rows = await db.scalars(scoped(select(Project), ctx))   # WHERE workspace_id = <espace actif>
```

- `require_permission(...)` répond 403 si l’utilisateur n’est pas membre de l’espace ou si son rôle ne suffit pas. La matrice des droits est dans `app/modules/accounts/permissions.py`, et nulle part ailleurs.
- **Propriétaire** (`owner`) : le créateur de l’espace. Il a tous les droits, dont la facturation et la suppression de l’espace ; il ne peut ni partir, ni être retiré, ni transmettre son rôle. Supprimer son compte (`DELETE /api/me`) supprime aussi ses espaces, fichiers compris (`accounts/deletion.py`). Un espace personnel ne se supprime qu’avec le compte.
- `scoped(query, ctx)` est **obligatoire** sur chaque `select`, `update` et `delete`. Il filtre les modèles sélectionnés ; un modèle seulement joint (`join`) doit l’être sur `workspace_id` ou sur une clé de l’espace. À la création, écrire `workspace_id=ctx.workspace.id`, jamais une valeur reçue du client.
- Frontend : les clés TanStack Query des données d’un espace passent par `workspaceKey(workspaceId, …)`, pour que changer d’espace change les données affichées.

### Interface : design system

Référence visuelle : le prototype V19 (thèmes Nuit et Jour, accent jaune & violet).

- **Jetons** : `frontend/src/styles/tokens.css` (couleurs, verre, thèmes). Ils sont branchés
  sur Tailwind dans `styles/index.css` (Tailwind 4 se configure en CSS, sans `tailwind.config.js`) :
  `bg-s1`…`bg-s4`, `bg-panel`, `text-t1`…`text-t3`, `border-line`/`border-hair`, `bg-acc`
  (action), `bg-sec` (violet), `bg-mark` (sélection, progression, focus : jaune la nuit, violet
  le jour), `text-ok`/`warn`/`err`, `rounded-badge|control|tile|card|modal` (6/10/14/18/24 px),
  `font-mono`, `glass` (uniquement pour ce qui flotte). L’espacement Tailwind suit la grille 4 pt.
- **Jamais de couleur en dur** dans un écran : si un jeton manque, l’ajouter aux deux thèmes
  de `tokens.css`. Pas de variante `in-data-[theme=light]:` : elle ignorerait un bloc qui
  force son thème ; une variable CSS suit toujours le thème le plus proche.
- **Composants** : `frontend/src/components/ui/` (Button, IconButton, Field, Select, Toggle,
  Chip, SegmentedControl, Badge, Card, Modal, Drawer, Dropdown, Tooltip, Toast, Skeleton,
  Stepper, ProgressBar, Icon). Les icônes viennent du prototype : `<Icon name="..." />`
  (`icons.ts` est généré, ne pas l’éditer à la main).
- **Vitrine** : http://localhost:5173/design (développement uniquement, absente du build) montre
  chaque composant en Nuit et en Jour côte à côte.
- **Thème** : Nuit, Jour ou Système, mémorisé dans le navigateur (`neem-theme`) ; bouton
  soleil/lune dans la barre, choix « Système » dans le menu profil.
- **Données fictives** : toute valeur non réelle porte un badge `<Badge variant="demo">`.

### Médias et stockage

Les fichiers ne passent jamais par l’API : le navigateur les envoie directement au stockage.

1. `POST /api/media/upload-url` : l’API contrôle le type et la taille, crée le média
   (`uploading`) et renvoie une URL d’envoi signée, rangée sous
   `ws/{workspace_id}/{kind}/{aaaa}/{mm}/{uuid}.{ext}`.
2. Le navigateur envoie le fichier (`PUT`) à cette URL.
3. `POST /api/media/{id}/complete` : l’API relit le fichier (Pillow pour les images, PyAV —
   FFmpeg embarqué — pour les vidéos et sons), vérifie qu’il est bien ce qu’il annonce, note
   dimensions et durée, passe le média en `ready` et planifie la miniature (tâche Celery
   `media.make_thumbnail` : WebP 480 px, image à 1 s pour une vidéo). Un fichier menteur
   (un .exe renommé en .png) passe en `failed` et est effacé du stockage.
4. `GET /api/media/{id}` et `GET /api/media?ids=a,b` renvoient des URL de lecture signées 1 h.

- **Règles** : types acceptés et tailles maximales (image 15 Mo, vidéo 500 Mo, son 50 Mo) dans
  `backend/app/modules/media/rules.py`, recopiées pour le contrôle immédiat dans
  `frontend/src/features/media/rules.ts` (le serveur reste juge).
- **Stockage** : `STORAGE_BACKEND=supabase` (Supabase Storage, bucket privé `media` et bucket
  public `catalog`) ou `s3` (Cloudflare R2 ou tout S3) ; voir `backend/.env.example`.
- **Fichiers générés** (IA) : `save_generated_media()` du module `media` les range au même
  endroit, avec la même vérification.
- **Sans Redis en local** : `CELERY_TASK_ALWAYS_EAGER=true` fait les miniatures sur place.
- **Interface** : `<MediaDropzone>` (glisser-déposer, 3 envois en parallèle, progression),
  `useMedia(ids)` (renouvelle les URL 5 min avant expiration), `<MediaImage>` et
  `<MediaVideo>` (chargement différé, squelette). L’option « Économie de données » du menu
  profil affiche les miniatures et ne charge une vidéo qu’à la lecture. Banc d’essai :
  http://localhost:5173/design/medias (développement uniquement).

### Passerelle IA

Tout appel à une IA passe par `backend/app/modules/ai_gateway/`. Le reste du code ne connaît que
`interfaces.py`, jamais un agrégateur. Aucun n’est imposé : chacun se branche par un fichier. Détail :
[docs/decisions/001-agregateur-ia.md](docs/decisions/001-agregateur-ia.md).

```python
from app.modules.ai_gateway.service import get_llm, get_video_provider, media_refs, save_outputs

provider = await get_video_provider(db, model_id)        # uuid du modèle dans ai_models
[image] = await media_refs(storage, [media])             # URL signée de notre image privée
job = await provider.generate(prompt, image, duration_s=5, ratio="9:16")
job = await provider.refresh(job)                        # à répéter jusqu'à job.is_done
medias = await save_outputs(db, storage, provider, job, workspace_id=ws, kind=MediaKind.VIDEO)

llm = get_llm(model.provider_ref)                        # modèle `llm` du catalogue
script = (await llm.complete(messages, schema=Script)).output   # objet Pydantic validé
```

- **`AI_PROVIDER_MODE=fake`** (par défaut, et en CI) : médias d’exemple, sans réseau ni dépense ;
  `AI_FAKE_FAIL_RATE` simule des échecs. Refusé quand `ENV=production`. **`real`** : il faut
  un agrégateur branché et sa clé dans `backend/.env` ; chaque génération est payante.
- **Brancher un agrégateur** : copier `ai_gateway/aggregators/_modele.yaml` en `<nom>.yaml` et
  l’adapter, ajouter sa clé `AI_KEYS__<NOM>`, puis relier les modèles avec
  `provider_ref: "<nom>:<modèle>"` dans `catalog/data/models.yaml`.
- **Textes (fiche produit, scripts)** : Gemini et Claude sont décrits, appelés directement
  (`aggregators/gemini.yaml`, `aggregators/anthropic.yaml`), avec `AI_KEYS__GEMINI` ou
  `AI_KEYS__ANTHROPIC` dans `backend/.env`. Gemini demande la facturation activée sur le projet
  Google (pas d’offre gratuite).
- **Images** : fal.ai (`aggregators/fal.yaml`), avec `AI_KEYS__FAL`. Les tailles demandées
  restent dans le tarif de base de chaque modèle (sous 1 mégapixel pour FLUX schnell et Klein).
- **Textes par fal.ai** : Claude, GPT et Gemini 3.8 passent par un seul service de fal.ai,
  `openrouter/router`, avec la même clé. fal.ai n’affiche pas de prix par IA de texte : elles sont à
  1 crédit, et le coût annoncé pour chaque appel est noté dans `jobs.provider_cost_usd`.
- **Choix du modèle** : chaque génération accepte `model_id`, un modèle actif du bon usage
  (`llm`, `image`, `image_edit`, `video_ref`), sinon `422 model_unavailable`. Sans `model_id` :
  celui qui porte le badge « Recommandé », sinon le moins cher (`catalog.service.pick_model`).
  L’étape retient le dernier choix dans `project_steps.data.models`. `environments`, dans
  `models.yaml`, dit où un modèle est proposé (développement, production).
- **Consignes données à l’IA (prompts)** : des fichiers Markdown du dépôt, jamais en base ni
  écrites dans le code Python : `products/prompts/product_analysis.md` (étape Produit),
  `creative/prompts/_regles.md` (règles communes des scripts) ; le prompt de script de chaque
  Studio est dans le catalogue (`studios.script_prompt`, depuis `catalog/data/studios.yaml`, puis
  `scripts/seed_catalog.py`). La 1re ligne d’un fichier porte sa version (`<!-- version: 2 -->`),
  notée avec chaque résultat. Les modifier : faire relire, puis redémarrer l’API et le worker.
- **Erreurs** : `ProviderRateLimited`, `ProviderInvalidInput`, `ProviderFailed`,
  `ProviderTimeout`. `retryable` dit si relancer a un sens ; un dépôt resté sans réponse ne
  l’est pas, pour ne pas payer deux fois.
- **Format de la vidéo** : plusieurs modèles suivent l’image de départ, sans tenir compte de
  `ratio`. Cette image doit donc déjà être au bon format.
- **Essayer** : `uv run python scripts/try_provider.py --help`.

### Tâches de fond et suivi en direct

Toute opération longue (génération, montage) est un **job** : une ligne de la table `jobs`, exécutée
par le worker et suivie en direct dans le navigateur. Le module est `backend/app/modules/jobs/`.

Pour ajouter une nature de job, créer `handlers.py` dans son module (chargé tout seul) ; modèle à
suivre : `jobs/handlers.py`. Le job se crée dans la requête avec `create_job()`.

- **Statuts** : `pending` → `running` → `succeeded`, `failed` ou `cancelled` ; un échec peut être
  relancé à la main. Ils ne changent que par `change_status()` (`service.py`).
- **Erreur passagère** (`retryable`) : 3 nouveaux essais, après 30 s, 2 min puis 5 min. Une demande
  refusée échoue tout de suite.
- **Redémarrage du worker** : tout l’état est en base. Un job interrompu est repris en une
  minute environ, et une demande déjà envoyée à l’agrégateur n’est jamais payée deux fois.
- **Montages FFmpeg** (`ffmpeg=True`) : `FFMPEG_CONCURRENCY` à la fois (2 par défaut), les autres
  attendent. `WORKER_CONCURRENCY` (8) limite l’ensemble des jobs.
- **Fin d’une génération** : annoncée par l’agrégateur sur `POST /api/webhooks/providers/{provider}`
  (signature vérifiée), sinon demandée toutes les 10 s.
- **En direct** : `GET /api/events` (SSE) ne transmet que les événements de l’espace actif.
  `useLiveEvents()`, appelé une seule fois dans `AppLayout`, met à jour le cache de `useJobs()`.
- **Interface** : `<JobRow job={job} />`. Banc d’essai : http://localhost:5173/design/taches
  (développement uniquement).

### Crédits

Chaque espace a un compte de crédits (`credit_accounts`) et un journal de ses mouvements
(`credit_ledger`). Le module est `backend/app/modules/credits/`.

- **Bienvenue** : `WELCOME_CREDITS` (50) pour l’espace personnel, une seule fois par compte. Les
  autres espaces partent de 0.
- **Lancement** : `create_job(..., credits_estimated=…)` réserve le coût, ou refuse avec
  `402 insufficient_credits` si le solde affiché ne suffit pas. `create_jobs()` lance plusieurs jobs
  ensemble : tous réservés ou aucun, et une seule ligne dans l’historique.
- **Fin** : réussi, la réservation est débitée ; échoué ou annulé, elle est rendue ; relancé, il
  réserve à nouveau. Tout passe par `change_status()` : un webhook reçu deux fois ne débite qu’une
  fois.
- **Toujours des crédits entiers** : chaque génération est arrondie au crédit supérieur, minimum 1
  (un modèle à 0 reste gratuit).
- **Prix** : `models.yaml` note ce que le fournisseur nous facture (`provider_cost_usd`). Le seed en
  tire `credit_cost` : coût × `CREDIT_MARGIN` / `CREDIT_VALUE_USD`. `estimate()` le multiplie par la
  quantité (secondes, images, appels). Les dollars ne sont jamais envoyés à l’écran.
- **Vérifier les prix de fal.ai** (ne modifie rien) :
  `uv run python -m app.scripts.check_model_prices`. Un prix a bougé : corriger `models.yaml`, puis
  relancer `scripts/seed_catalog.py`.
- **Qualité de la vidéo** : `projects.video_quality`, choisie dans les « Réglages du projet »
  jusqu’au lancement de la génération. `POST /api/projects/estimate-video` donne le prix de chaque
  qualité, avec le modèle actif le moins cher ; une qualité sans modèle actif n’est pas proposée.
- **Journal en ajout seul** : la base refuse toute modification ou suppression d’une ligne, sauf
  avec l’espace entier.
- **API** : `GET /api/credits/balance`, `GET /api/credits/ledger?page=`,
  `POST /api/credits/estimate`, `POST /api/admin/credits/grant` (administrateurs NEEM).
- **Choix du modèle à l’écran** : `useModelChoice(kind, step.data)` et `<ModelPicker choice={…} />`
  à côté du bouton, dont le texte vient de `choice.withCost('Générer')` (« Générer · 4 crédits »).
- **Interface** : pastille du solde dans la barre du haut (relue après chaque événement `job.*` ou
  `credits.updated`), `<CostEstimate items={…} />`, fenêtre « Crédits insuffisants » ouverte sur tout
  refus 402, page `/credits`. Le banc d’essai `/design/taches` lance des jobs payants.

### Produits et analyse d’un lien

La fiche d’un produit (`products`) et sa photo, une seule (`media.product_id` + `media.product_slot` : `photo_1`).
La place `sheet` est sa fiche de neuf vues (étape Références). Le module est `backend/app/modules/products/`. Un projet présente un produit
(`projects.product_id`) ; marché, langue, audience, offre et objectif sont rangés dans le projet.

- **Analyse** : `POST /api/products/{id}/analyze` crée le job `product.analyze` (au prix du
  modèle de texte choisi ; coût réel noté sur le job). Il lit la page, puis remplit la fiche en un appel à
  l’IA (`prompts/product_analysis.md`, versionné). Progression en direct.
- **Lecture** : `robots.txt` est respecté. Si `{url}.json` répond avec un produit, c’est Shopify
  (JSON + texte de la page, gratuit). Une boutique qui refuse les programmes (403, 429) est lue par
  un vrai Chromium (Playwright, `BROWSER_FALLBACK`) ; sinon Firecrawl (`FIRECRAWL_API_KEY`,
  1 crédit par page). Une page lue il y a moins de 24 h dans l’espace est reprise, sauf
  « Relancer l’analyse ». En local : `uv run playwright install chromium`.
- **Photo** : un produit encore sans photo reçoit la première image lisible de la page, copiée dans la
  médiathèque. Les autres restent proposées ; en choisir une, ou envoyer la sienne, remplace la
  photo. C’est la seule image du produit envoyée à l’IA.
- **Sécurité** : https uniquement ; adresses internes refusées, redirections comprises. Le texte
  de la page est passé à l’IA comme donnée.
- **Informations** (promesse, ingrédients, bénéfices, allégations, objections, avis) : dans le JSON
  `analysis`, chacune avec un id et un statut. Une promesse chiffrée, médicale ou garantie est
  exclue, même si l’IA l’a laissée passer. « Confirmer » / « Exclure » :
  `POST /api/products/{id}/claims/{item_id}/confirm|exclude`.
- **Prix** : dans l’unité de la devise (3995 = 39,95 USD ; 25000 = 25 000 XOF), « à confirmer »
  jusqu’au clic sur « Confirmer ».
- **Marché et langue** : tous les pays du monde et une cinquantaine de langues, avec une recherche
  (`frontend/src/features/products/markets.ts`) ; enregistrés dans `projects.settings`.
- **Étape Produit** : validée avec une photo, un nom, une durée et un ratio.
- **Tests réels** (payants hors Shopify) : `LIVE_SHOPIFY_URL=… uv run pytest -m live`.

### Scripts (étape Script)

Les versions du script d’un projet (`scripts`, une ligne par version, une seule choisie) et leurs
répliques (`script_beats` : qui parle, ce qu’on entend, ce qu’on voit). Le module est
`backend/app/modules/creative/`.

- **Génération** : `POST /api/projects/{id}/script/generate` crée le job `script.generate`
  (gratuit pour l’utilisateur ; coût réel noté sur le job). Il écrit 3 versions et 4 hooks,
  rangés dans `project_steps.data` de l’étape Script. `{"replace": true}` remplace les versions
  existantes (l’écran demande confirmation).
- **Consignes** : les règles communes (`prompts/_regles.md`, versionné) + le prompt du Studio du
  projet (`studios.script_prompt`, rédigé dans `catalog/data/studios.yaml`) : c'est lui qui
  rend un script UGC différent d'un VSL ou d'un sketch. La version utilisée est notée sur chaque
  version (`prompt_version`, ex. `r3-1a2b3c4d` : règles v3 + empreinte du prompt du Studio).
  Schéma de sortie commun : `versions[] {name, summary, beats[] {key, speaker_role, text,
  direction}}` + `hooks[4]`.
- **3 parties** : Hook, Body, CTA (`rules.ScriptPart`, rangées dans `script_beats.beat_key`). Une
  seule voix (monologue, voix off) : une réplique par partie. Plusieurs voix : le Body a une
  réplique par prise de parole. Les scripts écrits avant ce découpage (Problème, Preuve…) se
  rangent à la lecture par la place de leurs répliques (`rules.part_of`) ; avec une seule voix, leur
  Body est réuni en un seul paragraphe (`service._blocks`).
- **Ce que reçoit l’IA** : seulement la fiche validée à l’étape Produit, informations
  « vérifiées » uniquement (une information confirmée devient vérifiée), le prix seulement s’il
  est confirmé, les avis pour la preuve ; marché, langue, public, offre, objectif,
  durée cible et rôles du Studio.
- **Contrôles** : `speaker_role` n’accepte que les rôles du Studio (ou null = voix off ; la
  Conversation WhatsApp a deux interlocuteurs, `contact` et `moi`). Une allégation exclue ou un
  prix non confirmé dans la réponse : l’IA recommence une fois, puis le job échoue
  (`script_rules`).
- **Durée** : estimée à 2,6 mots par seconde, calculée (jamais stockée) ; alerte au-delà de la
  cible + 20 % ; le hook tient en 3 s.
- **Modifier, choisir** : `PUT /api/projects/{id}/script/{version_id}` (répliques dans l’ordre ;
  une réplique gardée garde son id), `POST …/{version_id}/select`. L’étape se valide avec une
  version choisie et aucune réplique vide.
- **Mode factice** : sans IA (`AI_PROVIDER_MODE=fake`), un script d’exemple conforme aux règles
  est renvoyé. **Test réel** : `AI_PROVIDER_MODE=real uv run pytest -m live tests/test_scripts.py`.

### Talents (bibliothèque AI Talent)

Des personnages réutilisables d’une pub à l’autre : même visage, même style. Module
`backend/app/modules/talents/`, page `/talents`.

- **Talents publics NEEM** : les 12 du prototype et ceux ajoutés depuis, dans `talents/data/talents.yaml` (uuid fixes,
  `identity_prompt` en anglais repris dans chaque plan, `seed` d’image) et leurs images dans `talents/data/images/`. Chargement : `uv run python scripts/seed_talents.py`.
  `workspace_id` vide : visibles par tous les espaces, jamais modifiables (403 `talent_public`).
- **Images** : dans `media`, avec `talent_id` et `talent_slot` (portrait, face,
  trois-quarts, profil, en pied, 6 expressions). Les fichiers NEEM n’ont pas
  d’espace (`source = system`, contrôlé par la base) et n’apparaissent jamais dans la
  médiathèque d’un espace.
- **API** : `GET /api/talents?tag=&q=` (publics + ceux de l’espace), `GET /api/talents/{id}`
  (fiche, URL signées), `PATCH /api/talents/{id}` (talents de l’espace seulement).
- **Propriété** : un talent appartient à son espace ; `created_by` garde son auteur (uuid) ; les
  droits viennent du rôle dans l’espace. Compte supprimé : `created_by` vide, le talent reste.
- **Voix** : un talent n’en a pas. Elle se choisit à part, au Casting (voir « Voix »).
- **Créer un personnage** : deux temps, chacun au prix du modèle d’images choisi à côté du bouton.
  1. `POST /api/talents` → job `talent.portrait` : l’IA écrit la fiche (règles
     `talents/prompts/_creation.md` + `studios.casting_prompt` du projet, modèle de texte le moins
     cher, non facturé à part), puis dessine **un portrait** (modèle `image`, 3:4). Le personnage
     existe alors, « À terminer » (`is_ready` faux) : visible dans la liste, pas attribuable à un rôle.
  2. **Garder** : `POST /api/talents/{id}/portrait/approve` → job `talent.sheet`, la **fiche
     complète** (face, profil, dos et gros plans sur une image 16:9, modèle `image_edit`, portrait en
     référence). **Régénérer** : `POST /api/talents/{id}/portrait`, avec ou sans nouvelle
     description. **Abandonner** : `DELETE /api/talents/{id}`. 409 si une génération est en cours ou
     si la fiche est déjà faite.
- **Partir d’une vraie photo** : `photo_id` + `consent` (« J’ai l’accord de cette personne »), genre et
  âge (18 ans au moins) ; 422 sinon. La photo devient le portrait, la fiche est faite directement et
  `talents.consent_confirmed_at` garde la date de l’accord. L’IA ne décrit pas le visage : la photo
  seule fait foi.
- **Échec** : rien n’est enregistré ni débité ; le portrait précédent reste en place.
- **Gabarits des images** : `backend/app/prompts/references/*.md`, accolades remplies par le code
  (`app.prompts.fill`).

### Voix (onglet Audio)

Une bibliothèque commune à tous les espaces, séparée des talents. Module
`backend/app/modules/voices/`, page `/audio`.

- **Import** : `uv run python scripts/sync_voices.py` lit toutes les voix d’ElevenLabs (lecture
  gratuite, une dizaine de minutes, `AI_KEYS__ELEVENLABS` dans `.env`) et remplit `voices`.
  Relançable sans doublon. Ne sont pas proposées : les voix dont l’auteur demande un supplément et
  celles qui peuvent disparaître avec moins de 30 jours de préavis (`voices/rules.py`). Une voix
  disparue passe `is_active = false` ; les projets qui l’utilisent la montrent encore.
- **API** : `GET /api/voices?q=&language=&accent=&african=&gender=&age=&use=`,
  `GET /api/voices/filters` (langues et accents présents), `GET /api/voices/{id}/sample`.
  `language` : la langue d’origine de la voix seulement. Ordre : les accents d’Afrique, puis la popularité (caractères
  générés dans le monde sur 12 mois, chiffre d’ElevenLabs).
- **Extrait** : copié dans notre stockage (`media.voice_id`, un seul par voix) à la première écoute
  ou quand la voix est choisie dans un projet, puis réutilisé.
- **Commencer par la voix** : `POST /api/projects` accepte `voice_id` ; la voix va au premier rôle
  du Studio.
- **Synthèse** : `aggregators/elevenlabs.yaml`, `AI_TTS=elevenlabs:eleven_multilingual_v2` ; en mode
  `fake`, un son d’exemple.

### Casting et références (étapes Casting et Références)

Module `backend/app/modules/casting/`, écrans `/projets/:id/casting` et `/projets/:id/references`.

- **Casting** : `project_talents` (classe d’association Project — Talent, avec le rôle).
  `GET` / `PUT /api/projects/{id}/cast` `{ roles: { h1: <talent>, h2: null } }`. Valider l’étape
  exige un talent pour chaque rôle du Studio (Podcast : 2). Changer un
  personnage retire sa fiche de l’étape Références.
- **Voix des rôles** : `project_voices`, `PUT /api/projects/{id}/cast/voices` (même forme), possible
  dès la création du projet. Obligatoire pour chaque rôle qui parle dans le script. Avec un seul personnage, c’est
  aussi lui qu’on entend en voix off ; avec plusieurs, une ligne « Voix off » s’ajoute si le script en
  contient. Un Studio sans personnage garde l’étape Casting, avec la voix seule (`voiceover`, ou les deux voix de la
  conversation WhatsApp).
- **Références** (`casting/references.py`) : quatre fiches 16:9 à approuver, `POST` (ou `DELETE`)
  `…/refs/{character|product|scale|set}/approve`. Une nouvelle image arrive toujours « à approuver ».
  Ordre à l’écran : produit, décor, personnage, taille ; la tenue dépend du décor.
  - *Personnage* : la fiche du talent. `…/refs/outfits` propose une tenue par personnage d’après le
    décor, le produit et le script (gratuit ; relancé quand le décor change). La fiche ne change que si
    le client le demande. `…/refs/character/{rôle}/generate` `{ outfit }` en crée une
    autre pour ce projet seulement (« Changer la tenue », ou talent NEEM sans fiche) ;
    `DELETE …/refs/character/{rôle}/sheet` reprend celle du talent.
  - *Produit* : neuf vues à partir de la photo, `…/refs/product/generate`. Gardée avec le
    produit, elle ressert dans ses autres vidéos ; un projet garde la version qu’il a approuvée.
  - *Taille* : le personnage du premier rôle avec le produit, `…/refs/scale/generate`. Demande
    seulement les deux fiches précédentes approuvées. Le client ne saisit aucune mesure : le modèle
    de texte regarde la photo (et les mesures ou contenances écrites sur la page) et estime la
    hauteur et la largeur, gardées dans `products.height_cm` et `width_cm` pour toutes les vidéos du
    produit ; changer la photo les efface. La phrase de taille reste dans `project_steps.data.size`, reprise mot pour mot.
    Régénérer le personnage ou le produit la rend à approuver de nouveau.
  - *Décor* : `…/refs/places` propose trois lieux où l’on se sert du produit (produit, public,
    script, pays ; gratuit), puis `…/refs/sets/0/generate` `{ place }` montre le lieu choisi sous six
    angles, en une seule image. Un seul décor par vidéo ; changer de produit l’efface.
- **Prix et modèles** : chaque génération accepte `model_id` ; `image` pour un décor, `image_edit`
  pour les autres. Prix réservé, débité seulement si l’image est produite. Les petits textes
  (description, phrase de taille, lieux, tenues) sont écrits par le modèle de texte le moins cher.
- **Prompts** : gabarits `app/prompts/references/*.md`, consignes de texte `casting/prompts/*.md` ;
  `studios.references_prompt` donne le style des images (sa 1re ligne seulement), jamais le lieu.

### Storyboard (étape Storyboard)

Module `backend/app/modules/storyboard/`, écran `/projets/:id/storyboard`.

- **Plans** : table `shots`. `GET /api/projects/{id}/shots` renvoie tout l’écran ; chaque écriture
  aussi, car prix, durée et approbations changent ensemble. `PATCH` / `DELETE /api/shots/{id}`,
  `POST …/shots` `{ after_position }`, `…/shots/reorder` `{ ids }` (tous les plans, une fois chacun).
- **Une réplique = une vidéo** : trois plans, le Hook, le Body et le CTA. Un dialogue (podcast,
  WhatsApp…) en a un par réplique, car chaque vidéo n’a qu’une voix. Un plan plus long que ce que son
  modèle fait en une fois (`too_long`) ne peut pas être approuvé : changer de modèle ou raccourcir.
- **Préparation** : job `storyboard.breakdown`, lancé en validant l’étape juste avant le storyboard
  (Références ; prix sur le bouton) ou en ouvrant un storyboard sans plan. Elle reçoit le script, le
  décor, les talents (nom, genre, âge), les tenues, le geste d’utilisation et `studios.video_prompt`. L’IA décrit ce qu’on voit pour
  chaque morceau de texte ; le code vérifie qu’aucun mot ne change et calcule les secondes. Si l’IA
  échoue, le code écrit les plans et rien n’est débité.
- **Prompt** (`timeline.py`, `video_prompt.py`) : seul le déroulé est enregistré (`shots.prompt`,
  « 0 à 4 s : … », modifiable). Le prompt complet, `full_prompt`, est assemblé à chaque lecture :
  références dans l’ordre personnage, produit, taille, décor (jamais une image de départ), style, lien
  avec la vidéo précédente, voix ElevenLabs choisie au Casting, décor, tenue, déroulé avec les
  paroles, taille du produit, à éviter. Le style du Studio est interne : l’API n’en donne que le nom.
- **Références changées après coup** (`breakdown.outdated`) : les revalider refait les plans, prix sur
  le bouton, sauf si un plan est déjà approuvé ; l’écran propose alors de les refaire.
- **Texte** : le script reste la source. Modifier, déplacer ou supprimer un plan réécrit sa réplique ;
  un script modifié puis validé de nouveau répartit son texte sur les plans, sans IA ni débit.
- **Modèle vidéo** : un par plan, ou le même pour tous (`…/shots/model`).
  `GET /api/catalog/models?kind=video_ref&quality=720p&duration_s=5` donne les modèles de cette
  qualité, du plus cher au moins cher, avec leur prix pour chaque durée demandée. Les durées acceptées
  par un modèle sont dans `models.yaml` (`durations_s`).
- **Qualité** : `PATCH /api/projects/{id}` `{ video_quality }` garde le même modèle dans la nouvelle
  qualité, sinon prend le « Recommandé », sinon le moins cher ; `notices` dit ce qui a changé.
- **Approbation** : `…/shots/{id}/approve`, `…/shots/approve-all`. Modifier un plan retire son
  approbation, le déplacer non. L’étape se valide quand tous les plans sont approuvés.
- **Prix** : `GET …/estimate` (plans, voix, lèvres), en crédits entiers, chaque plan arrondi
  au crédit supérieur. Ouvrir l’étape ou approuver ne débite rien.

### Génération (étape Génération)

Module `backend/app/modules/generation/`, écran `/projets/:id/generation`.

- **Une demande par plan** : fiches, voix et prompt partent ensemble au modèle vidéo, qui fait parler
  le personnage avec la voix du Casting. Pas d’étape de synchronisation des lèvres. Seuls les modèles
  qui acceptent une voix enregistrée sont au catalogue.
- **Lancer** : `GET /api/projects/{id}/generation` donne tout l’écran ; `POST …/generate` lance les
  plans sans vidéo à jour. Le budget est réservé d’un coup : s’il manque des crédits (402), rien ne
  part. 6 vidéos à la fois par projet, les autres attendent.
- **Job `shot.video`** : la voix d’abord (ElevenLabs), enregistrée aussitôt pour ne jamais être
  repayée, puis la vidéo. Un seul prix, voix comprise, débité seulement si la vidéo arrive.
- **Voix trop longue** : les silences du début et de la fin sont retirés, puis la voix est accélérée
  jusqu’à 15 % chez nous (`media/sound.py`), sans couper un mot ni changer sa hauteur. Au-delà, elle
  est gardée, le job échoue avant la vidéo (`voice_too_long`) et `needed_s` donne la durée qu’il
  faudrait au plan : l’écran propose « Passer à N s ».
- **Essais** : table `shot_generations`. `POST /api/shots/{id}/regenerate`
  `{ model_id?, duration_s? }` ajoute un essai (`duration_s` : seulement `needed_s`) ; `…/generations/{id}/select` choisit celui du montage.
- **Plan modifié** : ce qui est envoyé est figé au lancement, avec une empreinte (texte, voix, fiches,
  caméra, durée…). Si elle change, la vidéo est « À refaire ». Tant qu’une vidéo est en cours, les
  étapes ne se rouvrent pas (`409 generation_running`).
- **Validation** : l’étape se valide seule quand chaque plan a une vidéo à jour.
- **Voix off** : vidéo sans parole ; la voix est enregistrée et sera posée au montage. Dans un
  monologue, le personnage visible dit toujours son texte lui-même (`Board.speaker`) : une voix off
  n’y couvre que les plans où on ne le voit pas.
- **Format 4:5** : aucun modèle ne le fait ; demandé en 3:4, recadré à l’export.
- **Essayer un modèle** : `python -m app.scripts.test_reference_video --project <id> --model "wan 3.0"`
  montre ce qui partirait ; `--lancer` fait la vidéo (payant). Un modèle vidéo n’est ouvert à la
  production (`environments`) qu’après un essai réussi.

### Aperçu & Export (étape Aperçu & Export)

Module `backend/app/modules/assembly/`, écran `/projets/:id/apercu`. Aucun fournisseur d’IA : tout se
fait sur nos serveurs.

- **Deux chemins** (`path` dans les données de l’étape) : `quick`, choisir une musique et c’est tout ;
  `editor`, tous les réglages. Le choix est proposé à l’arrivée, et peut changer.
- **Chemin rapide** : `POST …/quick-render` `{music_id | null}` enregistre la musique au volume
  automatique, rouvre l’étape si besoin et lance l’assemblage. Un autre choix annule l’assemblage en
  cours. Même musique déjà assemblée : la vidéo est rendue tout de suite.
- **Aperçu** : gratuit, dans le navigateur. `GET /api/projects/{id}/montage` donne les vidéos gardées,
  les sous-titres calés sur la voix, les réglages et les vidéos exportées. La place des textes vient
  du serveur (`rules.layout_of`) : la même à l’écran et dans le fichier.
- **Réglages** : ce sont les données de l’étape (`PUT …/steps/preview`), contrôlées par
  `rules.Settings` (422 `montage_invalid`) : sous-titres affichés ou non, leur style, leur police, texte
  corrigé, bandeau, musique, volumes, qualité du fichier. Une correction (`captions`, par plan)
  ne vaut que pour le texte qu’elle corrigeait.
- **Écran de montage** : on choisit un élément dans la ligne de temps ou sur la vidéo, et le panneau de
  droite ne montre que ses réglages (`selection.ts`, `Inspector.tsx`). Suppr retire l’élément, Échap
  le lâche. Appuyer n’importe où dans la ligne de temps y amène la lecture ; glisser la déplace.
  Le lecteur s’ouvre en plein écran (`useFullScreen.ts`), pour regarder sans rien changer.
- **Suivi de l’export** : la fenêtre « Exporter la vidéo » (`ExportWindow.tsx`) montre le pourcentage puis
  le téléchargement. Fermée, l’export continue et le bouton du bas de page prend le relais. Les temps
  s’affichent toujours en secondes entières (`lib/clock.ts`).
- **Réglages d’un seul plan** (`shots`, par identifiant de plan) : volume de sa voix (0 à 200 %, 0 :
  supprimée), sous-titres supprimés ou non, leur place, leur taille. Ce qui manque suit toute la vidéo.
- **Place des textes** : sous-titres et bandeau se glissent sur la vidéo (`Movable.tsx`). Une place
  (`rules.Spot`) est le milieu et le bas du texte, en parts de l’image ; près d’un bord, le texte passe
  à la ligne (`rules.width_at`, même calcul dans `place.ts`). Chaque passage a la sienne.
- **Polices** : une pour les sous-titres (`subtitle_font`), une pour le bandeau (`cta_look.font`) ; sans
  choix, Geist. Plus de 150 polices libres (OFL ou Apache), toutes préparées par
  `scripts/make_fonts.py` : mêmes lettres dans l’aperçu (`.woff2`) et dans le fichier (`.ttf`), même
  hauteur de ligne. Pour en ajouter une, l’écrire dans ce script et le relancer.
- **Sous-titres** : `captions.py` coupe le texte en lignes de 2 à 4 mots, jamais au milieu d’un petit
  groupe (« pour la peau »). Le moment de chaque mot vient d’ElevenLabs (`alignment`) et est gardé dans
  la sortie du job de la vidéo (`jobs.output.words`). Voix d’avant ce minutage : moment estimé d’après
  la longueur des mots. Le client corrige tout le texte d’un plan dans un seul champ : les mots gardés
  ne bougent pas, les autres se calent entre eux. Ni le script, ni la voix ne changent.
- **Styles** : `big_center` (mot en cours surligné), `discreet_bottom`, `word_by_word`. Tailles et
  places dans `rules.py` ; en 9:16, rien dans le bas couvert par TikTok et Reels.
- **Bandeau** : pendant la partie CTA, ou au moment choisi (`cta_time`, ses deux bouts se tirent dans la
  ligne de temps, `BannerTrack.tsx`) ; 40 caractères au plus, en fondu, sans rallonger la vidéo.
  Texte proposé d’après l’offre du projet. Forme, couleur du fond et du texte, taille : `cta_look`
  (`rules.BannerLook`). Sans couleur de texte choisie, noir ou blanc selon le fond.
- **Qualité et taille** : celle du projet par défaut (`rules.export_quality` : 360p sort en 480p, 4K en
  1080p) ; le client peut choisir 480p, 720p ou 1080p. `rules.output_size` donne la taille selon le
  format. Au-dessus de la qualité générée, l’image n’est pas plus nette, et l’écran le dit.
- **Volumes** : voix de 0 à 200 %, toutes ensemble (`video_volume`) ou une par une ; musique de 0 à
  100 %, automatique (30 %) tant que le client n’y touche pas. Elle baisse quand le talent parle, sauf
  s’il le refuse. À 100 %, la vidéo sort à -14 LUFS, le niveau des réseaux sociaux. Le gain est le
  même du début à la fin : une égalisation continue (`loudnorm`) effacerait les volumes choisis plan
  par plan.
- **Export** : gratuit. `POST …/render` lance le job `render.assemble`. `engine.py` assemble avec PyAV,
  qui contient FFmpeg (version fixée par `uv.lock`, rien à installer dans Docker) : même taille et même
  cadence pour tous les plans (4:5 recadré ici), textes gravés par le filtre `ass` (`subtitles.py`)
  avec les polices de `fonts/`, voix off posée, musique. H.264 + AAC.
  `FFMPEG_CONCURRENCY` assemblages à la fois.
- **Historique** : table `renders`, une ligne par vidéo finale, avec sa recette (`recipe.Recipe`) figée
  au lancement et son empreinte, qui dit si elle est « À jour ». La même recette redonne la vidéo déjà
  faite. Chaque vidéo a son numéro et son nom de fichier (`KARITE_SERUM-ECLAT_UGC_9x16_v3.mp4`).
  `GET …/renders/{id}/subtitles` donne le `.srt`.
- **Validation** : l’étape se valide seule quand l’export du montage affiché est prêt ; le projet passe
  à « Exporté ». Un réglage changé pendant l’export la laisse ouverte.

### Musiques

Module `backend/app/modules/music/`, table `music_tracks` : celles de NEEM (sans espace) et celles
qu’un espace importe, visibles de lui seul. `GET /api/music` les donne avec leur adresse d’écoute.

- **Musiques de NEEM** : œuvres originales écrites dans `scripts/compose_music.py`, fichiers et fiches
  dans `app/modules/music/data/`. Licences : [docs/licences-musique.md](docs/licences-musique.md). Pour
  les charger dans une base (relançable) :

```bash
# depuis backend/
uv run python scripts/seed_music.py
```

- **Import** : `POST /api/music` avec un son déjà envoyé, 5 minutes au plus (50 Mo, comme tous les
  sons). L’accord sur les droits est obligatoire, sa date est gardée. `DELETE /api/music/{id}` la
  retire ; les vidéos déjà exportées la gardent.
- **Écoute** : seule, ou avec la vidéo, au volume qu’elle aura dans le fichier.

### Catalogue (Studios, modèles IA, formats)

Le catalogue est une donnée de référence, versionnée dans le dépôt :
`backend/app/modules/catalog/data/` (`studios.yaml`, `models.yaml`, `formats_meta.yaml`,
`social_types.yaml` et les visuels WebP de `images/`). Pour l’appliquer à une base :

```bash
# depuis backend/ ; --sans-images pour ne pas envoyer les visuels au bucket public `catalog`
uv run python scripts/seed_catalog.py
```

Le script est idempotent : il crée, met à jour (un coût modifié dans le YAML est repris),
ne touche pas à ce qui n’a pas changé et désactive ce qui a disparu du fichier (rien n’est
supprimé). L’API garde le catalogue 5 min en mémoire.

- **Prompt vidéo d’un Studio** : `video_prompt` dans `studios.yaml`, un par type de vidéo ; interne,
  jamais renvoyé par l’API. `null` tant qu’il n’est pas rédigé.
- **Étapes d’un Studio** : `effective_steps()` dans `backend/app/modules/catalog/rules.py`
  (5 à 7 étapes selon le casting).
- **Identifiants** : chaque ligne des YAML porte son `id` (uuid) fixe, clé du seed et des URL
  (`/studios/{id}`) ; il n’y a aucun slug. Pour une nouvelle ligne, générer un uuid neuf.
- **Interface** : `/studios`, `/studios/:id`, `/meta-ads`, `/tiktok-reels` et
  `<ModelPicker kind="video">` dans `frontend/src/features/catalog/`.

### Projets et étapes

Une vidéo est un projet qui avance étape par étape. Les règles sont dans
`backend/app/modules/projects/workflow.py` :

- **Étapes figées** à la création : celles du Studio ce jour-là (`effective_steps()`).
- **Ouverture** : une étape s’ouvre quand toutes les précédentes sont validées.
- **Validation** : `can_validate()` dit si l’étape est complète (chaque étape y ajoute sa règle) ;
  chaque validation crée un instantané dans `project_versions`.
- **Retour en arrière** : rouvrir une étape remet **toutes** les suivantes à faire ; les saisies
  sont gardées.

Dans le frontend (`src/features/projects/`), `StepShell` est le cadre commun et `useStepDraft`
enregistre la saisie 800 ms après la dernière frappe. Chaque étape a son écran,
branché dans `StepShell`, et sa liste « À faire » dans `checklist.ts`.

- **Reprendre** : `GET /api/me/projects/recent` renvoie mes projets commencés et pas finis dans
  **tous** mes espaces, avec leur espace (section « Reprendre » de l’accueil). Ouvrir un projet
  d’un autre espace bascule dans cet espace et ouvre l’étape où il s’est arrêté. La page
  Projets rappelle l’espace affiché et signale les projets en cours ailleurs.
- **Nom automatique** : « Nouveau projet · UGC Studio » devient « <produit> · UGC Studio » dès
  que le produit est connu (choisi, nommé ou analysé), et suit ses changements de nom. Un nom
  choisi par l’utilisateur n’est jamais remplacé.

### Conventions de l’API

- Toutes les routes sont préfixées par `/api`.
- Sauf `/api/health`, toute route exige un jeton Supabase (`Account` ou `AuthenticatedUser`, voir [docs/auth.md](docs/auth.md)).
- Erreurs au format unique : `{"error": {"code": "not_found", "message": "…"}}`. Dans un service, lever `AppError(code, message, status_code)`.
- Chaque requête reçoit un `X-Request-ID` (repris de la requête s’il est fourni, renvoyé dans la réponse) présent dans tous les logs.
- Logs JSON hors environnement `local`, lisibles en console en `local`.
- Configuration : uniquement via `app.core.config.get_settings()`. Toute nouvelle variable va dans `backend/.env.example`, commentée.

## Contribuer

- **Branches** : `feat/KAN-12-description-courte`, `fix/KAN-34-...`, `chore/KAN-56-...`, créées depuis `main`.
- **Commits** : [Conventional Commits](https://www.conventionalcommits.org/fr/) — `feat(catalog): ajoute la liste des formats`, `fix(api): …`, `chore: …`, `docs: …`, `test: …`, `refactor: …`.
- **Pull requests** : une PR par ticket, titre `KAN-12 — <titre>`. Fusion sur `main` uniquement par PR, CI verte obligatoire.

### Protection de la branche `main` (administrateur, une fois)

GitHub › Settings › Branches › *Add branch ruleset* (ou *Add rule*) sur `main` :

- Require a pull request before merging
- Require status checks to pass : `Backend (ruff, mypy, pytest)`, `Frontend (eslint, tsc, vitest, build)`, `Stack Docker (compose up + /api/health)`
- Block force pushes
