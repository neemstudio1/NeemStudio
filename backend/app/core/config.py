"""Configuration de l'application, lue depuis les variables d'environnement et le fichier .env."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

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


@lru_cache
def get_settings() -> Settings:
    return Settings()
