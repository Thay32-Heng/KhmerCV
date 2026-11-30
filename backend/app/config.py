"""Local configuration for the KhmerCV backend.

Everything is read from the environment, with safe local defaults. No secret is
stored in source, and the app only ever binds to loopback addresses.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = BACKEND_DIR / "data"

# The Vite/Figma Make dev server serves the existing frontend on :8443. These are
# the only origins allowed by default; extra local ports can be added with
# KHMERCV_ALLOWED_ORIGINS.
DEFAULT_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8443",
    "http://127.0.0.1:8443",
)

# Vercel caps a serverless request body at 4.5 MB, so both stay below it and
# the browser downscales a phone photo before it is sent.
UPLOAD_LIMITS = {
    "photo": 4 * 1024 * 1024,
    "certificate": 4 * 1024 * 1024,
}

ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
ALLOWED_CERTIFICATE_TYPES = {**ALLOWED_IMAGE_TYPES, "application/pdf": ".pdf"}


def _read_env_file(path: Path) -> dict[str, str]:
    """Minimal .env reader: KEY=VALUE lines, # comments, no interpolation."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            values[key] = value
    return values


_ENV_FILE_VALUES = _read_env_file(BACKEND_DIR / ".env")


def env(name: str, default: str) -> str:
    if name in os.environ:
        return os.environ[name]
    return _ENV_FILE_VALUES.get(name, default)


def _as_path(value: str, default: Path) -> Path:
    if not value.strip():
        return default
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = (BACKEND_DIR / path).resolve()
    return path


def _as_timeout(value: str) -> float:
    """Seconds for one provider call; a bad or zero value falls back to 20."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return 20.0
    return seconds if 1.0 <= seconds <= 120.0 else 20.0


def _as_max_tokens(value: str) -> int:
    """Output-token ceiling for one provider call; 4096 unless configured."""
    try:
        tokens = int(value)
    except (TypeError, ValueError):
        return 4096
    return tokens if 256 <= tokens <= 32_000 else 4096


@dataclass(frozen=True)
class Settings:
    db_path: Path
    upload_dir: Path
    allowed_origins: tuple[str, ...]
    host: str
    port: int
    database_url: str
    auth_mode: str
    secret_key: str
    admin_email: str
    admin_password: str
    admin_name: str
    admin_reset: bool
    file_storage: str
    cookie_secure: bool
    supabase_url: str
    supabase_jwt_secret: str
    # Roadmap Step 3. "none" keeps every call offline and inert.
    ai_provider: str
    ai_api_key: str
    ai_base_url: str
    ai_model: str
    ai_timeout: float
    # Output budget per call. A reasoning model spends most of its wall clock
    # here, so an uncapped call can outlive every timeout in the chain.
    ai_max_tokens: int
    # Some OpenAI-compatible providers (Gemini) answer a JSON task with reasoning
    # prose unless this is lowered. Empty means "send nothing".
    ai_reasoning_effort: str
    # Free tiers return 503 "high demand" without warning. A second model turns a
    # dead request into a slower one instead of a failed import.
    ai_fallback_model: str
    # Canva Connect: empty until the integration is created in Canva.
    canva_client_id: str
    canva_client_secret: str
    canva_redirect_uri: str
    # Canva refuses a draft app for every account but its owner, so one
    # connected account for the whole deployment is the default. Set
    # CANVA_SHARED_ACCOUNT=0 once the app is published and each volunteer
    # should connect their own Canva.
    canva_shared_account: bool
    # Where the browser app lives, so a Canva redirect can offer "back to the app".
    app_url: str

    @property
    def uses_postgres(self) -> bool:
        # Checked after the driver rewrite, so the +psycopg variant counts too.
        return self.database_url.startswith(
            ("postgres://", "postgresql://", "postgresql+psycopg://")
        )

    @property
    def auth_enabled(self) -> bool:
        return self.auth_mode not in {"off", "disabled"}

    @property
    def supabase_mode(self) -> bool:
        return self.auth_mode == "supabase"


def load_settings() -> Settings:
    origins_raw = env(
        "KHMERCV_ALLOWED_ORIGINS",
        ",".join(DEFAULT_ORIGINS),
    )
    origins = tuple(
        origin.strip().rstrip("/") for origin in origins_raw.split(",") if origin.strip()
    )
    db_path = _as_path(env("KHMERCV_DB_PATH", ""), DEFAULT_DATA_DIR / "khmercv.sqlite3")
    database_url = env("DATABASE_URL", "").strip() or f"sqlite:///{db_path}"
    # Postgres URLs from hosts often start with postgres://; SQLAlchemy needs the
    # explicit driver name.
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    file_storage = env("KHMERCV_FILE_STORAGE", "").strip().lower()
    if not file_storage:
        # Cloud deployments cannot write to the bundle filesystem; keep uploads
        # in the database unless a directory is explicitly configured.
        file_storage = "db" if database_url.startswith("postgresql") else "local"

    return Settings(
        db_path=db_path,
        upload_dir=_as_path(env("KHMERCV_UPLOAD_DIR", ""), DEFAULT_DATA_DIR / "uploads"),
        allowed_origins=origins or DEFAULT_ORIGINS,
        # Loopback only for local runs. Vercel imports the ASGI app directly, so
        # this value is never used there.
        host="127.0.0.1",
        port=int(env("KHMERCV_PORT", "8000")),
        database_url=database_url,
        auth_mode=env("KHMERCV_AUTH_MODE", "local").strip().lower(),
        secret_key=env("KHMERCV_SECRET_KEY", "").strip(),
        admin_email=env("KHMERCV_ADMIN_EMAIL", "admin@khmercv.local").strip().lower(),
        admin_password=env("KHMERCV_ADMIN_PASSWORD", ""),
        admin_name=env("KHMERCV_ADMIN_NAME", "Administrator").strip(),
        admin_reset=env("KHMERCV_ADMIN_RESET", "").strip() == "1",
        file_storage=file_storage,
        cookie_secure=env("KHMERCV_COOKIE_SECURE", "").strip() == "1",
        supabase_url=env("SUPABASE_URL", "").strip(),
        supabase_jwt_secret=env("SUPABASE_JWT_SECRET", "").strip(),
        ai_provider=env("KHMERCV_AI_PROVIDER", "none").strip().lower(),
        ai_api_key=env("KHMERCV_AI_API_KEY", "").strip().strip('"').strip("'"),
        ai_base_url=env("KHMERCV_AI_BASE_URL", "").strip().strip('"').strip("'"),
        ai_model=env("KHMERCV_AI_MODEL", "").strip().strip('"').strip("'"),
        ai_timeout=_as_timeout(env("KHMERCV_AI_TIMEOUT", "")),
        ai_max_tokens=_as_max_tokens(env("KHMERCV_AI_MAX_TOKENS", "")),
        ai_reasoning_effort=env("KHMERCV_AI_REASONING_EFFORT", "").strip().lower(),
        ai_fallback_model=env("KHMERCV_AI_FALLBACK_MODEL", "").strip(),
        canva_client_id=env("CANVA_CLIENT_ID", "").strip(),
        canva_client_secret=env("CANVA_CLIENT_SECRET", "").strip(),
        canva_redirect_uri=env(
            "CANVA_REDIRECT_URI",
            "https://khmercv-volunteer-api.vercel.app/api/canva/callback",
        ).strip(),
        canva_shared_account=env("CANVA_SHARED_ACCOUNT", "1").strip().lower()
        not in {"0", "false", "no", "off"},
        app_url=env(
            "KHMERCV_APP_URL",
            "https://khmercv-volunteer-app.vercel.app",
        ).strip().rstrip("/"),
    )


settings = load_settings()
if not settings.uses_postgres:
    # A hosted bundle filesystem is read-only, and neither path is used when a
    # Postgres DATABASE_URL is configured.
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
