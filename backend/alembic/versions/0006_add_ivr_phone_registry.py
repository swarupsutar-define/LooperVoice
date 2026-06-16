"""Add ivr_phone_registry table

Revision ID: 0006
Revises: 0005
Create Date: 2026-05-21 02:30:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ivr_phone_registry",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("phone_number", sa.String(32), nullable=False),
        sa.Column("club_name", sa.String(255), nullable=False, server_default=""),
        sa.Column("env_name", sa.String(32), nullable=False, server_default=""),
        sa.Column("dc_base_url", sa.String(512), nullable=False, server_default=""),
        sa.Column("club_id", sa.Integer, nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column(
            "registered_at",
            sa.DateTime,
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
    )
    op.create_index(
        "ix_ivr_phone_registry_phone", "ivr_phone_registry", ["phone_number"]
    )
    op.create_index(
        "ix_ivr_phone_registry_status", "ivr_phone_registry", ["status"]
    )


def downgrade():
    op.drop_index("ix_ivr_phone_registry_status", table_name="ivr_phone_registry")
    op.drop_index("ix_ivr_phone_registry_phone", table_name="ivr_phone_registry")
    op.drop_table("ivr_phone_registry")
