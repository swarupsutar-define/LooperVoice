"""Add tts_provider, tts_model, stt_provider columns to call_log

Revision ID: 0015
Revises: 0014
Create Date: 2026-06-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("call_log", sa.Column("tts_provider", sa.String(32), nullable=False, server_default=""))
    op.add_column("call_log", sa.Column("tts_model",    sa.String(64), nullable=False, server_default=""))
    op.add_column("call_log", sa.Column("stt_provider", sa.String(32), nullable=False, server_default=""))


def downgrade():
    op.drop_column("call_log", "stt_provider")
    op.drop_column("call_log", "tts_model")
    op.drop_column("call_log", "tts_provider")
