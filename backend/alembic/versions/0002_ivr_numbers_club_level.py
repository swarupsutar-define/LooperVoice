"""ivr_numbers: add club_id, make course_id nullable

Revision ID: 0002
Revises: 0001
Create Date: 2026-05-15
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Add club_id as nullable first so we can backfill
    op.add_column("ivr_numbers", sa.Column("club_id", UUID(as_uuid=True), nullable=True))

    # 2. Backfill club_id from the course's club_id
    op.execute("""
        UPDATE ivr_numbers
        SET club_id = courses.club_id
        FROM courses
        WHERE ivr_numbers.course_id = courses.id
    """)

    # 3. Now enforce NOT NULL and add FK constraint
    op.alter_column("ivr_numbers", "club_id", nullable=False)
    op.create_foreign_key(
        "fk_ivr_numbers_club_id", "ivr_numbers", "clubs", ["club_id"], ["id"],
        ondelete="CASCADE"
    )
    op.create_index("idx_ivr_numbers_club_id", "ivr_numbers", ["club_id"])

    # 4. Make course_id nullable and change its ondelete to SET NULL
    op.drop_constraint("ivr_numbers_course_id_fkey", "ivr_numbers", type_="foreignkey")
    op.alter_column("ivr_numbers", "course_id", nullable=True)
    op.create_foreign_key(
        "fk_ivr_numbers_course_id", "ivr_numbers", "courses", ["course_id"], ["id"],
        ondelete="SET NULL"
    )


def downgrade() -> None:
    op.drop_constraint("fk_ivr_numbers_course_id", "ivr_numbers", type_="foreignkey")
    op.alter_column("ivr_numbers", "course_id", nullable=False)
    op.create_foreign_key(
        "ivr_numbers_course_id_fkey", "ivr_numbers", "courses", ["course_id"], ["id"],
        ondelete="CASCADE"
    )
    op.drop_index("idx_ivr_numbers_club_id", "ivr_numbers")
    op.drop_constraint("fk_ivr_numbers_club_id", "ivr_numbers", type_="foreignkey")
    op.drop_column("ivr_numbers", "club_id")
