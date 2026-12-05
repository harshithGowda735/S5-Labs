"""Database engine lifecycle and readiness verification."""

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError


def create_db_engine(database_url: str, connect_timeout_seconds: float) -> Engine:
    """Create a SQLAlchemy 2.0 Engine with appropriate connection arguments."""
    connect_args: dict[str, object] = {}
    if database_url.startswith("postgresql"):
        connect_args["connect_timeout"] = max(1, int(connect_timeout_seconds))
    return create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args=connect_args,
    )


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
