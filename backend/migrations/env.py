from alembic import context
from sqlalchemy import create_engine, pool

from app.db import database_url
import app.collaboration_models  # Register all tables for Alembic.
from app.models import Base


def migrate():
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=database_url(), target_metadata=Base.metadata, literal_binds=True,
    )
    migrate()
elif (connection := context.config.attributes.get("connection")) is not None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    migrate()
else:
    engine = create_engine(database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        migrate()
