"""Version 25: keep each participant link so the Publish page can show it under the questionnaire's name.

Adds share_path ("/survey/<token>") to public_form_links. Links made before this version have only the fingerprint
(token_hash) and stay hidden; making a new link shows it from then on.

Revision ID: 0003_share_link
Revises: 0002_location_odk
Create Date: 2026-12-20
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_share_link"
down_revision = "0002_location_odk"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("public_form_links", schema=None) as batch_op:
        batch_op.add_column(sa.Column("share_path", sa.String(length=80), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("public_form_links", schema=None) as batch_op:
        batch_op.drop_column("share_path")
