"""Add environment_pings table for health check history

Revision ID: 0013
Revises: 0012
Create Date: 2026-05-29
"""
import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "environment_pings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("env_name", sa.String(64), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error_msg", sa.Text(), nullable=True),
        sa.Column(
            "pinged_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_environment_pings_env_pinged",
        "environment_pings",
        ["env_name", "pinged_at"],
    )


def downgrade():
    op.drop_index("ix_environment_pings_env_pinged", table_name="environment_pings")
    op.drop_table("environment_pings")
