"""widen caller_number and add called_number to call_log

Revision ID: 0005
Revises: 0004
Create Date: 2026-05-21
"""

from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "call_log",
        "caller_number",
        existing_type=sa.String(4),
        type_=sa.String(32),
        existing_nullable=False,
    )
    op.add_column(
        "call_log",
        sa.Column("called_number", sa.String(32), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("call_log", "called_number")
    op.alter_column(
        "call_log",
        "caller_number",
        existing_type=sa.String(32),
        type_=sa.String(4),
        existing_nullable=False,
    )
