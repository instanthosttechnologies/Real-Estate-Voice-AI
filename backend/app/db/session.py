from typing import Generator, AsyncGenerator
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.core.config import settings

# Synchronous engine for robust, thread-safe fast operations & ingestion
sync_db_url = settings.DATABASE_URL
if "postgresql+asyncpg" in sync_db_url:
    sync_db_url = sync_db_url.replace("postgresql+asyncpg", "postgresql+psycopg2")

sync_connect_args = {}
sync_pool_kwargs = {}
_is_sqlite = "sqlite" in sync_db_url
_is_memory_sqlite = sync_db_url.endswith(":memory:") or sync_db_url in ("sqlite://", "sqlite+pysqlite://")
if _is_sqlite:
    sync_connect_args["check_same_thread"] = False
    sync_connect_args["timeout"] = 30
    if _is_memory_sqlite:
        sync_pool_kwargs["poolclass"] = StaticPool

sync_engine = create_engine(
    sync_db_url,
    connect_args=sync_connect_args,
    **sync_pool_kwargs
)

if _is_sqlite and not _is_memory_sqlite:
    @event.listens_for(sync_engine, "connect")
    def _configure_sqlite_pragmas(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
        except Exception:
            pass
        finally:
            cursor.close()

SessionLocal = sessionmaker(
    bind=sync_engine,
    autocommit=False,
    autoflush=False
)


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields a synchronous database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
