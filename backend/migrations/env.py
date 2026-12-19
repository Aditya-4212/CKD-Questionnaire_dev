"""Alembic environment. The app runs migrations itself at startup (app/database.py: migrate()); you can also run
them by hand from the backend folder:  alembic upgrade head   (see README "Database migrations")."""
from alembic import context
from sqlalchemy import create_engine

from app import config
from app.database import Base
from app import models  # noqa: F401  (registers every table on Base.metadata)

target_metadata = Base.metadata

# Kept by the database itself, not by the models: the PostGIS point built from latitude/longitude, its index, and
# PostGIS's own catalogue table.
DATABASE_ONLY = {"geom", "ix_surveys_geom", "spatial_ref_sys"}


def include_object(obj, name, type_, reflected, compare_to):
    return name not in DATABASE_ONLY


def run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_object=include_object,
        render_as_batch=connection.dialect.name == "sqlite",  # SQLite changes tables by copying them
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_offline() -> None:
    context.configure(url=config.DB_URL, target_metadata=target_metadata, literal_binds=True,
                      include_object=include_object)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    connection = context.config.attributes.get("connection")
    if connection is not None:  # called from the app: use its connection and transaction
        run(connection)
    else:
        url = context.config.get_main_option("sqlalchemy.url") or config.DB_URL
        with create_engine(url).begin() as conn:
            run(conn)
