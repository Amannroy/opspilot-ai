"""Application settings, loaded from environment variables (or the repo-root .env locally).

Keeping all configuration in one typed object means:
- secrets never live in source code,
- a missing/invalid value fails fast at startup instead of deep inside a request.
"""

from functools import lru_cache
from pathlib import Path
from typing import Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> parents[3] is the repository root, where .env lives.
# The absolute path means it works no matter which folder you run commands from.
# In deployment there is no .env file; real environment variables are used instead.
ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_ENV_FILE, extra="ignore")

    app_name: str = "OpsPilot AI"
    app_env: str = "development"
    app_version: str = "0.1.0"

    # Optional at import time so that code which does not need the database
    # (e.g. /health) still works; get_engine() raises a clear error if missing.
    database_url: str | None = None

    # --- Security ---
    # Signs session cookies. Required, no default: the app refuses to start without it.
    # SecretStr hides the value if settings are ever printed or logged.
    secret_key: SecretStr = Field(min_length=32)
    # Secure cookies are only sent over HTTPS. Must be true in production.
    cookie_secure: bool = False
    session_max_age_hours: int = 24
    guest_session_max_age_hours: int = 2
    # Browser origin allowed to send state-changing requests (CSRF Origin check).
    frontend_origin: str = "http://localhost:3000"
    # Shared secret the Next.js proxy sends on every request (production). When set, requests
    # without it are refused and the client IP comes only from the proxy's header (proxy_trust.py).
    trusted_proxy_secret: SecretStr | None = None
    # Argon2id (19 MiB per hash, see core/security.py): cap simultaneous hashes so bursts fit in 512 MB.
    max_concurrent_password_hashes: int = 2

    # --- LLM (Groq) ---
    # Optional so the app (and mocked tests) run without a key; real LLM calls fail clearly without it.
    groq_api_key: SecretStr | None = None
    # Production Groq model with strict JSON-schema structured output and tool calling.
    groq_model: str = "openai/gpt-oss-120b"
    llm_timeout_seconds: float = 30.0
    llm_max_output_tokens: int = 2048  # includes the model's hidden reasoning tokens
    llm_reasoning_effort: str = "low"  # low = fewer reasoning tokens = less free quota used
    llm_log_token_budget: int = 2000  # max estimated tokens of log lines sent per analysis
    # Free plan: ~8K tokens/minute, but one investigation needs ~13K, so waiting out the per-minute
    # window (retry-after up to ~60 s) is expected. Longer waits fail fast with a clear message.
    llm_max_rate_limit_wait_seconds: float = 60.0

    # --- RAG (Phase 5): local embeddings + embedded Qdrant, all free and in-process ---
    # ONNX Runtime threads for embeddings. Its default is one per VISIBLE core (a container on a
    # 12-core host sees 12, even with a 0.1-CPU quota), each with its own memory: 1 is enough here.
    embedding_threads: int = 1
    embedding_model: str = "BAAI/bge-small-en-v1.5"  # 384-dim, ~67 MB ONNX, MIT licence
    embedding_cache_dir: str = str(BACKEND_DIR / ".cache" / "fastembed")
    qdrant_path: str = ":memory:"  # ":memory:" = rebuilt from the runbooks at startup; or a folder path
    rag_top_k: int = 6  # ~6 x 450 chars of excerpts, about 700 prompt tokens
    rag_min_score: float = 0.60  # below = "not relevant"; calibrated: relevant top hits 0.70-0.83, off-topic <= 0.58
    rag_warmup_on_startup: bool = False  # True in production: load model + index before serving

    # --- Diagnostics (Phase 6): MCP tools ---
    # Time allowed for the MCP subprocess to start and list its tools. 20 s is ample on a full
    # CPU; the Docker image raises it because a 0.1-CPU free host needs ~30-60 s for the imports.
    mcp_startup_timeout_seconds: float = 20.0
    controlled_service_url: str = "http://127.0.0.1:8000"  # fixed target of the ONLY live check (OpsPilot's demo API)

    # --- Investigations (Phase 7): workflow budgets and free-quota protection ---
    investigation_token_budget: int = 30000  # all LLM calls of one investigation (typical use: ~12-16K)
    investigation_timeout_seconds: float = 240.0  # no new agent/LLM call starts after this
    # Threads for sync endpoints and background tasks (Starlette's default is 40). Each busy thread
    # holds request memory, so the 512 MB image lowers it; excess requests wait their turn.
    max_worker_threads: int = 40
    max_concurrent_investigations: int = 1  # 512 MB host: one workflow (and one MCP subprocess) at a time
    user_daily_investigation_limit: int = 10  # per registered user, rolling 24 h
    global_daily_investigation_limit: int = 12  # all users + guests, rolling 24 h (Groq free-plan daily request cap)
    # Daily LLM ledger (llm_usage table), kept ~10% under Groq's free limits for the model
    # (100 requests and 200K tokens per day). Every provider attempt counts, retries and failures
    # included. A new investigation starts only if its WORST case still fits (see llm/ledger.py).
    llm_daily_request_limit: int = 90
    llm_daily_token_limit: int = 180_000
    investigation_max_llm_calls: int = 8  # log 1 + knowledge 1 + diagnostic 4 tool steps + 1 summary + resolution 1

    @field_validator("trusted_proxy_secret", mode="before")
    @classmethod
    def _empty_secret_is_unset(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        if isinstance(value, str) and len(value) < 32:
            raise ValueError("TRUSTED_PROXY_SECRET must be at least 32 characters")
        return value

    @field_validator("groq_api_key", mode="before")
    @classmethod
    def _ignore_placeholder_key(cls, value: object) -> object:
        # Treat the .env.example placeholder (or an empty value) as "not configured".
        if isinstance(value, str) and (not value.strip() or value.startswith("replace-with")):
            return None
        return value

    @model_validator(mode="after")
    def _production_must_use_secure_cookies(self) -> Self:
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be true when APP_ENV=production")
        if self.app_env == "production" and self.trusted_proxy_secret is None:
            raise ValueError("TRUSTED_PROXY_SECRET must be set when APP_ENV=production")
        if self.app_env == "production" and not self.frontend_origin.startswith("https://"):
            raise ValueError("FRONTEND_ORIGIN must be an https:// origin when APP_ENV=production")
        return self


@lru_cache
def get_settings() -> Settings:
    """Create the settings object once and reuse it (cached)."""
    return Settings()
