"""Seed system_settings with TTS and STT provider config keys

Revision ID: 0014
Revises: 0013
Create Date: 2026-06-01
"""
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

_KEYS = [
    "tts_provider",   # openai | cartesia | elevenlabs
    "tts_model",      # provider-specific model identifier
    "tts_voice",      # voice name or ID
    "tts_api_key",    # provider API key (overrides env var)
    "stt_provider",   # deepgram | openai
    "stt_model",      # provider-specific model (e.g. nova-2, whisper-1)
    "stt_api_key",    # provider API key (overrides env var)
    "stt_language",   # BCP-47 language code, default en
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
