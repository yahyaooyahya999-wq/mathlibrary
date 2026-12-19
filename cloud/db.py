"""Database layer for the public EduNex site.

Uses SQLAlchemy so the same code runs on SQLite (tests / small setups) and
PostgreSQL (recommended production database, hosted on the server or a managed
provider). The database is never exposed publicly: only the web app talks to it.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from flask import g
from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    Integer,
    LargeBinary,
    String,
    Text,
    create_engine,
    event,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, scoped_session, sessionmaker


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    chapter: Mapped[str] = mapped_column(String(400), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(400), nullable=False)
    filename: Mapped[str] = mapped_column(String(400), nullable=False)
    rel_path: Mapped[str] = mapped_column(String(1200), unique=True, nullable=False)
    size: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    mtime: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    level: Mapped[str] = mapped_column(String(40), default="tronc-commun", index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, index=True, nullable=False
    )


class PdfObject(Base):
    """A stored PDF when STORAGE_BACKEND=db (no object-storage account).

    Only the metadata lives here; the bytes are split into 1 MiB rows in
    ``pdf_chunks`` so a Range request only reads the chunks it needs.
    """

    __tablename__ = "pdf_objects"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    size: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class PdfChunk(Base):
    __tablename__ = "pdf_chunks"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    idx: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")


class LogEntry(Base):
    __tablename__ = "sync_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True, nullable=False)
    level: Mapped[str] = mapped_column(String(20), default="info", nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)


engine = None
SessionLocal: Optional[scoped_session] = None


def normalize_database_url(url: str) -> str:
    """Point PostgreSQL URLs at the installed psycopg 3 driver.

    Hosting providers (Render, Heroku, Railway...) expose ``postgres://`` or
    ``postgresql://`` URLs. SQLAlchemy would then look for psycopg2, which we
    do not install, so the driver is made explicit.
    """
    url = (url or "").strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _make_engine(url: str):
    url = normalize_database_url(url)
    kwargs = {"pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        # Allow use from Flask's threaded development server and tests.
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        if url.startswith("sqlite:///") and ":memory:" not in url:
            db_path = Path(url.replace("sqlite:///", "", 1))
            db_path.parent.mkdir(parents=True, exist_ok=True)
    elif url.startswith("postgresql"):
        # Serverless databases (Neon, Supabase) close idle connections.
        kwargs["pool_recycle"] = 280
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - driver specific
            try:
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA busy_timeout=30000")
                cur.close()
            except Exception:
                pass
    return eng


def init_engine(url: str):
    global engine, SessionLocal
    engine = _make_engine(url)
    SessionLocal = scoped_session(
        sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
    )
    return engine


def _ensure_column(conn, table: str, column: str, ddl: str):
    # lightweight additive migration (SQLite/Postgres)
    try:
        if conn.dialect.name == 'sqlite':
            rows = conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()
            names = {r[1] for r in rows}
        else:
            rows = conn.exec_driver_sql(
                "SELECT column_name FROM information_schema.columns WHERE table_name=%s",
                (table,),
            ).fetchall()
            names = {r[0] for r in rows}
        if column not in names:
            conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {ddl}")
    except Exception:
        # best-effort; app can still run on fresh DBs
        pass


def init_db(url: str):
    init_engine(url)
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        _ensure_column(conn, 'documents', 'level', "level VARCHAR(40) NOT NULL DEFAULT 'tronc-commun'")


def get_db() -> Session:
    if "db_session" not in g:
        if SessionLocal is None:
            raise RuntimeError("Database is not initialised")
        g.db_session = SessionLocal()
    return g.db_session


def close_db(_exc=None):
    session = g.pop("db_session", None)
    if session is not None:
        session.close()
    if SessionLocal is not None:
        SessionLocal.remove()


@contextmanager
def session_scope():
    """Standalone session for CLI/tests (not tied to a Flask request)."""
    if SessionLocal is None:
        raise RuntimeError("Database is not initialised")
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_setting(session: Session, key: str, default: str = ""):
    row = session.get(Setting, key)
    return row.value if row else default


def set_setting(session: Session, key: str, value: str):
    row = session.get(Setting, key)
    if row is None:
        session.add(Setting(key=key, value=value))
    else:
        row.value = value


def add_log(session: Session, level: str, message: str, retention: int = 2000):
    session.add(LogEntry(level=level[:20], message=message[:2000]))
    session.flush()
    # Keep the table bounded without expensive COUNT on every insert.
    if retention > 0:
        session.execute(
            select(LogEntry.id).order_by(LogEntry.id.desc()).offset(retention).limit(1)
        )
        cutoff = session.execute(
            select(LogEntry.id).order_by(LogEntry.id.desc()).offset(retention).limit(1)
        ).scalar()
        if cutoff:
            session.query(LogEntry).filter(LogEntry.id < cutoff).delete(synchronize_session=False)
