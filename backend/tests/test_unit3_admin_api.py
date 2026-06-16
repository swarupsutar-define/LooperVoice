"""Unit tests for Unit 3: Admin REST API — auth, list, stats, detail."""

import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from jose import jwt

# Patch DASHBOARD_JWT_SECRET before importing app so _validate_startup() passes
_TEST_SECRET = "test-secret-for-unit3-tests"
_TEST_USERNAME = "testadmin"
_TEST_PASSWORD = "testpass"


@pytest.fixture(autouse=True, scope="module")
def patch_settings():
    with (
        patch("config.settings.DASHBOARD_JWT_SECRET", _TEST_SECRET),
        patch("config.settings.DASHBOARD_USERNAME", _TEST_USERNAME),
        patch("config.settings.DASHBOARD_PASSWORD", _TEST_PASSWORD),
        patch("database._validate_startup", return_value=None),
        patch("database._AsyncSessionLocal", MagicMock()),
    ):
        yield


@pytest.fixture(scope="module")
def client():
    from main import app
    return TestClient(app)


def _make_token(secret: str = _TEST_SECRET, exp_delta_hours: float = 1.0) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=exp_delta_hours)
    return jwt.encode({"sub": _TEST_USERNAME, "exp": exp}, secret, algorithm="HS256")


def _expired_token() -> str:
    return _make_token(exp_delta_hours=-1.0)


def _mock_db_session() -> AsyncMock:
    session = AsyncMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    return session


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

def test_login_success(client):
    resp = client.post("/admin/auth/login", json={"username": _TEST_USERNAME, "password": _TEST_PASSWORD})
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    # Verify the returned token is decodable
    payload = jwt.decode(data["access_token"], _TEST_SECRET, algorithms=["HS256"])
    assert payload["sub"] == _TEST_USERNAME


def test_login_wrong_password(client):
    resp = client.post("/admin/auth/login", json={"username": _TEST_USERNAME, "password": "wrong"})
    assert resp.status_code == 401


def test_login_wrong_username(client):
    resp = client.post("/admin/auth/login", json={"username": "nobody", "password": _TEST_PASSWORD})
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Auth guard — list endpoint
# ---------------------------------------------------------------------------

def test_list_calls_no_auth(client):
    resp = client.get("/admin/calls")
    assert resp.status_code == 401  # HTTPBearer returns 401 when Authorization header is absent


def test_list_calls_expired_token(client):
    resp = client.get("/admin/calls", headers={"Authorization": f"Bearer {_expired_token()}"})
    assert resp.status_code == 401


def test_list_calls_invalid_token(client):
    resp = client.get("/admin/calls", headers={"Authorization": "Bearer not.a.valid.jwt"})
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# List calls — valid auth with mocked DB
# ---------------------------------------------------------------------------

def test_list_calls_valid_auth_empty(client):
    from main import app
    from database import get_db

    mock_session = _mock_db_session()
    # COUNT query returns 0
    count_result = MagicMock()
    count_result.scalar_one.return_value = 0
    # Data query returns empty list
    data_result = MagicMock()
    data_result.scalars.return_value.all.return_value = []
    mock_session.execute = AsyncMock(side_effect=[count_result, data_result])

    async def override_get_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        token = _make_token()
        resp = client.get("/admin/calls", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["items"] == []
        assert body["total"] == 0
        assert body["page"] == 1
        assert body["page_size"] == 20
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_list_calls_page_size_clamp(client):
    from main import app
    from database import get_db

    mock_session = _mock_db_session()
    count_result = MagicMock()
    count_result.scalar_one.return_value = 0
    data_result = MagicMock()
    data_result.scalars.return_value.all.return_value = []
    mock_session.execute = AsyncMock(side_effect=[count_result, data_result])

    async def override_get_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        token = _make_token()
        resp = client.get("/admin/calls?page_size=999", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["page_size"] == 100  # clamped
    finally:
        app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Stats — valid auth with mocked DB
# ---------------------------------------------------------------------------

def test_get_stats_valid_auth(client):
    from main import app
    from database import get_db

    mock_row = MagicMock()
    mock_row.total_calls = 5
    mock_row.total_prompt_tokens = 1000
    mock_row.total_completion_tokens = 500
    mock_row.total_tokens = 1500
    mock_row.total_estimated_cost_usd = 0.0075
    mock_row.avg_duration_secs = 42.0

    mock_session = _mock_db_session()
    agg_result = MagicMock()
    agg_result.one.return_value = mock_row
    mock_session.execute = AsyncMock(return_value=agg_result)

    async def override_get_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        token = _make_token()
        resp = client.get("/admin/calls/stats", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_calls"] == 5
        assert body["total_tokens"] == 1500
        assert body["avg_duration_secs"] == 42.0
    finally:
        app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Call detail — 404 for missing call_sid
# ---------------------------------------------------------------------------

def test_get_call_detail_not_found(client):
    from main import app
    from database import get_db

    mock_session = _mock_db_session()
    not_found_result = MagicMock()
    not_found_result.scalar_one_or_none.return_value = None
    mock_session.execute = AsyncMock(return_value=not_found_result)

    async def override_get_db():
        yield mock_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        token = _make_token()
        resp = client.get("/admin/calls/CA_DOES_NOT_EXIST", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)
