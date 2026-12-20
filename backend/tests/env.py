"""Chargé par pytest avant tout import de `app` (voir addopts) : isole les tests du fichier .env.

Sans cela, une suite de tests lancée sur un poste de développement utiliserait la vraie base
et les vraies clés.
"""

import os

DEFAULT_TEST_DATABASE_URL = "postgresql+asyncpg://neem:neem@localhost:5432/neem_test"

os.environ.setdefault("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)
os.environ.update(
    ENV="test",
    DATABASE_URL=os.environ["TEST_DATABASE_URL"],
    SUPABASE_URL="https://test.supabase.co",
    SUPABASE_SECRET_KEY="",
    SUPABASE_JWKS_URL="",
    SUPABASE_JWT_ISSUER="",
    SUPABASE_JWT_AUDIENCE="authenticated",
    SUPABASE_JWT_ALGORITHMS="ES256",
    KEY_API_BREVO="",
    EMAIL_FROM="",
    APP_URL="http://localhost:5173",
    AI_PROVIDER_MODE="fake",
    AI_FAKE_DELAY_S="0",
    AI_FAKE_FAIL_RATE="0",
    AI_LLM="",
    API_PUBLIC_URL="",
    REDIS_URL="redis://redis.invalid:6379/0",
    CELERY_TASK_ALWAYS_EAGER="false",
)
