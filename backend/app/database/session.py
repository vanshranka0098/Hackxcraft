"""
MargDarshak Backend - Database Session & Engine Management

Provides SQLAlchemy engine creation, automatic table initialization,
and FastAPI dependency injection for database sessions.
"""

from __future__ import annotations

from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.database.models import Base

_ENGINE_CACHE: dict[str, Engine] = {}
_SESSIONMAKER_CACHE: dict[str, sessionmaker[Session]] = {}


def get_engine(database_url: str | None = None) -> Engine:
    """Return or create a SQLAlchemy Engine for the configured database URL."""
    url = database_url or get_settings().database_url
    if url in _ENGINE_CACHE:
        return _ENGINE_CACHE[url]

    if url.startswith("sqlite"):
        is_memory = ":memory:" in url
        connect_args = {"check_same_thread": False}
        if is_memory:
            engine = create_engine(
                url,
                connect_args=connect_args,
                poolclass=StaticPool,
                future=True,
            )
        else:
            engine = create_engine(
                url,
                connect_args=connect_args,
                future=True,
            )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.close()
    else:
        engine = create_engine(url, pool_pre_ping=True, future=True)

    _ENGINE_CACHE[url] = engine
    _SESSIONMAKER_CACHE[url] = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    return engine


def init_db(database_url: str | None = None) -> Engine:
    """Ensure all database tables and indices exist."""
    engine = get_engine(database_url)
    Base.metadata.create_all(bind=engine)
    return engine


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    """Return the sessionmaker bound to the active database URL."""
    url = database_url or get_settings().database_url
    if url not in _SESSIONMAKER_CACHE:
        get_engine(url)
    return _SESSIONMAKER_CACHE[url]


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def reset_engine_cache() -> None:
    """Dispose cached engines (useful for isolated unit test suites)."""
    for eng in _ENGINE_CACHE.values():
        eng.dispose()
    _ENGINE_CACHE.clear()
    _SESSIONMAKER_CACHE.clear()
