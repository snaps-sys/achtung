from __future__ import annotations

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry, StaticPool


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str) -> Engine:
    if database_url.startswith("sqlite"):
        is_memory = database_url in ("sqlite://", "sqlite:///:memory:")
        kwargs: dict[str, object] = {"connect_args": {"check_same_thread": False}}
        if is_memory:
            # one shared connection keeps :memory: alive across fastapi worker threads.
            kwargs["poolclass"] = StaticPool

        engine = create_engine(database_url, **kwargs)

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn: DBAPIConnection, _record: ConnectionPoolEntry) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON;")
            if not is_memory:
                # wal stops readers from blocking writers, costs -wal/-shm sidecars, breaks on nfs.
                cur.execute("PRAGMA journal_mode=WAL;")
                cur.execute("PRAGMA synchronous=NORMAL;")
                cur.execute("PRAGMA busy_timeout=5000;")
            cur.close()

        return engine
    return create_engine(database_url, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    # keep attributes alive after commit so pydantic serializes outside session scope.
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
