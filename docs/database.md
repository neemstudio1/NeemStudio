# Base de données — conventions

PostgreSQL 16 (Supabase en production). Modèles SQLAlchemy 2 dans `backend/app/modules/<module>/models.py`, migrations Alembic dans `backend/alembic/versions/`.

**Principe** : chaque tâche crée uniquement les tables dont sa fonctionnalité a besoin, dans sa propre migration. Les tables proposées dans une tâche sont discutées et corrigées avant d’être créées.

## Les règles

### 1. Toute donnée d’un client porte `workspace_id`
L’espace (`workspaces`) est le client. Toute table dont les lignes appartiennent à un client a une colonne `workspace_id` **non nulle, indexée**, avec une clé étrangère vers `workspaces.id` (`ON DELETE CASCADE`). Toute requête sur ces tables **filtre par l’espace actif** avec `scoped(query, ctx)` — jamais de lecture « tous espaces confondus » hors outils d’administration.

```python
workspace_id: Mapped[uuid.UUID] = mapped_column(
    ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
)
```

### 2. Dates en `timestamptz` (UTC)
`DateTime(timezone=True)` uniquement, jamais `timestamp` sans fuseau. La base stocke en UTC ; l’affichage dans le fuseau de l’utilisateur se fait dans le frontend. `created_at` / `updated_at` viennent du mixin `Timestamps`.

### 3. Jamais de `float` pour l’argent ou les crédits
| Donnée | Type | Exemple |
|---|---|---|
| Crédits | `Integer` : toujours entiers, arrondis au crédit supérieur | 25 crédits |
| Taux interne d’un modèle (`ai_models.credit_cost`, crédits par unité) | `Numeric(10, 4)` | 0.8190 |
| Montant payé | `BigInteger` (unité entière de la devise) + `currency` `String(3)` ISO 4217 | 15000 / `XOF` |

Le FCFA (`XOF`, `XAF`) n’a pas de centimes : 15 000 FCFA = `15000`. Pour une devise à centimes, le montant est stocké en centimes (10,50 € = `1050`, `EUR`).

### 4. Statuts en texte + contrainte `CHECK`
Pas de type `ENUM` PostgreSQL (difficile à faire évoluer). Une `StrEnum` Python, une colonne `String`, et la contrainte générée par `enum_check` :

```python
class JobStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    ...

__table_args__ = (enum_check("status", JobStatus),)   # → ck_<table>_status
status: Mapped[JobStatus] = mapped_column(String(20))
```

Ajouter une valeur = modifier l’énumération + une migration qui remplace la contrainte.

### 5. Un index sur chaque clé étrangère
PostgreSQL n’indexe pas les clés étrangères automatiquement : `index=True` sur chaque colonne `ForeignKey`. Exception : la colonne est déjà la **première** colonne d’une clé primaire ou d’un index composite (ex. `memberships.workspace_id`).

### 6. Une migration par tâche, relue, réversible
- Une migration par tâche, numérotée : `0001_accounts`, `0002_<module>`…
- `--autogenerate` produit un brouillon : **le relire ligne à ligne** (il rate les renommages, qu’il traduit en suppression + création, et ne connaît ni les données à migrer ni la RLS).
- `downgrade()` défait exactement `upgrade()`. La CI applique `upgrade head`, `downgrade base`, puis `upgrade head`.
- Une migration déjà fusionnée sur `main` ne se modifie plus : on en écrit une nouvelle.

### 7. RLS activée sur chaque table
Supabase expose le schéma `public` via son API REST avec la clé publique. Chaque migration qui crée une table ajoute :

```python
op.execute("ALTER TABLE <table> ENABLE ROW LEVEL SECURITY")
```

Sans politique, la table est fermée à cette API. L’API NEEM se connecte avec le rôle propriétaire des tables, que la RLS ne concerne pas : les règles d’accès vivent dans les services Python.

## Mécanique commune (`app/core/db.py`)

| Élément | Rôle |
|---|---|
| `Base` | Base déclarative ; convention de nommage `pk_`, `fk_`, `uq_`, `ix_`, `ck_` |
| `UUIDPrimaryKey` | `id uuid` généré par PostgreSQL (`gen_random_uuid()`) |
| `Timestamps` | `created_at`, `updated_at` (`timestamptz`, `now()`) |
| `enum_check(col, Enum)` | Contrainte `CHECK (col IN (...))` |
| `DbSession` | Dépendance FastAPI : une transaction par requête, validée avant l’envoi de la réponse, annulée en cas d’erreur |

```python
@router.post("")
async def create_workspace(payload: WorkspaceIn, db: DbSession) -> WorkspaceOut:
    ...  # pas de commit à écrire : il est fait à la fin de la requête
```

## Tables existantes

| Migration | Tables |
|---|---|
| `0001_accounts` | `users` (id = id Supabase), `workspaces` (`personal` / `brand` / `agency`), `memberships` (rôles `admin` / `creative` / `media_buyer` / `client_viewer`, clé primaire `(workspace_id, user_id)`) |
| `0002_invitations` | `invitations` (hachage du jeton, expiration à 7 jours ; une seule en attente par e-mail et par espace) |
| `0003_media` | `media` (fichiers d’un espace : `image` / `video` / `audio`, statut `uploading` / `ready` / `failed`, source `upload` / `generated` / `import` ; type MIME contrôlé et cohérent avec la nature ; clé de stockage unique ; suppression douce par `deleted_at` ; index `(workspace_id, created_at)`) |
| `0004_catalog` | `studios`, `ai_models`, `ad_formats` (catalogue de référence, sans `workspace_id` : commun à tous ; rempli par `scripts/seed_catalog.py`, jamais à la main ; désactivation par `is_active` au lieu de suppression ; coûts en `numeric(10,2)` ; un format pointe vers le Studio qui le produit, `SET NULL` si le Studio disparaît ; `studios.video_prompt` : prompt interne qui guide l’IA vidéo, un par Studio, jamais renvoyé par l’API) |
| `0005_projects` | `projects` (une vidéo en cours : Studio, statut, étape où reprendre, ratio, durée, numéro de version ; suppression douce ; `RESTRICT` sur le Studio), `project_steps` (étapes figées à la création, saisie en `jsonb`, `done` ⇔ `validated_at`), `project_versions` (instantané JSON complet à chaque validation). Les deux dernières n’ont pas de `workspace_id` : elles se lisent toujours via leur projet, lui-même filtré par `scoped()` |
| `0006_workspace_owner` | Rôle `owner` dans `memberships` : le créateur de l’espace, un seul par espace (index unique partiel) ; remplace `workspaces.created_by`. `invitations.(workspace_id, invited_by)` pointe vers `memberships` : seul un membre invite ; s’il part, l’invitation reste (`invited_by` passe à `NULL`) |
| `0007_jobs` | `jobs` (tâches de fond d’un espace : nature, statut `pending` / `running` / `succeeded` / `failed` / `cancelled`, progression, essais, crédits et coût réel ; projet facultatif, `SET NULL` s’il disparaît ; modèle d’IA facultatif, `RESTRICT` ; `next_run_at` : date du prochain passage d’un worker, pour le suivi, les relances et la reprise après un arrêt) |
| `0008_credits` | `credit_accounts` (un compte par espace : `balance`, `reserved` ; solde affiché = `balance − reserved`, jamais négatif ; verrouillé `FOR UPDATE` à chaque mouvement) et `credit_ledger` (journal en ajout seul : `welcome` / `grant` / `reserve` / `capture` / `release` / `refund`, montants et état du compte après chaque ligne, job et numéro d’essai, lot ; un seul mouvement de chaque type par essai d’un job ; un déclencheur refuse UPDATE et DELETE, sauf suppression de l’espace). Les espaces existants reçoivent leur compte, les espaces personnels 50 crédits de bienvenue |
| `0009_products` | `products` (la fiche d’un produit : nom, marque, description, catégorie, audience, prix dans l’unité de la devise avec `price_status` `to_confirm` / `confirmed` ; listes de la fiche dans le JSON `analysis` ; dernière lecture du lien : `source_url`, `extraction_method` `shopify` / `firecrawl` / `manual`, `page_text` ≤ 40 000 caractères, `raw_payload`, `found_images`, `failure_reason`, `fetched_at` ; `analysis_job_id` → jobs ; suppression logique), `product_media` (association Product — Media : 4 photos au plus, position 0 = principale ; une photo n’appartient qu’à un produit) et `projects.product_id` (facultatif, `SET NULL`) |
| `0010_invitation_auteur` | `invitations.invited_by` → `users` (`SET NULL` si le compte est supprimé) au lieu de la clé vers `memberships` : un auteur retiré de l’espace reste l’auteur de ses invitations, qui restent valables. Être membre de l’espace pour inviter est vérifié par le service |
| `0011_scripts` | `scripts` (une ligne par version du script d’un projet : `version_no` ≥ 1 unique par projet, `name`, `summary`, `kind` (type de script du Studio), `source` `generated` / `rewrite` / `manual`, `is_selected` — une seule version choisie par projet (index unique partiel), `prompt_version`, `job_id` → jobs `SET NULL`, `created_by` → users `SET NULL` ; supprimées avec le projet) et `script_beats` (les répliques d’une version, `position` unique par version, `beat_key`, `speaker_role` — rôle du Studio ou NULL pour la voix off, vérifié par le service —, `text`, `direction` ; supprimées avec la version). Durées et débuts calculés (mots / 2,6), jamais stockés ; les 4 hooks sont dans `project_steps.data` de l’étape Script |
| `0012_studio_script_prompt` | `studios.script_prompt` (texte, facultatif) : le prompt de chaque Studio pour l’IA qui écrit les scripts (ton, structure, qui parle), ajouté aux règles communes. Rempli par le seed du catalogue, interne, jamais renvoyé au client |
| `0013_talents` | `talents` (personnage réutilisable : nom, âge 16-99, ville, pays ISO, rôle, style, personnalité, `languages` et `tags` en tableaux, `identity_prompt`, `seed`, voix `voice_provider` / `voice_id` / `voice_label` ; `workspace_id` vide = talent public NEEM ; `created_by` → users `SET NULL` ; suppression logique). `media` : `workspace_id` peut être vide seulement si `source = system` (nouvelle valeur) ; `talent_id` → talents (`CASCADE`) et `talent_slot` (portrait, vues, expressions, `voice_sample`), remplis ensemble, UNIQUE (`talent_id`, `talent_slot`) |
| `0014_cast_references` | `project_talents` (classe d’association Project — Talent : clé (`project_id`, `role_key`) — un talent par rôle du Studio, `role_key` vérifié par le service —, `talent_id` → talents `RESTRICT`, UNIQUE (`project_id`, `talent_id`) — un rôle par talent dans un projet ; supprimées avec le projet ; la table `talents` n’est pas modifiée) et `media_references` (images de référence d’un projet : `kind` `product` / `talent_product` / `set`, `label`, `position` unique par projet et type, `media_id` → media `CASCADE`, UNIQUE (`project_id`, `media_id`), `approved_at` (rempli pour tout un bloc à l’approbation, vidé quand une image du bloc change), `created_by` → users `SET NULL` ; supprimées avec le projet). `studios.casting_prompt` et `studios.references_prompt` (textes facultatifs, remplis par le seed du catalogue, internes). L’approbation du bloc Personnage est dans `project_steps.data` de l’étape Références |
| `0015_model_choice` | `ai_models` : usages `image_edit` et `video_ref` (remplace `video`), prix `per_second` et `per_call` (à la place de `per_5s_video`), `quality` (une ligne par qualité vidéo), `credit_cost` à 4 décimales. `projects.video_quality` (`360p`, `480p`, `720p`, `1080p`, `4k` ; défaut `720p`). Montants de `jobs`, `credit_accounts` et `credit_ledger` en entiers : arrondis à l’entier supérieur, soldes recalculés depuis le journal |
| `0016_voices` | `voices` (bibliothèque de voix, commune à tous les espaces : nom, description, `gender` vide = neutre, `age`, `languages` en tableau — la première est la langue d’origine —, `accent`, `use`, `preview_url`, `popularity`, UNIQUE (`provider`, `provider_voice_id`), `is_active`). `project_voices` (classe d’association Project — Voice : clé (`project_id`, `role_key`), `voice_id` ; la même voix peut servir à plusieurs rôles). `media.voice_id` (extrait d’une voix, unique, jamais avec `talent_id`). `talents` : + `gender`, − `languages`, `voice_provider`, `voice_id`, `voice_label` ; les anciens extraits `voice_sample` sont supprimés de `media`. |
| `0017_talent_sheet` | `talents.consent_confirmed_at` (personnage créé depuis une vraie photo : date où le client a confirmé l’accord de la personne ; vide sinon). `media.talent_slot` : + `sheet` (fiche complète sur une seule image). Un personnage d’un espace sans `sheet` est « à terminer » : son portrait attend d’être gardé |
| `0018_reference_sheets` | `media.product_id` → products (`CASCADE`) et `media.product_slot` (`photo_1` = la photo du produit, `sheet` = fiche de neuf vues ; `photo_2` à `photo_4` ne servent plus), remplis ensemble, UNIQUE (`product_id`, `product_slot`), jamais avec `talent_id` ou `voice_id` ; remplacent la table `product_media`, supprimée (photos déplacées). `products.height_cm` et `width_cm` (numeric(5,1), > 0 ; taille estimée par l’IA d’après la photo, vides avant la première fiche de taille). `media_references.kind` : `character`, `product`, `scale`, `set` (− `talent_product`) ; une ligne par fiche, rangée au rang du rôle ou du décor. L’approbation du personnage n’est plus dans `project_steps.data`, qui garde les lieux proposés (`places`) et la phrase de taille (`size`) |
| `0019_shots` | `shots` (plans du storyboard d’un projet : `position` unique par projet, `beat_id` → script_beats `CASCADE` = la réplique dite dans le plan, `model_id` → ai_models `RESTRICT` = le modèle vidéo du plan, `title`, `text`, `duration_s` > 0, `camera`, `angle` `high` / `low` / `travelling` / `eye_level`, `characters` = rôles visibles, `shows_product`, `prompt` facultatif, `approved_at` vide = à approuver ; supprimés avec le projet). Les textes des plans d’une réplique, dans l’ordre, sont le texte de cette réplique. Le prix ne se stocke pas : il vient du modèle, de la durée et de la qualité du projet |
| `0020_shot_generations` | `shot_generations` (essais de vidéo d’un plan : `shot_id` → shots `CASCADE`, `attempt` > 0 et unique par plan, `job_id` → jobs `CASCADE`, unique = la génération, avec son modèle, son prix et ce qui a été envoyé ; `voice_media_id` et `video_media_id` → media `SET NULL` ; `is_selected` = la vidéo retenue, une seule par plan) |
| `0021_renders` | `renders` (vidéos finales d’un projet, toutes gardées : `project_id` → projects `CASCADE`, `job_id` → jobs `CASCADE`, unique = son état ; `media_id` → media `SET NULL`, vide tant que le MP4 n’est pas prêt ; `recipe` : la recette figée, pour refaire la même vidéo ; `recipe_hash` : son empreinte). Les réglages du montage sont dans `project_steps.data` de l’étape `preview` |
| `0022_music_tracks` | `music_tracks` (musiques proposées : `workspace_id` → workspaces, vide = musique de NEEM ; `media_id` → media `CASCADE`, unique ; `title`, `mood` vide si importée, `license`, `source`, `rights_confirmed_at` : date de l’accord du client, `is_active`). CHECK `rights` : une licence pour NEEM, un accord pour un espace |
