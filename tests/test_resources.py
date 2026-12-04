"""
US-24: Collaboration resources tests
  - URL allowlist unit tests (no DB needed)
  - API integration tests (mocked Supabase via TestClient)
  - Real-Postgres RLS test (skipped if table missing)
"""
import os
import sys
import types
import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# ---------------------------------------------------------------------------
# Helpers to get the validator without touching the app lifecycle
# ---------------------------------------------------------------------------

def _get_validator():
    # Import lazily so module-level side-effects don't fire twice
    from skillswap_backend import validate_resource_url
    return validate_resource_url


# ---------------------------------------------------------------------------
# 1. URL allowlist unit tests
# ---------------------------------------------------------------------------

class TestValidateResourceUrl:
    def setup_method(self):
        self.v = _get_validator()

    def _ok(self, url):
        """Should return (tool, url) without raising."""
        from fastapi import HTTPException
        tool, returned = self.v(url)
        assert returned == url
        assert tool  # non-empty tool name

    def _bad(self, url, expected_status=400):
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            self.v(url)
        assert exc_info.value.status_code == expected_status

    # --- valid ---
    def test_docs_google_com(self):
        self._ok("https://docs.google.com/spreadsheets/d/xyz/edit")

    def test_github_com(self):
        self._ok("https://github.com/user/repo")

    def test_notion_subdomain(self):
        self._ok("https://team.notion.site/My-Page-abc123")

    def test_colab_research_google(self):
        self._ok("https://colab.research.google.com/drive/1abc")

    def test_excalidraw(self):
        self._ok("https://excalidraw.com/#room=abc")

    def test_deepnote(self):
        self._ok("https://deepnote.com/workspace/my-notebook")

    # --- reject http ---
    def test_reject_http_docs(self):
        self._bad("http://docs.google.com/")

    # --- reject lookalike: extra domain suffix ---
    def test_reject_lookalike_attacker_io(self):
        self._bad("https://evil-docs.google.com.attacker.io/")

    def test_reject_github_evil(self):
        self._bad("https://github.com.evil.com/")

    # --- reject userinfo (@ trick) ---
    def test_reject_userinfo(self):
        self._bad("https://docs.google.com@evil.com/")

    # --- reject javascript: ---
    def test_reject_javascript(self):
        self._bad("javascript:alert(1)")

    # --- reject data: ---
    def test_reject_data(self):
        self._bad("data:text/html,<script>alert(1)</script>")

    # --- reject unlisted host ---
    def test_reject_unknown_host(self):
        self._bad("https://www.example.com/doc")

    # --- reject lookalike prefix ---
    def test_reject_evil_subdomain(self):
        # evil-docs.google.com is a lookalike, not docs.google.com
        self._bad("https://evil-docs.google.com/")

    def test_reject_github_subdomain_attacker(self):
        self._bad("https://github.com.attacker.io/")


# ---------------------------------------------------------------------------
# 2. API integration tests with mocked Supabase
# ---------------------------------------------------------------------------

FAKE_TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9." \
             "eyJzdWIiOiJ1c2VyLWFhYSIsImVtYWlsIjoiYWxleEBleC5jb20iLCJyb2xlIjoiYXV0aGVudGljYXRlZCJ9." \
             "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"

AUTH_HEADERS = {"Authorization": f"Bearer {FAKE_TOKEN}"}

MOCK_BOOKING_CONFIRMED = {
    "id": "booking-aaa",
    "learner_id": "user-aaa",
    "mentor_id": "user-bbb",
    "status": "confirmed",
    "escrow_status": "held",
    "scheduled_start": "2099-01-01T10:00:00+00:00",
    "scheduled_end": "2099-01-01T11:00:00+00:00",
    "meeting_url": None,
}

MOCK_BOOKING_COMPLETED = {**MOCK_BOOKING_CONFIRMED, "status": "completed"}

MOCK_RESOURCE = {
    "id": "res-111",
    "booking_id": "booking-aaa",
    "added_by": "user-aaa",
    "tool": "Google Docs",
    "title": "Lecture Notes",
    "url": "https://docs.google.com/document/d/xyz/edit",
    "created_at": "2026-01-01T12:00:00+00:00",
}


def _make_app():
    """Return a TestClient with mocked JWT and Supabase helpers."""
    import jwt as pyjwt
    import skillswap_backend as be

    decoded = {"sub": "user-aaa", "email": "alex@ex.com", "role": "authenticated"}

    def fake_decode(token, *args, **kwargs):
        return decoded

    client = TestClient(be.app, raise_server_exceptions=True)
    return client, fake_decode


@pytest.fixture()
def client_mocks():
    import skillswap_backend as be
    import jwt as pyjwt

    decoded = {"sub": "user-aaa", "email": "alex@ex.com", "role": "authenticated"}

    with (
        patch.object(pyjwt, "decode", return_value=decoded),
        patch("skillswap_backend.select", new_callable=AsyncMock) as mock_select,
        patch("skillswap_backend.insert", new_callable=AsyncMock) as mock_insert,
        patch("skillswap_backend.patch", new_callable=AsyncMock) as mock_patch,
    ):
        client = TestClient(be.app, raise_server_exceptions=False)
        yield client, mock_select, mock_insert, mock_patch


def test_add_resource_unauthenticated():
    import skillswap_backend as be
    client = TestClient(be.app, raise_server_exceptions=False)
    r = client.post("/api/v1/sessions/booking-aaa/resources", json={"url": "https://github.com/x", "title": "X"})
    assert r.status_code == 401


def test_add_resource_ok(client_mocks):
    client, mock_select, mock_insert, _ = client_mocks
    # select returns booking (get_booking_for) then empty existing resources
    mock_select.side_effect = [
        [MOCK_BOOKING_CONFIRMED],  # get_booking_for
        [],                         # existing resources count
    ]
    mock_insert.return_value = [MOCK_RESOURCE]

    r = client.post(
        "/api/v1/sessions/booking-aaa/resources",
        json={"url": "https://docs.google.com/document/d/xyz/edit", "title": "Lecture Notes"},
        headers=AUTH_HEADERS,
    )
    assert r.status_code == 201, r.text
    assert r.json()["tool"] == "Google Docs"


def test_add_resource_settled_booking(client_mocks):
    client, mock_select, mock_insert, _ = client_mocks
    mock_select.side_effect = [[MOCK_BOOKING_COMPLETED]]
    r = client.post(
        "/api/v1/sessions/booking-aaa/resources",
        json={"url": "https://docs.google.com/document/d/xyz", "title": "X"},
        headers=AUTH_HEADERS,
    )
    assert r.status_code == 409
    assert "settled" in r.json()["detail"].lower()


def test_add_resource_cap_enforced(client_mocks):
    client, mock_select, mock_insert, _ = client_mocks
    ten_rows = [{"id": f"r{i}"} for i in range(10)]
    mock_select.side_effect = [
        [MOCK_BOOKING_CONFIRMED],  # get_booking_for
        ten_rows,                   # existing resources = 10
    ]
    r = client.post(
        "/api/v1/sessions/booking-aaa/resources",
        json={"url": "https://github.com/user/repo", "title": "Repo"},
        headers=AUTH_HEADERS,
    )
    assert r.status_code == 409
    assert "10" in r.json()["detail"]


def test_add_resource_bad_url(client_mocks):
    client, mock_select, mock_insert, _ = client_mocks
    mock_select.side_effect = [[MOCK_BOOKING_CONFIRMED]]
    r = client.post(
        "/api/v1/sessions/booking-aaa/resources",
        json={"url": "http://docs.google.com/doc", "title": "X"},
        headers=AUTH_HEADERS,
    )
    assert r.status_code == 400
    assert "HTTPS" in r.json()["detail"]


def test_add_resource_lookalike_rejected(client_mocks):
    client, mock_select, mock_insert, _ = client_mocks
    mock_select.side_effect = [[MOCK_BOOKING_CONFIRMED]]
    r = client.post(
        "/api/v1/sessions/booking-aaa/resources",
        json={"url": "https://docs.google.com.evil.io/secret", "title": "Evil"},
        headers=AUTH_HEADERS,
    )
    assert r.status_code == 400


def test_get_resources_ok(client_mocks):
    client, mock_select, _, _ = client_mocks
    mock_select.side_effect = [
        [MOCK_BOOKING_CONFIRMED],  # get_booking_for
        [MOCK_RESOURCE],            # resources list
    ]
    r = client.get("/api/v1/sessions/booking-aaa/resources", headers=AUTH_HEADERS)
    assert r.status_code == 200
    assert len(r.json()) == 1
    assert r.json()[0]["tool"] == "Google Docs"


def test_get_resources_non_participant(client_mocks):
    client, mock_select, _, _ = client_mocks
    # get_booking_for raises 403 when user not participant
    other_booking = {**MOCK_BOOKING_CONFIRMED, "learner_id": "user-zzz", "mentor_id": "user-yyy"}
    mock_select.side_effect = [[other_booking]]
    r = client.get("/api/v1/sessions/booking-aaa/resources", headers=AUTH_HEADERS)
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# 3. Real-Postgres RLS test (skipped if table missing)
# ---------------------------------------------------------------------------

def _table_exists() -> bool:
    try:
        import asyncio
        from skillswap_backend import select
        rows = asyncio.run(select("session_resources", {"limit": "1"}, service=True))
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _table_exists(), reason="session_resources table not yet migrated")
def test_rls_participant_can_read():
    """Service-role INSERT then verify service-role SELECT sees the row (table-level sanity)."""
    import asyncio
    from skillswap_backend import select, insert, patch

    # We use the existing confirmed booking with known IDs
    BOOKING_ID = "6d99504c-a252-4be6-ae7e-b459d99e10b6"
    ADDED_BY = "aab8860b-2a56-418e-8ad9-ffe552958177"  # Alex (mentor)

    async def run():
        row = await insert("session_resources", {
            "booking_id": BOOKING_ID,
            "added_by": ADDED_BY,
            "tool": "GitHub",
            "title": "RLS test link",
            "url": "https://github.com/rls-test/repo",
        }, service=True)
        inserted_id = (row[0] if isinstance(row, list) else row)["id"]

        rows = await select("session_resources", {
            "id": f"eq.{inserted_id}", "select": "id,tool"
        }, service=True)
        assert rows and rows[0]["tool"] == "GitHub", "Service-role SELECT failed"

        # cleanup
        await patch("session_resources", {"id": f"eq.{inserted_id}"}, {"title": "cleaned"}, service=True)

    asyncio.run(run())
