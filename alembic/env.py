import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from sqlmodel import SQLModel

from alembic import context
from app.api.v1.models import NotificationPreference  # noqa: F401
from app.api.v1.models import SSLLog  # noqa: F401
from app.api.v1.models import UptimeLog  # noqa: F401
from app.api.v1.models import User  # noqa: F401
from app.api.v1.models import Website  # noqa: F401; noqa: F401

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# here we allow ourselves to pass interpolation vars to alembic.ini
# fron the host env
# ref: https://stackoverflow.com/questions/22178339/is-it-possible-to-store-the-
# alembic-connect-string-outside-of-alembic-ini
section = config.config_ini_section
if os.environ.get("DATABASE_URL"):
    # One URL, as hosted Postgres gives it; % doubled for the ini parser.
    config.set_main_option(
        "sqlalchemy.url", os.environ["DATABASE_URL"].replace("%", "%%")
    )
else:
    for name in (
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "DB_HOST",
        "DB_PORT",
        "POSTGRES_DB",
    ):
        config.set_section_option(section, name, os.environ.get(name))
# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
target_metadata = SQLModel.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()

    # connectable = engine

    # with connectable.connect() as connection:
    #     context.configure(
    #         connection=connection,
    #         target_metadata=SQLModel.metadata,
    #         compare_type=True,  # Important for detecting column type changes
    #     )

    #     with context.begin_transaction():
    #         context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
