"""MySQL-only SQLAlchemy engine, session factory and schema bootstrap."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import settings


def utcnow() -> datetime:
    """Naive UTC timestamp suitable for MySQL DATETIME columns."""

    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_mysql_url(url: str) -> str:
    """Validate that DATABASE_URL points at MySQL through PyMySQL."""

    if not url or not isinstance(url, str):
        raise ValueError("DATABASE_URL must be configured for MySQL.")
    value = url.strip()
    if value.startswith("mysql://"):
        value = "mysql+pymysql://" + value[len("mysql://") :]
    if not value.startswith("mysql+pymysql://"):
        raise ValueError(
            "Urban Eye only supports MySQL via PyMySQL "
            "(DATABASE_URL must start with 'mysql+pymysql://')."
        )
    return value


class Base(DeclarativeBase):
    pass


DATABASE_URL = normalize_mysql_url(settings.DATABASE_URL)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=3600,
    pool_size=10,
    max_overflow=20,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


DEFAULT_DEPARTMENTS = (
    "Public Works Department",
    "Road Maintenance Authority",
    "Traffic Engineering Cell",
    "Municipal Drainage Department",
)


def init_db(db_engine=engine) -> None:
    """Create missing tables and seed reference departments (idempotent)."""

    # Import models so every mapper is registered on Base.metadata.
    from backend import models  # noqa: F401
    from backend.models.department import Department

    Base.metadata.create_all(bind=db_engine)
    inspector = inspect(db_engine)
    if "uploaded_videos" in inspector.get_table_names():
        existing_cols = {col["name"] for col in inspector.get_columns("uploaded_videos")}
        with db_engine.begin() as conn:
            if "latitude" not in existing_cols:
                conn.execute(text("ALTER TABLE uploaded_videos ADD COLUMN latitude DOUBLE NULL"))
            if "longitude" not in existing_cols:
                conn.execute(text("ALTER TABLE uploaded_videos ADD COLUMN longitude DOUBLE NULL"))
    session_factory = sessionmaker(bind=db_engine, autocommit=False, autoflush=False)
    with session_factory() as db:
        existing = {row[0] for row in db.query(Department.department_name).all()}
        for name in DEFAULT_DEPARTMENTS:
            if name not in existing:
                db.add(Department(department_name=name))
        db.commit()
