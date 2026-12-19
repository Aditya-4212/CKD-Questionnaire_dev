"""Version 22: interview location (GPS) and ODK Collect submissions.

Adds latitude, longitude and location_accuracy to surveys, and external_id (the ODK instanceID, unique) to surveys
and consents, so the same ODK submission (an interview or a refusal) is never imported twice. On PostgreSQL the PostGIS extension is switched on when the server has it,
and surveys get a geography point column computed by the database from latitude/longitude, with a spatial index.
Without PostGIS (or on SQLite) the app still stores and maps locations; distances are then computed in Python.

Revision ID: 0002_location_odk
Revises: 0001_baseline
Create Date: 2026-12-19
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_location_odk"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("surveys", schema=None) as batch_op:
        batch_op.add_column(sa.Column("latitude", sa.Double(), nullable=True))
        batch_op.add_column(sa.Column("longitude", sa.Double(), nullable=True))
        batch_op.add_column(sa.Column("location_accuracy", sa.Double(), nullable=True))
        batch_op.add_column(sa.Column("external_id", sa.String(length=80), nullable=True))
        batch_op.create_index(batch_op.f("ix_surveys_external_id"), ["external_id"], unique=True)
    with op.batch_alter_table("consents", schema=None) as batch_op:
        batch_op.add_column(sa.Column("external_id", sa.String(length=80), nullable=True))
        batch_op.create_index(batch_op.f("ix_consents_external_id"), ["external_id"], unique=True)

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        from app.services.geo import ensure_postgis
        ensure_postgis(bind)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_surveys_geom")
        op.execute("ALTER TABLE surveys DROP COLUMN IF EXISTS geom")
    with op.batch_alter_table("consents", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_consents_external_id"))
        batch_op.drop_column("external_id")
    with op.batch_alter_table("surveys", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_surveys_external_id"))
        batch_op.drop_column("external_id")
        batch_op.drop_column("location_accuracy")
        batch_op.drop_column("longitude")
        batch_op.drop_column("latitude")
