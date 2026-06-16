"""Add course_id, twilio_sid, friendly_number to ivr_phone_registry

Revision ID: 0007
Revises: 0006
Create Date: 2026-05-21 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ivr_phone_registry", sa.Column("course_id", sa.Integer(), nullable=True))
    op.add_column("ivr_phone_registry", sa.Column("twilio_sid", sa.String(64), nullable=True))
    op.add_column("ivr_phone_registry", sa.Column("friendly_number", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("ivr_phone_registry", "friendly_number")
    op.drop_column("ivr_phone_registry", "twilio_sid")
    op.drop_column("ivr_phone_registry", "course_id")
