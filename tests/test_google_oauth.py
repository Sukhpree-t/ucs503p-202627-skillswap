"""
tests/test_google_oauth.py — Mocked tests for SkillSwap Google OAuth flow.
No live Google API calls in CI (QR13 / Sprint 5 requirement).
"""
import json
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, patch

import skillswap_backend
from skillswap_backend import app, Caller


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def mock_mentor():
    return Caller(
        id="11111111-2222-3333-4444-555555555555",
        token="mock-jwt-mentor",
        email="mentor@thapar.edu",
        role="mentor",
    )


@pytest.mark.asyncio
async def test_google_authorize_generates_valid_url(mock_mentor):
    """Test that /auth/google/authorize produces an OAuth URL with PKCE and state."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        with patch("skillswap_backend.current_user", return_value=mock_mentor), \
             patch("skillswap_google._current_user", return_value=mock_mentor):
            
            res = await ac.get("/auth/google/authorize", headers={"Authorization": "Bearer mock-jwt-mentor"})
            assert res.status_code == 200
            data = res.json()
            assert "authorize_url" in data
            url = data["authorize_url"]
            assert "accounts.google.com" in url
            assert "response_type=code" in url
            assert "code_challenge=" in url
            assert "state=" in url
            assert "access_type=offline" in url
            assert "prompt=consent" in url


@pytest.mark.asyncio
async def test_google_callback_invalid_state():
    """Test that callback fails gracefully if state parameter is invalid or missing."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/auth/google/callback?code=mock_code&state=non_existent_state")
        assert res.status_code in (400, 503)


@pytest.mark.asyncio
async def test_google_callback_success(mock_mentor):
    """Test full callback with mock Google endpoints and Vault."""
    fake_state = "mock_valid_state_123"
    fake_verifier = "mock_verifier_xyz"
    state_payload = json.dumps({"user_id": mock_mentor.id, "code_verifier": fake_verifier})

    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.json = lambda: {"email": "mentor.google@gmail.com"}
    mock_http = AsyncMock()
    mock_http.get.return_value = mock_resp

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        with patch.object(skillswap_backend.skillswap_google, "_redis", new_callable=AsyncMock) as mock_redis, \
             patch("skillswap_google._http", mock_http), \
             patch("skillswap_google.exchange_code", new_callable=AsyncMock) as mock_exchange, \
             patch("skillswap_google._vault_store", new_callable=AsyncMock) as mock_vault, \
             patch("skillswap_google._upsert_connection", new_callable=AsyncMock) as mock_upsert:

            mock_redis.get.return_value = state_payload
            mock_exchange.return_value = {
                "access_token": "mock_access_token",
                "refresh_token": "mock_refresh_token_abc",
                "expires_in": 3600,
            }
            mock_vault.return_value = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

            res = await ac.get(f"/auth/google/callback?code=valid_code&state={fake_state}", follow_redirects=False)
            assert res.status_code == 302
            assert "profile?google=connected" in res.headers["location"]
            mock_vault.assert_called_once_with("mock_refresh_token_abc", f"google_refresh_{mock_mentor.id}")
            mock_upsert.assert_called_once()


@pytest.mark.asyncio
async def test_google_status_and_disconnect(mock_mentor):
    """Test /auth/google/status and /auth/google/disconnect routes."""
    mock_resp = AsyncMock()
    mock_resp.status_code = 200
    mock_resp.json = lambda: []
    mock_http = AsyncMock()
    mock_http.get.return_value = mock_resp
    mock_http.post.return_value = mock_resp

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        with patch("skillswap_backend.current_user", return_value=mock_mentor), \
             patch("skillswap_google._current_user", return_value=mock_mentor), \
             patch("skillswap_google._http", mock_http):

            # 1. Status when not connected
            with patch("skillswap_google._get_connection", new_callable=AsyncMock, return_value=None):
                res = await ac.get("/auth/google/status", headers={"Authorization": "Bearer mock-jwt"})
                assert res.status_code == 200
                assert res.json() == {"connected": False, "google_email": None}

            # 2. Status when connected
            mock_conn = {
                "user_id": mock_mentor.id,
                "google_email": "mentor@gmail.com",
                "vault_secret_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            }
            with patch("skillswap_google._get_connection", new_callable=AsyncMock, return_value=mock_conn):
                res = await ac.get("/auth/google/status", headers={"Authorization": "Bearer mock-jwt"})
                assert res.status_code == 200
                assert res.json() == {"connected": True, "google_email": "mentor@gmail.com"}

            # 3. Disconnect
            with patch("skillswap_google._get_connection", new_callable=AsyncMock, return_value=mock_conn), \
                 patch("skillswap_google._vault_retrieve", new_callable=AsyncMock, return_value="ref_token"), \
                 patch("skillswap_google._vault_delete", new_callable=AsyncMock), \
                 patch("skillswap_google._revoke_connection", new_callable=AsyncMock):

                res = await ac.delete("/auth/google/disconnect", headers={"Authorization": "Bearer mock-jwt"})
                assert res.status_code == 200
                assert res.json()["disconnected"] is True
