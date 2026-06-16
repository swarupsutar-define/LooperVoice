"""add pos_club_id to clubs

Revision ID: 0003
Revises: 0002
Create Date: 2026-05-15
"""

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("clubs", sa.Column("pos_club_id", sa.Integer(), nullable=True))
    op.create_unique_constraint("uq_clubs_pos_club_id", "clubs", ["pos_club_id"])


def downgrade() -> None:
    op.drop_constraint("uq_clubs_pos_club_id", "clubs", type_="unique")
    op.drop_column("clubs", "pos_club_id")
