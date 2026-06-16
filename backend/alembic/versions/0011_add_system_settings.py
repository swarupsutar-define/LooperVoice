"""Add system_settings table for configurable bot/IVR settings

Revision ID: 0011
Revises: 0010
Create Date: 2026-05-28
"""
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "system_settings",
        sa.Column("key", sa.String(100), primary_key=True, nullable=False),
        sa.Column("value", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("key"),
    )

    # Seed the IVR greeting with the previously hardcoded value
    op.execute(
        "INSERT INTO system_settings (key, value) "
        "VALUES ('ivr_greeting', 'Welcome to ClubCaddie Voice Assistance.')"
    )


def downgrade():
    op.drop_table("system_settings")
