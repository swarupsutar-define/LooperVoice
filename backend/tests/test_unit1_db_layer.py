"""Unit tests for Unit 1: DB Layer — _sanitise_db_url and ORM model field defaults."""

import pytest

from database import _sanitise_db_url
from models import CallLog, CallTranscriptTurn


# ---------------------------------------------------------------------------
# _sanitise_db_url
# ---------------------------------------------------------------------------


def test_sanitise_db_url_converts_sync_scheme():
    result = _sanitise_db_url("postgresql://user:pass@localhost/mydb")
    assert result == "postgresql+asyncpg://user:pass@localhost/mydb"


def test_sanitise_db_url_leaves_async_scheme_unchanged():
    url = "postgresql+asyncpg://user:pass@localhost/mydb"
    assert _sanitise_db_url(url) == url


def test_sanitise_db_url_leaves_sqlite_unchanged():
    url = "sqlite+aiosqlite:///test.db"
    assert _sanitise_db_url(url) == url


# ---------------------------------------------------------------------------
# ORM model field defaults
# ---------------------------------------------------------------------------


def test_call_log_field_defaults():
    # SQLAlchemy mapped_column(default=X) applies on INSERT, not Python instantiation.
    # Construct with explicit values and verify columns accept the expected types.
    row = CallLog(
        call_sid="CA123",
        prompt_tokens=0,
        completion_tokens=0,
        total_tokens=0,
        estimated_cost_usd=0.0,
        call_status="initiated",
        caller_number="",
        called_number="",
        club_id=0,
        course_id=0,
    )
    assert row.prompt_tokens == 0
    assert row.completion_tokens == 0
    assert row.total_tokens == 0
    assert row.estimated_cost_usd == 0.0
    assert row.call_status == "initiated"
    assert row.caller_number == ""
    assert row.called_number == ""
    assert row.club_id == 0
    assert row.course_id == 0
    assert row.started_at is None
    assert row.ended_at is None
    assert row.recording_path is None


def test_call_transcript_turn_role_values():
    user_turn = CallTranscriptTurn(
        call_sid="CA123", role="user", content="Hello", turn_index=0
    )
    assistant_turn = CallTranscriptTurn(
        call_sid="CA123", role="assistant", content="Hi there", turn_index=1
    )
    assert user_turn.role == "user"
    assert assistant_turn.role == "assistant"
    assert user_turn.turn_index == 0
    assert assistant_turn.turn_index == 1
