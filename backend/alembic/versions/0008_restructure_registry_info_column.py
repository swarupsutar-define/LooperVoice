"""Restructure ivr_phone_registry to phone_number + info JSONB

All metadata (club_name, env_name, dc_base_url, club_id, course_id,
status, twilio_sid, friendly_number, notes) is migrated into a single
JSONB info column. Only id, phone_number, and registered_at remain as
top-level columns.

Revision ID: 0008
Revises: 0007
Create Date: 2026-05-21 21:00:00.000000
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    # 1. Add nullable info column
    op.add_column("ivr_phone_registry", sa.Column("info", JSONB, nullable=True))

    # 2. Populate info from existing flat columns
    op.execute("""
        UPDATE ivr_phone_registry
        SET info = jsonb_strip_nulls(jsonb_build_object(
            'friendly_number', friendly_number,
            'twilio_sid',      twilio_sid,
            'club_name',       club_name,
            'env_name',        env_name,
            'dc_base_url',     dc_base_url,
            'club_id',         club_id,
            'course_id',       course_id,
            'status',          status,
            'notes',           notes
        ))
    """)

    # 3. Make info NOT NULL with empty-object default
    op.alter_column("ivr_phone_registry", "info", nullable=False,
                    server_default=sa.text("'{}'::jsonb"))

    # 4. Drop old flat columns
    op.drop_index("ix_ivr_phone_registry_status", table_name="ivr_phone_registry")
    op.drop_column("ivr_phone_registry", "friendly_number")
    op.drop_column("ivr_phone_registry", "twilio_sid")
    op.drop_column("ivr_phone_registry", "club_name")
    op.drop_column("ivr_phone_registry", "env_name")
    op.drop_column("ivr_phone_registry", "dc_base_url")
    op.drop_column("ivr_phone_registry", "club_id")
    op.drop_column("ivr_phone_registry", "course_id")
    op.drop_column("ivr_phone_registry", "status")
    op.drop_column("ivr_phone_registry", "notes")


def downgrade():
    # Restore flat columns
    op.add_column("ivr_phone_registry", sa.Column("friendly_number", sa.String(32), nullable=True))
    op.add_column("ivr_phone_registry", sa.Column("twilio_sid", sa.String(64), nullable=True))
    op.add_column("ivr_phone_registry", sa.Column("club_name", sa.String(255), nullable=False, server_default=""))
    op.add_column("ivr_phone_registry", sa.Column("env_name", sa.String(32), nullable=False, server_default=""))
    op.add_column("ivr_phone_registry", sa.Column("dc_base_url", sa.String(512), nullable=False, server_default=""))
    op.add_column("ivr_phone_registry", sa.Column("club_id", sa.Integer, nullable=False, server_default="0"))
    op.add_column("ivr_phone_registry", sa.Column("course_id", sa.Integer, nullable=True))
    op.add_column("ivr_phone_registry", sa.Column("status", sa.String(16), nullable=False, server_default="active"))
    op.add_column("ivr_phone_registry", sa.Column("notes", sa.Text, nullable=True))

    op.execute("""
        UPDATE ivr_phone_registry SET
            friendly_number = info->>'friendly_number',
            twilio_sid      = info->>'twilio_sid',
            club_name       = COALESCE(info->>'club_name', ''),
            env_name        = COALESCE(info->>'env_name', ''),
            dc_base_url     = COALESCE(info->>'dc_base_url', ''),
            club_id         = COALESCE((info->>'club_id')::int, 0),
            course_id       = (info->>'course_id')::int,
            status          = COALESCE(info->>'status', 'active'),
            notes           = info->>'notes'
    """)

    op.create_index("ix_ivr_phone_registry_status", "ivr_phone_registry", ["status"])
    op.drop_column("ivr_phone_registry", "info")
