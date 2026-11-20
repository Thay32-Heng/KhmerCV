"""SQLite database wiring for the local KhmerCV backend."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


_engine_options: dict = {"echo": False, "future": True, "pool_pre_ping": True}
if settings.uses_postgres:
    # Serverless functions open short-lived connections; keep the pool small and
    # let the host's pooler do the heavy lifting.
    _engine_options.update(pool_size=2, max_overflow=3, pool_recycle=280)
else:
    _engine_options["connect_args"] = {"check_same_thread": False}

engine = create_engine(settings.database_url, **_engine_options)


if not settings.uses_postgres:

    @event.listens_for(engine, "connect")
    def _enable_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def init_db() -> None:
    """Create tables and apply the small, idempotent schema additions.

    The app started as a single-user local tool, so existing SQLite databases
    predate multi-user columns. ``ensure_schema`` adds them in place instead of
    requiring a dump/restore.
    """
    from . import models  # noqa: F401  (registers the mappers)

    Base.metadata.create_all(bind=engine)
    from .migrate import ensure_schema

    ensure_schema(engine)


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
