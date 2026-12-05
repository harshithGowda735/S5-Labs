"""Database engine creation, connection pooling, and session lifecycle."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker


def create_db_engine(
    database_url: str,
    connect_timeout_seconds: float = 2.0,
    pool_size: int = 10,
    max_overflow: int = 20,
) -> Engine:
    """Create a SQLAlchemy 2.0 Engine configured for PostgreSQL or SQLite."""
    if database_url.startswith("postgresql"):
        return create_engine(
            database_url,
            pool_pre_ping=True,
            pool_size=pool_size,
            max_overflow=max_overflow,
            connect_args={"connect_timeout": max(1, int(connect_timeout_seconds))},
        )
    return create_engine(database_url, pool_pre_ping=True)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Build a configured SQLAlchemy session factory."""
    return sessionmaker(
        bind=engine,
        class_=Session,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_db_session(request: Request) -> Iterator[Session]:
    """Yield a scoped database session per request with automatic rollback on error."""
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    session = session_factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database_readiness(engine: Engine) -> tuple[bool, str | None]:
    """Execute a lightweight SELECT 1 query to verify database reachability."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True, None
    except SQLAlchemyError as exc:
        return False, exc.__class__.__name__
    except Exception as exc:
        return False, exc.__class__.__name__
