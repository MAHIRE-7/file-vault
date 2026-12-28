"""SQLAlchemy database engine, session factory, and initialization helpers."""

import logging
from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError, ProgrammingError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


engine_kwargs: dict = {
    "pool_pre_ping": True,
}
if settings.database_url.startswith("postgresql"):
    engine_kwargs.update(
        {
            "pool_size": 5,
            "max_overflow": 10,
            "connect_args": {"connect_timeout": 5},
        }
    )

engine = create_engine(settings.database_url, **engine_kwargs)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _is_missing_database_error(exc: OperationalError) -> bool:
    """Detect PostgreSQL SQLSTATE 3D000 ('database does not exist')."""
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None)
    if sqlstate == "3D000":
        return True
    message = str(exc).lower()
    return "does not exist" in message and "database" in message


def ensure_database_exists() -> None:
    """Create the target PostgreSQL database automatically if it is missing.

    Connects to the maintenance 'postgres' database on the same server (e.g.
    AWS RDS) with AUTOCOMMIT and creates the target database if the user has
    the CREATEDB privilege. Never logs connection credentials.
    """
    url = make_url(settings.database_url)
    if not url.drivername.startswith("postgresql"):
        return

    target_db = url.database
    if not target_db or target_db in {"postgres", "template0", "template1"}:
        return

    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return
    except OperationalError as exc:
        if not _is_missing_database_error(exc):
            raise

    logger.info("Database '%s' not found; attempting automatic creation...", target_db)
    admin_url = url.set(database="postgres")
    admin_engine = create_engine(
        admin_url,
        isolation_level="AUTOCOMMIT",
        connect_args={"connect_timeout": 5},
    )
    try:
        with admin_engine.connect() as admin_conn:
            exists = admin_conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :db_name"),
                {"db_name": target_db},
            ).scalar()
            if not exists:
                quoted_db = admin_engine.dialect.identifier_preparer.quote_identifier(
                    target_db
                )
                try:
                    admin_conn.exec_driver_sql(f"CREATE DATABASE {quoted_db}")
                    logger.info("Created PostgreSQL database '%s'.", target_db)
                except ProgrammingError as exc:
                    orig = getattr(exc, "orig", None)
                    if getattr(orig, "sqlstate", None) == "42P04":
                        logger.info(
                            "Database '%s' was already created concurrently.", target_db
                        )
                    else:
                        raise
    finally:
        admin_engine.dispose()


def init_db() -> None:
    """Ensure the PostgreSQL database exists and create tables automatically."""
    from app import models  # noqa: F401  # Register ORM models on Base.metadata

    ensure_database_exists()
    Base.metadata.create_all(bind=engine)
    logger.info("Database schema verified successfully.")


def check_db_connection() -> tuple[bool, str]:
    """Verify live PostgreSQL connectivity using a lightweight query."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True, "connected"
    except SQLAlchemyError as exc:
        logger.warning("Database health check failed: %s", exc.__class__.__name__)
        return False, "unavailable"
