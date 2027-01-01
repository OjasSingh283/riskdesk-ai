"""Normalize DATABASE_URL values to async SQLAlchemy drivers.

Supported inputs:
- postgresql:// or postgres://  -> postgresql+asyncpg://
- mysql://                       -> mysql+aiomysql://
- sqlite://                      -> sqlite+aiosqlite://
URLs that already name an async driver are returned unchanged.
"""
from __future__ import annotations

_DRIVER_MAP = {
    "postgres": "postgresql+asyncpg",
    "postgresql": "postgresql+asyncpg",
    "mysql": "mysql+aiomysql",
    "sqlite": "sqlite+aiosqlite",
}


def normalize_database_url(raw: str) -> str:
    value = raw.strip()
    if not value:
        raise ValueError("DATABASE_URL must not be empty")
    if "://" not in value:
        raise ValueError("DATABASE_URL must include a scheme, e.g. postgresql://...")
    scheme, rest = value.split("://", 1)
    scheme = scheme.lower()
    if "+" in scheme:  # already driver-qualified, e.g. postgresql+asyncpg
        return value
    driver = _DRIVER_MAP.get(scheme)
    if driver is None:
        raise ValueError(f"Unsupported DATABASE_URL scheme: {scheme!r}")
    return f"{driver}://{rest}"


def database_backend(url: str) -> str:
    """Return the backend name (postgresql/mysql/sqlite) for a normalized URL."""
    scheme = url.split("://", 1)[0].lower()
    return scheme.split("+", 1)[0]
