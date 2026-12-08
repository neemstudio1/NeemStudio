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
cp backend/.env.example backend/.env
docker compose -f infra/docker-compose.yml up --build
```

Puis ouvrir :

| Adresse | Contenu |
|---|---|
| http://localhost:5173 | Application web (affiche « API OK ») |
| http://localhost:8000/api/health | Santé de l’API |
| http://localhost:8000/api/docs | Documentation OpenAPI interactive |

Les 5 services démarrent : `api`, `worker` (Celery), `web` (Vite), `postgres`, `redis`. Le code est monté en volume : toute modification du backend ou du frontend est rechargée automatiquement. Les données PostgreSQL et Redis sont conservées dans des volumes Docker (`docker compose -f infra/docker-compose.yml down -v` pour repartir de zéro).

## Développer sans Docker (optionnel)

Prérequis : [uv](https://docs.astral.sh/uv/) et Node.js ≥ 22. PostgreSQL et Redis peuvent rester dans Docker :
`docker compose -f infra/docker-compose.yml up postgres redis`.

```bash
# API — http://localhost:8000
cd backend
uv sync
uv run uvicorn app.main:app --reload

# Web — http://localhost:5173 (le proxy Vite redirige /api vers localhost:8000)
cd frontend
npm install
npm run dev
```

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

1. Backend : créer `backend/app/modules/<module>/` (`router.py`, `schemas.py`, `service.py`, puis `models.py` et `tasks.py` si besoin) et monter le router dans `app/main.py`.
2. Modèles : hériter de `app.core.db.Base`, importer le module dans `alembic/env.py`, puis :
   `uv run alembic revision --autogenerate -m "<description>"` et `uv run alembic upgrade head`.
3. Tâches Celery : déclarer `app.modules.<module>.tasks` dans `TASK_MODULES` (`app/workers/celery_app.py`).
4. Frontend : créer `frontend/src/features/<module>/` et brancher ses pages dans `src/app/App.tsx`.

### Conventions de l’API

- Toutes les routes sont préfixées par `/api`.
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
