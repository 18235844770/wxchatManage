from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import database_path, get_settings
from app.models.tables import Base

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
write_lock = threading.RLock()
cancel_events: dict[str, threading.Event] = {}

FTS_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    message_id UNINDEXED,
    group_id UNINDEXED,
    body,
    tokenize = 'unicode61 remove_diacritics 2'
)
"""


def _apply_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


def sqlite_url() -> str:
    return "sqlite:///" + database_path().resolve().as_posix()


def get_engine() -> Engine:
    global _engine, _session_factory
    if _engine is None:
        _engine = create_engine(sqlite_url(), connect_args={"check_same_thread": False})
        event.listen(_engine, "connect", _apply_pragmas)
        _session_factory = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def SessionLocal() -> Session:
    get_engine()
    assert _session_factory is not None
    return _session_factory()


def reset_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
    cancel_events.clear()


def create_schema(connection: Connection) -> None:
    connection.execute(text("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(bind=connection)
    connection.execute(text(FTS_SQL))


def init_db() -> None:
    engine = get_engine()
    with engine.begin() as connection:
        create_schema(connection)


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def scheduler_enabled() -> bool:
    return get_settings().scheduler
