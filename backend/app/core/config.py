"""Application settings, loaded from environment variables (or backend/.env locally).

Keeping all configuration in one typed object means:
- secrets never live in source code,
- a missing/invalid value fails fast at startup instead of deep inside a request.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "OpsPilot AI"
    app_env: str = "development"
    app_version: str = "0.1.0"


@lru_cache
def get_settings() -> Settings:
    """Create the settings object once and reuse it (cached)."""
    return Settings()
