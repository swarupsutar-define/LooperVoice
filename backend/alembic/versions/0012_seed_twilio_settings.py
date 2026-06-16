"""Seed system_settings with Twilio and TTS config keys

Revision ID: 0012
Revises: 0011
Create Date: 2026-05-28
"""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

_KEYS = [
    "twilio_account_sid",
    "twilio_auth_token",
    "twilio_webhook_base_url",
    "openai_tts_voice",
]


def upgrade():
    for key in _KEYS:
        op.execute(
            f"INSERT INTO system_settings (key, value) VALUES ('{key}', '') "
            f"ON CONFLICT (key) DO NOTHING"
        )


def downgrade():
    for key in _KEYS:
        op.execute(f"DELETE FROM system_settings WHERE key = '{key}'")
