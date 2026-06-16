"""Add per-service cost columns to call_log

Adds STT (Deepgram), TTS (OpenAI/Cartesia), Twilio, and total cost columns
alongside the existing estimated_cost_usd (LLM only) column.

Revision ID: 0009
Revises: 0008
Create Date: 2026-05-22 00:00:00.000000
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("call_log", sa.Column("stt_audio_secs", sa.Float(), nullable=False, server_default="0.0"))
    op.add_column("call_log", sa.Column("stt_cost_usd", sa.Float(), nullable=False, server_default="0.0"))
    op.add_column("call_log", sa.Column("tts_characters", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("call_log", sa.Column("tts_cost_usd", sa.Float(), nullable=False, server_default="0.0"))
    op.add_column("call_log", sa.Column("twilio_cost_usd", sa.Float(), nullable=False, server_default="0.0"))
    op.add_column("call_log", sa.Column("total_cost_usd", sa.Float(), nullable=False, server_default="0.0"))


def downgrade():
    op.drop_column("call_log", "total_cost_usd")
    op.drop_column("call_log", "twilio_cost_usd")
    op.drop_column("call_log", "tts_cost_usd")
    op.drop_column("call_log", "tts_characters")
    op.drop_column("call_log", "stt_cost_usd")
    op.drop_column("call_log", "stt_audio_secs")
