from collections.abc import Generator

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from corpusdelta.core.config import get_settings


def create_database_engine(database_url: str) -> Engine:
    database_engine = create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        connect_args={"connect_timeout": 3},
    )
    if database_url.startswith("postgresql"):
        from pgvector.psycopg import register_vector

        @event.listens_for(database_engine, "connect")
        def register_pgvector(dbapi_connection: object, _: object) -> None:
            register_vector(dbapi_connection)  # type: ignore[arg-type]

    return database_engine


engine = create_database_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def check_database() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
