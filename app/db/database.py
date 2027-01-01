"""Async SQLAlchemy engine and session management.

Works with PostgreSQL (asyncpg), MySQL (aiomysql), and SQLite (aiosqlite)
depending on DATABASE_URL; see app/core/database_url.py.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

_url = settings.database_url
_engine_kwargs: dict[str, Any] = {"echo": settings.debug, "pool_pre_ping": True}
if _url.get_backend_name() != "sqlite":
    _engine_kwargs.update(
        pool_recycle=settings.db_pool_recycle_seconds,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )

engine: AsyncEngine = create_async_engine(_url, **_engine_kwargs)

AsyncSessionFactory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Yield one request-scoped session and roll it back on failures."""
    async with AsyncSessionFactory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    """Close all pooled database connections during application shutdown."""
    await engine.dispose()
