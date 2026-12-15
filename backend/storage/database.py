"""One SQLAlchemy engine per process, built from DATABASE_URL."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url


def normalise_url(url: str) -> str:
    """Use the psycopg 3 driver for Postgres URLs written the usual ways (postgres://, postgresql://)."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def build_engine(url: str) -> Engine:
    url = normalise_url(url)
    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite":
        if parsed.database and parsed.database != ":memory:":
            Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        # FastAPI runs sync handlers on a thread pool.
        return create_engine(url, connect_args={"check_same_thread": False})
    # pool_pre_ping drops connections a managed Postgres closed while idle.
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)
