"""Configuration de l'application, lue depuis les variables d'environnement et le fichier .env."""

from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", env_nested_delimiter="__", extra="ignore"
    )

    ENV: Literal["local", "test", "staging", "production"] = "local"
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = "postgresql+asyncpg://neem:neem@localhost:5432/neem"
    REDIS_URL: str = "redis://localhost:6379/0"

    SUPABASE_URL: str = ""
    SUPABASE_SECRET_KEY: SecretStr = SecretStr("")
    # Vides : déduits de SUPABASE_URL.
    SUPABASE_JWKS_URL: str = ""
    SUPABASE_JWT_ISSUER: str = ""
    SUPABASE_JWT_AUDIENCE: str = "authenticated"
    # Algorithmes asymétriques uniquement : la clé vient du JWKS, qui est public.
    SUPABASE_JWT_ALGORITHMS: Annotated[list[Literal["ES256", "RS256", "EdDSA"]], NoDecode] = [
        "ES256"
    ]

    KEY_API_BREVO: SecretStr = SecretStr("")
    # Expéditeur validé dans Brevo. Vide en local : l'e-mail est écrit dans les logs.
    EMAIL_FROM: str = ""
    EMAIL_FROM_NAME: str = "NEEM STUDIO"

    # Stockage des fichiers. « supabase » : API Storage de Supabase (SUPABASE_URL + clé secrète) ;
    # « s3 » : tout service compatible S3 (Cloudflare R2, AWS S3, Supabase en mode S3).
    STORAGE_BACKEND: Literal["supabase", "s3"] = "supabase"
    STORAGE_BUCKET: str = "media"  # privé : médias des clients
    STORAGE_PUBLIC_BUCKET: str = "catalog"  # public : visuels du catalogue
    S3_ENDPOINT_URL: str = ""
    S3_REGION: str = "auto"
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: SecretStr = SecretStr("")
    # Adresse publique du bucket public en mode S3 (ex. domaine R2) ; vide = non disponible.
    S3_PUBLIC_BASE_URL: str = ""

    # Passerelle IA. « fake » : médias d'exemple, sans réseau ni dépense ; interdit en production.
    AI_PROVIDER_MODE: Literal["fake", "real"] = "fake"
    AI_FAKE_DELAY_S: float = Field(default=2.0, ge=0)
    AI_FAKE_FAIL_RATE: float = Field(default=0.0, ge=0, le=1)
    # Clé de chaque agrégateur décrit dans ai_gateway/aggregators/ : AI_KEYS__<NOM>=…
    AI_KEYS: dict[str, SecretStr] = {}
    # Voix : « <agrégateur>:<modèle> », ex. elevenlabs:eleven_multilingual_v2
    AI_TTS: str = ""

    # Secret de signature des webhooks de chaque agrégateur : AI_WEBHOOK_SECRETS__<NOM>=…
    AI_WEBHOOK_SECRETS: dict[str, SecretStr] = {}
    # Lecture des pages produit hors Shopify. Vide : saisie à la main (mode fake : page d'exemple).
    FIRECRAWL_API_KEY: SecretStr | None = None
    # Prix d'un crédit Firecrawl en dollars (dépend du plan) : coût réel noté sur le job.
    FIRECRAWL_CREDIT_USD: Decimal = Field(default=Decimal("0.0053"), ge=0)
    # Boutique Shopify qui refuse les programmes (403, 429) : lecture par un vrai Chromium
    # (Playwright), avant Firecrawl. Navigateurs simultanés par worker (~300 Mo chacun).
    BROWSER_FALLBACK: bool = True
    BROWSER_CONCURRENCY: int = Field(default=2, ge=1)

    # Adresse publique de l'API, donnée aux agrégateurs. Vide : pas de webhook, on les interroge.
    API_PUBLIC_URL: str = ""

    # Tâches de fond : jobs traités en même temps par un worker, et montages FFmpeg simultanés
    # tous workers confondus.
    WORKER_CONCURRENCY: int = Field(default=8, ge=1)
    FFMPEG_CONCURRENCY: int = Field(default=2, ge=1)
    # Exécute les tâches Celery dans l'API au lieu de Redis + worker (développement sans Redis).
    CELERY_TASK_ALWAYS_EAGER: bool = False

    # Crédits offerts à l'espace personnel d'un nouveau compte (les autres espaces partent de 0).
    WELCOME_CREDITS: int = Field(default=50, ge=0)
    # Prix client d'un modèle : coût chez le fournisseur (dollars) x marge / valeur d'un crédit.
    # Après un changement, relancer scripts/seed_catalog.py.
    CREDIT_MARGIN: Decimal = Field(default=Decimal(2), gt=0)
    CREDIT_VALUE_USD: Decimal = Field(default=Decimal("0.05"), gt=0)

    # Adresse publique du frontend, pour les liens envoyés par e-mail.
    APP_URL: str = "http://localhost:5173"

    # Liste séparée par des virgules : "http://localhost:5173,https://app.neem.studio"
    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    @field_validator("CORS_ORIGINS", "SUPABASE_JWT_ALGORITHMS", mode="before")
    @classmethod
    def _split_commas(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @property
    def jwt_issuer(self) -> str:
        return self.SUPABASE_JWT_ISSUER or f"{self.SUPABASE_URL.rstrip('/')}/auth/v1"

    @property
    def jwks_url(self) -> str:
        return self.SUPABASE_JWKS_URL or f"{self.jwt_issuer}/.well-known/jwks.json"

    @property
    def is_production(self) -> bool:
        return self.ENV == "production"

    @property
    def model_environment(self) -> Literal["development", "production"]:
        """Quels modèles d'IA proposer : hors production, les moins chers (data/models.yaml)."""
        return "production" if self.is_production else "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
