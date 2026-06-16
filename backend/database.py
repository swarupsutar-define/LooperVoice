import logging
import sys
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from config import settings

logger = logging.getLogger(__name__)

_engine: AsyncEngine | None = None
_AsyncSessionLocal: async_sessionmaker[AsyncSession] | None = None


class Base(DeclarativeBase):
    pass


def _sanitise_db_url(url: str) -> str:
    """Convert postgresql:// to postgresql+asyncpg:// if needed."""
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


def _validate_startup() -> None:
    if not settings.DATABASE_URL:
        logger.error("DATABASE_URL is not set — cannot start. Set it in .env before running the server.")
        sys.exit(1)
    if not settings.DASHBOARD_JWT_SECRET:
        logger.error("DASHBOARD_JWT_SECRET is not set — cannot start. Set it in .env before running the server.")
        sys.exit(1)


def init_db() -> None:
    global _engine, _AsyncSessionLocal
    _validate_startup()
    url = _sanitise_db_url(settings.DATABASE_URL)
    connect_args = {"ssl": "require"} if settings.DB_SSL_REQUIRED else {}
    try:
        _engine = create_async_engine(
            url,
            pool_size=5,
            max_overflow=10,
            pool_pre_ping=True,
            pool_recycle=1800,
            echo=False,
            connect_args=connect_args,
        )
        _AsyncSessionLocal = async_sessionmaker(
            _engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        logger.info("Database engine initialised")
    except Exception as e:
        logger.error("Failed to create database engine: %s", e)
        sys.exit(1)


async def close_db() -> None:
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    if _AsyncSessionLocal is None:
        raise RuntimeError("Database not initialised — call init_db() first")
    return _AsyncSessionLocal


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    if _AsyncSessionLocal is None:
        raise RuntimeError("Database not initialised — call init_db() first")
    async with _AsyncSessionLocal() as session:
        yield session
