"""Runtime configuration.

Every value comes from the environment so the same image runs locally, on Render,
or against a mounted persistent volume without code changes.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
REPO_DIR = BACKEND_DIR.parent


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


# Models the app will use, most preferred first. The first entry that the
# supplied Groq key actually exposes is selected at runtime; GROQ_MODEL pins one.
DEFAULT_MODEL_PREFERENCE = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
    "llama-3.1-8b-instant",
]


@dataclass(frozen=True)
class Settings:
    # --- storage -----------------------------------------------------------
    data_dir: Path = field(default_factory=lambda: Path(
        os.environ.get("DATA_DIR") or (BACKEND_DIR / "data")
    ).expanduser().resolve())
    # Set DURABLE_STORAGE=1 when data_dir lives on a mounted disk or network
    # volume. Reported by /api/health so the UI never claims more than it has.
    durable_storage: bool = field(default_factory=lambda: _env_bool("DURABLE_STORAGE", False))
    # Postgres connection string. When set, the app stores everything there
    # (with pgvector for the term vectors) instead of in local SQLite.
    database_url: str = field(default_factory=lambda: os.environ.get("DATABASE_URL", "").strip())
    seed_on_startup: bool = field(default_factory=lambda: _env_bool("SEED_ON_STARTUP", True))

    # --- LLM ---------------------------------------------------------------
    groq_api_key: str = field(default_factory=lambda: os.environ.get("GROQ_API_KEY", "").strip())
    groq_model: str = field(default_factory=lambda: os.environ.get("GROQ_MODEL", "").strip())
    model_preference: list[str] = field(
        default_factory=lambda: _env_list("GROQ_MODEL_PREFERENCE", DEFAULT_MODEL_PREFERENCE)
    )
    groq_timeout_seconds: int = field(default_factory=lambda: _env_int("GROQ_TIMEOUT_SECONDS", 60))
    answer_max_tokens: int = field(default_factory=lambda: _env_int("ANSWER_MAX_TOKENS", 1200))

    # --- API ---------------------------------------------------------------
    allowed_origins: list[str] = field(default_factory=lambda: _env_list("ALLOWED_ORIGINS", ["*"]))
    max_upload_mb: int = field(default_factory=lambda: _env_int("MAX_UPLOAD_MB", 10))
    retrieval_top_k: int = field(default_factory=lambda: _env_int("RETRIEVAL_TOP_K", 6))
    max_batch_documents: int = field(default_factory=lambda: _env_int("MAX_BATCH_DOCUMENTS", 500))
    # Public-API guards. 0 disables the window entirely (used by the tests).
    rate_limit_per_minute: int = field(default_factory=lambda: _env_int("RATE_LIMIT_PER_MINUTE", 120))
    expensive_rate_limit_per_minute: int = field(
        default_factory=lambda: _env_int("EXPENSIVE_RATE_LIMIT_PER_MINUTE", 12)
    )
    # Which embedder produces the vectors: "hashed" (shipped, no dependency) or "bge" (a real
    # model, measured better, about 240 MB resident). The default stays hashed until the app
    # path reproduces the standalone measurement.
    # While the embedding model is resident, an ingest above this size is refused with a 503
    # rather than risking the instance being killed mid-write. 0 disables the guard.
    ingest_max_mb_with_model: int = field(
        default_factory=lambda: _env_int("INGEST_MAX_MB_WITH_MODEL", 2)
    )
    embedding_backend: str = field(default_factory=lambda: os.environ.get("EMBEDDING_BACKEND", "hashed").strip() or "hashed")
    # The whole instance's allowance of model calls per hour, across every caller. A per-IP
    # window cannot stop a script with many addresses; this can. 0 disables it (tests).
    global_model_calls_per_hour: int = field(
        default_factory=lambda: _env_int("GLOBAL_MODEL_CALLS_PER_HOUR", 300)
    )
    # When set, the model-calling and index-writing endpoints require this key.
    api_key: str = field(default_factory=lambda: os.environ.get("API_KEY", "").strip())
    # Sharing: signed expiring links, no accounts. "link" mints a token per grant and honours
    # it until it expires or is revoked; "closed" refuses to mint at all. A value this app
    # does not know falls closed.
    sharing_mode: str = field(
        default_factory=lambda: (os.environ.get("SHARING_MODE", "link").strip().lower() or "link")
    )
    share_link_ttl_hours: int = field(
        default_factory=lambda: _env_int("SHARE_LINK_TTL_HOURS", 168)
    )
    chunk_size: int = field(default_factory=lambda: _env_int("CHUNK_SIZE", 900))
    chunk_overlap: int = field(default_factory=lambda: _env_int("CHUNK_OVERLAP", 150))
    # Uploads at or above this size are indexed in the background and reported as
    # queued, so a large file does not hold the request open.
    background_ingest_kb: int = field(default_factory=lambda: _env_int("BACKGROUND_INGEST_KB", 256))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "prodintel.sqlite3"

    @property
    def backend(self) -> str:
        return "postgres" if self.database_url else "sqlite"

    def _masked_database(self) -> str:
        """Host and database only: never the password, never the user."""
        url = self.database_url
        try:
            from urllib.parse import urlsplit
            parts = urlsplit(url)
            host = parts.hostname or ""
            port = f":{parts.port}" if parts.port else ""
            database = (parts.path or "").lstrip("/")
            return f"{host}{port}/{database}"
        except Exception:
            return "configured"

    def storage_report(self) -> dict:
        """What the API is allowed to claim about durability."""
        on_render = bool(os.environ.get("RENDER"))
        if self.database_url:
            return {
                "mode": "durable",
                "backend": "postgres",
                "path": self._masked_database(),
                "db_path": self._masked_database(),
                "durable": True,
                "note": (
                    "Documents, vectors and history live in Postgres (pgvector) and "
                    "survive restarts and redeploys of this instance."
                ),
            }
        mode = "durable" if self.durable_storage else "ephemeral"
        if mode == "durable":
            note = "Data directory is on persistent storage and survives restarts."
        elif on_render:
            note = (
                "Running on an instance filesystem that is wiped when the service "
                "spins down. Uploaded documents do not survive a restart; the "
                "bundled sample corpus is re-seeded automatically."
            )
        else:
            note = (
                "Local development directory. Set DATA_DIR (and DURABLE_STORAGE=1 "
                "when it is a mounted volume) to keep uploads across restarts."
            )
        return {
            "mode": mode,
            "backend": "sqlite",
            "path": str(self.data_dir),
            "db_path": str(self.db_path),
            "durable": self.durable_storage,
            "note": note,
        }


settings = Settings()
