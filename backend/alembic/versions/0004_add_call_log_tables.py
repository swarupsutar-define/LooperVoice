"""add call_log and call_transcript_turn tables

Revision ID: 0004
Revises: 0003
Create Date: 2026-05-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "call_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("call_sid", sa.String(64), nullable=False),
        sa.Column("club_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("course_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ivr_number_id", UUID(as_uuid=True), sa.ForeignKey("ivr_numbers.id"), nullable=True),
        sa.Column("caller_number", sa.String(4), nullable=False, server_default=""),
        sa.Column("call_status", sa.String(32), nullable=False, server_default="initiated"),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("duration_secs", sa.Integer(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("recording_path", sa.String(512), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "call_transcript_turn",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "call_log_id",
            sa.Integer(),
            sa.ForeignKey("call_log.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("call_sid", sa.String(64), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("turn_index", sa.Integer(), nullable=False),
        sa.Column("timestamp", sa.DateTime(), nullable=True),
    )

    op.create_index("ix_call_log_call_sid", "call_log", ["call_sid"], unique=True)
    op.create_index("ix_call_log_course_id", "call_log", ["course_id"])
    op.create_index("ix_call_log_ivr_number_id", "call_log", ["ivr_number_id"])
    op.create_index("ix_call_log_started_at", "call_log", ["started_at"])
    op.create_index("ix_call_transcript_turn_call_sid", "call_transcript_turn", ["call_sid"])
    op.create_index(
        "ix_call_transcript_turn_call_log_id_turn_index",
        "call_transcript_turn",
        ["call_log_id", "turn_index"],
    )


def downgrade() -> None:
    op.drop_index("ix_call_transcript_turn_call_log_id_turn_index", "call_transcript_turn")
    op.drop_index("ix_call_transcript_turn_call_sid", "call_transcript_turn")
    op.drop_table("call_transcript_turn")
    op.drop_index("ix_call_log_started_at", "call_log")
    op.drop_index("ix_call_log_ivr_number_id", "call_log")
    op.drop_index("ix_call_log_course_id", "call_log")
    op.drop_index("ix_call_log_call_sid", "call_log")
    op.drop_table("call_log")
