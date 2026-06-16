"""initial_schema

Revision ID: 0001
Revises:
Create Date: 2026-05-15
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "clubs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slug", sa.String(100), nullable=False, unique=True),
        sa.Column("country", sa.String(2), nullable=False, server_default="US"),
        sa.Column("stripe_customer_id", sa.String(100)),
        sa.Column("billing_email", sa.String(255)),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
    )

    op.create_table(
        "courses",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("club_id", UUID(as_uuid=True), sa.ForeignKey("clubs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("address", sa.String(500)),
        sa.Column("city", sa.String(100)),
        sa.Column("state", sa.String(2)),
        sa.Column("zip_code", sa.String(10)),
        sa.Column("area_code", sa.String(3)),
        sa.Column("timezone", sa.String(50), server_default="America/New_York"),
        sa.Column("ivr_enabled", sa.Boolean, server_default="false"),
        # POS credentials
        sa.Column("pos_base_url", sa.String(255)),
        sa.Column("pos_api_key", sa.String(255)),
        sa.Column("pos_username", sa.String(100)),
        sa.Column("pos_password", sa.String(255)),
        sa.Column("pos_course_id", sa.Integer),
        sa.Column("pos_club_id", sa.Integer),
        sa.Column("pos_web_api_url", sa.String(255)),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("idx_courses_club_id", "courses", ["club_id"])

    op.create_table(
        "ivr_numbers",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("course_id", UUID(as_uuid=True), sa.ForeignKey("courses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("phone_number", sa.String(20), nullable=False),
        sa.Column("twilio_sid", sa.String(50), nullable=False, unique=True),
        sa.Column("status", sa.String(20), server_default="active"),
        sa.Column("stripe_subscription_id", sa.String(100)),
        sa.Column("activated_at", sa.DateTime, server_default=sa.func.now()),
        sa.Column("released_at", sa.DateTime),
    )
    op.create_index("idx_ivr_numbers_course_id", "ivr_numbers", ["course_id"])

    op.create_table(
        "call_logs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("course_id", UUID(as_uuid=True), sa.ForeignKey("courses.id"), nullable=False),
        sa.Column("ivr_number_id", UUID(as_uuid=True), sa.ForeignKey("ivr_numbers.id")),
        sa.Column("twilio_call_sid", sa.String(50), unique=True),
        sa.Column("caller_number", sa.String(20)),
        sa.Column("duration_secs", sa.Integer),
        sa.Column("status", sa.String(30)),
        sa.Column("recording_url", sa.Text),
        sa.Column("started_at", sa.DateTime),
        sa.Column("ended_at", sa.DateTime),
    )
    op.create_index("idx_call_logs_course_id", "call_logs", ["course_id"])
    op.create_index("idx_call_logs_started_at", "call_logs", ["started_at"])


def downgrade() -> None:
    op.drop_table("call_logs")
    op.drop_table("ivr_numbers")
    op.drop_table("courses")
    op.drop_table("clubs")
