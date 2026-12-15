"""Deployment settings, read from the environment or backend/.env (real environment variables win).

    PRUDEX_ENV         "development" (default) or "production"
    ALLOWED_ORIGINS    comma-separated browser origins for CORS
    PRUDEX_API_KEY     shared secret every model-calling route requires (X-API-Key header)
    DATABASE_URL       SQLAlchemy URL for saved boards; Postgres in production,
                       a local SQLite file when unset

In production a missing PRUDEX_API_KEY or DATABASE_URL is a startup error, so a
misconfigured deploy fails loudly instead of running open or losing boards.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BACKEND_DIR / ".env"
DEFAULT_ORIGINS = ("http://localhost:3000", "http://localhost:3001")
DEFAULT_SQLITE_PATH = BACKEND_DIR / "data" / "prudex.db"


def read_env_file(path: Path = ENV_PATH) -> dict[str, str]:
    """KEY=value lines of backend/.env, read on every call so edits apply without a restart."""
    values: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
    return values


def env_value(key: str, default: str = "", *, file_values: dict[str, str] | None = None) -> str:
    """A setting from the real environment first, then backend/.env, then the default."""
    if os.environ.get(key):
        return os.environ[key]
    values = read_env_file() if file_values is None else file_values
    return values.get(key) or default


def _split_origins(raw: str) -> tuple[str, ...]:
    return tuple(origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip())


@dataclass(frozen=True)
class Settings:
    environment: str
    allowed_origins: tuple[str, ...]
    api_key: str
    database_url: str

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


class SettingsError(RuntimeError):
    """The deployment is missing a setting it cannot run without."""


def load_settings() -> Settings:
    file_values = read_env_file()
    environment = env_value("PRUDEX_ENV", "development", file_values=file_values).strip().lower()
    origins = _split_origins(env_value("ALLOWED_ORIGINS", "", file_values=file_values)) or DEFAULT_ORIGINS
    settings = Settings(
        environment=environment,
        allowed_origins=origins,
        api_key=env_value("PRUDEX_API_KEY", "", file_values=file_values),
        database_url=env_value("DATABASE_URL", "", file_values=file_values) or f"sqlite:///{DEFAULT_SQLITE_PATH}",
    )
    if settings.is_production:
        missing = [name for name, value in (("PRUDEX_API_KEY", settings.api_key),
                                            ("DATABASE_URL", env_value("DATABASE_URL", "", file_values=file_values)))
                   if not value]
        if missing:
            raise SettingsError(f"PRUDEX_ENV=production needs {', '.join(missing)}.")
        if "*" in settings.allowed_origins:
            raise SettingsError("ALLOWED_ORIGINS cannot be '*' in production.")
    return settings
