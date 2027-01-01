from sqlalchemy.orm import sessionmaker
from sqlmodel import Session, create_engine

from app.api.v1.models import NotificationPreference  # noqa: F401
from app.api.v1.models import SSLLog  # noqa: F401
from app.api.v1.models import UptimeLog  # noqa: F401
from app.api.v1.models import User  # noqa: F401
from app.api.v1.models import Website  # noqa: F401
from app.core.config import Settings
from app.dependencies.settings import get_settings


def database_url(settings: Settings) -> str:
    """The Postgres URL: DATABASE_URL as given, or built from the parts, port
    included (DB_PORT was once read but never used)."""
    if settings.database_url:
        return settings.database_url
    parts = [settings.postgres_user, settings.postgres_password, settings.db_host]
    if not all(parts + [settings.db_port, settings.postgres_db]):
        raise RuntimeError(
            "Set DATABASE_URL, or POSTGRES_USER, POSTGRES_PASSWORD, "
            "DB_HOST, DB_PORT and POSTGRES_DB."
        )
    return (
        f"postgresql://{settings.postgres_user}:{settings.postgres_password}"
        f"@{settings.db_host}:{settings.db_port}/{settings.postgres_db}"
    )


engine = create_engine(database_url(get_settings()), echo=get_settings().sql_echo)

SessionLocal = sessionmaker(
    autocommit=False, autoflush=False, bind=engine, class_=Session
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# don't need this now, alembic got it handled
# def init_db():
#     SQLModel.metadata.create_all(engine)
