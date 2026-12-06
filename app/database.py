"""Database engine, session factory and declarative base."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    """FastAPI dependency: yields a session and closes it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables (used by tests and the one-command start).

    Production-style installs use Alembic migrations instead; both paths
    produce the same schema because migrations are generated from these models.
    """
    from app import models  # noqa: F401  (import registers the models)

    Base.metadata.create_all(bind=engine)
    _ensure_columns()


def _ensure_columns() -> None:
    """Add columns to an EXISTING database (create_all only creates
    missing tables, never missing columns). Inspector-based, so it is
    safe to run on every start, on PostgreSQL and on SQLite, and a
    no-op when the columns already exist."""
    from sqlalchemy import inspect, text

    wanted = {
        "transactions": [("quantity", "NUMERIC(19, 4)"), ("quantity_unit", "VARCHAR(20)")],
        "assets": [("quantity", "NUMERIC(19, 4)"), ("quantity_unit", "VARCHAR(20)")],
        # v17: email verification. New installs get this from create_all;
        # an existing database started without Alembic gets the column
        # here instead. Added nullable with no default so existing rows
        # start NULL and are backfilled to TRUE below (they signed up
        # before verification existed, exactly as the migration does);
        # new rows get False from the model's Python-side default.
        "users": [("email_verified", "BOOLEAN")],
    }
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, cols in wanted.items():
            if table not in inspector.get_table_names():
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in cols:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
        # Grandfather pre-v17 accounts on the no-Alembic path (same as
        # the v17 migration): they registered before verification existed.
        if "users" in inspector.get_table_names():
            conn.execute(text("UPDATE users SET email_verified = true WHERE email_verified IS NULL"))
