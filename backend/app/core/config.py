"""Application settings, loaded from environment variables (or the repo-root .env locally).

Keeping all configuration in one typed object means:
- secrets never live in source code,
- a missing/invalid value fails fast at startup instead of deep inside a request.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> parents[3] is the repository root, where .env lives.
# The absolute path means it works no matter which folder you run commands from.
# In deployment there is no .env file; real environment variables are used instead.
ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_ENV_FILE, extra="ignore")

    app_name: str = "OpsPilot AI"
    app_env: str = "development"
    app_version: str = "0.1.0"

    # Optional at import time so that code which does not need the database
    # (e.g. /health) still works; get_engine() raises a clear error if missing.
    database_url: str | None = None


@lru_cache
def get_settings() -> Settings:
    """Create the settings object once and reuse it (cached)."""
    return Settings()
