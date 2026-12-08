import pytest

from app.core.config import Settings


def test_cors_origins_accepts_comma_separated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:5173, https://app.neem.studio")
    settings = Settings(_env_file=None)
    assert settings.CORS_ORIGINS == ["http://localhost:5173", "https://app.neem.studio"]
