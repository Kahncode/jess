"""
Alembic's entry point, which connects as the owner account.

It uses `database.owner_url`, or the connection that the caller put in `config.attributes["connection"]` (tests).
"""

from alembic import context
from sqlalchemy import Connection, create_engine, pool

from jess.db.database import sqlalchemy_url
from jess.db.models import Base
from jess.migrate import include_object
from jess.settings import get_settings
from shared.core.logging import configure_logging


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_object=include_object,
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    if (connection := context.config.attributes.get("connection")) is not None:
        _run(connection)
        return
    settings = get_settings()
    configure_logging(settings)
    if settings.database.owner_url is None:
        msg = "Migrations run as the owner account: set database.owner_url (DATABASE__OWNER_URL)"
        raise RuntimeError(msg)
    engine = create_engine(sqlalchemy_url(settings.database.owner_url), poolclass=pool.NullPool)
    with engine.connect() as connection:
        _run(connection)
    engine.dispose()


if context.is_offline_mode():
    msg = "Offline (--sql) migrations are not supported: they run on the database"
    raise RuntimeError(msg)
run_migrations_online()
