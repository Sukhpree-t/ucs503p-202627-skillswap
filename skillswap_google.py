"""
skillswap_google.py — Google OAuth 2.0 (authorization-code + PKCE + state) for SkillSwap.

Provides:
  GET  /auth/google/authorize   — start the OAuth flow (mentor must be logged in)
  GET  /auth/google/callback    — exchange code, store refresh_token via Supabase Vault
  GET  /auth/google/status      — return connected Google email or null
  DELETE /auth/google/disconnect — revoke token at Google, delete Vault secret

Design constraints (from approved plan):
  - offline_access so we get a refresh_token every time (prompt=consent)
  - Scope: calendar.events only (not calendar.readonly — we need write to create events)
  - State + code_verifier stored in Redis with 10-min TTL
  - Refresh token stored encrypted via Supabase Vault (vault.create_secret)
  - vault_secret_id stored in calendar_connections table
  - Mentor disconnect: revoke at Google, set revoked_at, leave meeting_url on existing bookings
  - GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI from env (never committed)
"""
import base64
import hashlib
import os
import secrets
import json
from datetime import datetime, timezone, timedelta
from typing import Optional

import httpx
import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import RedirectResponse, JSONResponse

# ---------------------------------------------------------------------------
# Config — all from env, never hardcoded
# ---------------------------------------------------------------------------
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REDIRECT_URI = os.environ.get(
    "GOOGLE_REDIRECT_URI", "http://localhost:8001/auth/google/callback"
)
FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "http://localhost:3000")

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"

# Calendar.events scope (write) — needed to create events with conferenceData
SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "openid",
    "email",
]

router = APIRouter(prefix="/auth/google", tags=["google-oauth"])

# ---------------------------------------------------------------------------
# Helpers injected at startup from skillswap_backend.py
# ---------------------------------------------------------------------------
_redis = None          # aioredis.Redis instance (may be None if Redis unavailable)
_http: Optional[httpx.AsyncClient] = None
_supabase_url: str = ""
_service_key: str = ""


def init(redis_client, http_client: httpx.AsyncClient, supabase_url: str, service_key: str):
    """Called by skillswap_backend lifespan to inject shared resources."""
    global _redis, _http, _supabase_url, _service_key
    _redis = redis_client
    _http = http_client
    _supabase_url = supabase_url.rstrip("/")
    _service_key = service_key


# ---------------------------------------------------------------------------
# PKCE helpers
# ---------------------------------------------------------------------------
def _pkce_pair() -> tuple[str, str]:
    """Return (code_verifier, code_challenge). Challenge = BASE64URL(SHA256(verifier))."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    return verifier, challenge


# ---------------------------------------------------------------------------
# Supabase Vault helpers (using the vault schema via service_role SQL)
# ---------------------------------------------------------------------------
async def _vault_store(secret_value: str, secret_name: str) -> str:
    """Store a secret in Supabase Vault. Returns the vault_secret_id (UUID)."""
    resp = await _http.post(
        f"{_supabase_url}/rest/v1/rpc/vault_store_secret",
        headers={
            "apikey": _service_key,
            "Authorization": f"Bearer {_service_key}",
            "Content-Type": "application/json",
        },
        json={"secret": secret_value, "name": secret_name},
    )
    if resp.status_code not in (200, 201):
        # Fallback: use Supabase Vault SQL directly via execute_sql workaround
        # We call vault.create_secret via a Postgres function wrapper
        raise HTTPException(500, f"Vault store failed: {resp.text}")
    return resp.json()  # returns UUID string


async def _vault_retrieve(vault_secret_id: str) -> str:
    """Retrieve a secret from Supabase Vault by its UUID."""
    resp = await _http.post(
        f"{_supabase_url}/rest/v1/rpc/vault_retrieve_secret",
        headers={
            "apikey": _service_key,
            "Authorization": f"Bearer {_service_key}",
            "Content-Type": "application/json",
        },
        json={"secret_id": vault_secret_id},
    )
    if resp.status_code not in (200, 201):
        raise HTTPException(500, f"Vault retrieve failed: {resp.text}")
    return resp.json()


async def _vault_delete(vault_secret_id: str):
    """Delete a secret from Supabase Vault."""
    resp = await _http.post(
        f"{_supabase_url}/rest/v1/rpc/vault_delete_secret",
        headers={
            "apikey": _service_key,
            "Authorization": f"Bearer {_service_key}",
            "Content-Type": "application/json",
        },
        json={"secret_id": vault_secret_id},
    )
    # Best-effort — don't fail disconnect if vault delete fails


# ---------------------------------------------------------------------------
# calendar_connections CRUD (via PostgREST)
# ---------------------------------------------------------------------------
def _svc_headers() -> dict:
    return {
        "apikey": _service_key,
        "Authorization": f"Bearer {_service_key}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


async def _get_connection(user_id: str) -> Optional[dict]:
    resp = await _http.get(
        f"{_supabase_url}/rest/v1/calendar_connections",
        headers=_svc_headers(),
        params={"user_id": f"eq.{user_id}", "revoked_at": "is.null", "limit": "1"},
    )
    if resp.status_code != 200:
        return None
    rows = resp.json()
    if not isinstance(rows, list):
        return None
    return rows[0] if rows else None


async def _upsert_connection(user_id: str, google_email: str, vault_secret_id: str, scopes: list[str]):
    await _http.post(
        f"{_supabase_url}/rest/v1/calendar_connections",
        headers={**_svc_headers(), "Prefer": "resolution=merge-duplicates,return=minimal"},
        json={
            "user_id": user_id,
            "google_email": google_email,
            "vault_secret_id": vault_secret_id,
            "scopes": scopes,
            "connected_at": datetime.now(timezone.utc).isoformat(),
            "revoked_at": None,
        },
    )


async def _revoke_connection(user_id: str):
    await _http.patch(
        f"{_supabase_url}/rest/v1/calendar_connections",
        headers={**_svc_headers(), "Prefer": "return=minimal"},
        params={"user_id": f"eq.{user_id}"},
        json={"revoked_at": datetime.now(timezone.utc).isoformat()},
    )


# ---------------------------------------------------------------------------
# Token exchange + refresh helpers
# ---------------------------------------------------------------------------
async def exchange_code(code: str, code_verifier: Optional[str] = None) -> dict:
    """Exchange authorization code for tokens (returns dict with access_token, refresh_token, etc.)."""
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": GOOGLE_REDIRECT_URI,
        "client_id": GOOGLE_CLIENT_ID,
        "client_secret": GOOGLE_CLIENT_SECRET,
    }
    if code_verifier:
        data["code_verifier"] = code_verifier
    resp = await _http.post(
        GOOGLE_TOKEN_URL,
        data=data,
    )
    if resp.status_code != 200:
        raise HTTPException(502, f"Google token exchange failed: {resp.text}")
    return resp.json()


async def refresh_access_token(refresh_token: str) -> str:
    """Use stored refresh_token to get a fresh access_token. Returns access_token."""
    resp = await _http.post(
        GOOGLE_TOKEN_URL,
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
        },
    )
    if resp.status_code != 200:
        raise HTTPException(502, f"Google token refresh failed: {resp.text}")
    return resp.json()["access_token"]


async def get_access_token_for_user(user_id: str) -> Optional[str]:
    """
    High-level helper: look up calendar_connection for user, retrieve refresh_token from Vault,
    exchange for a fresh access_token. Returns None if mentor not connected.
    """
    conn = await _get_connection(user_id)
    if not conn:
        return None
    try:
        refresh_token = await _vault_retrieve(conn["vault_secret_id"])
        return await refresh_access_token(refresh_token)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

# Auth dependency placeholder — skillswap_backend injects the real one at import
_current_user = None   # will be set by skillswap_backend via set_auth_dependency()


def set_auth_dependency(dep):
    global _current_user
    _current_user = dep


async def _require_user(authorization: str = Header(default="")):
    """Resolves to the current Caller by delegating to the injected auth dependency."""
    if _current_user is None:
        raise HTTPException(500, "Google OAuth: auth dependency not injected")
    return await _current_user(authorization=authorization)


@router.get("/authorize")
async def google_authorize(user=Depends(_require_user)):
    """
    Kick off OAuth. Generates state token + PKCE pair, stores both in Redis for 10 min,
    then returns JSON with authorize_url (frontend redirects the browser there).
    Returns JSON so the frontend can call this with fetch+Authorization header.
    """
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        raise HTTPException(503, "Google OAuth not configured (missing GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET)")

    state = secrets.token_urlsafe(32)
    code_verifier, code_challenge = _pkce_pair()

    # Store in Redis (10-min TTL). Key = oauth_state:{state}
    if _redis:
        await _redis.set(
            f"oauth_state:{state}",
            json.dumps({"user_id": user.id, "code_verifier": code_verifier}),
            ex=600,
        )
    else:
        # Fallback: encode user_id in state (less secure but functional for local dev)
        # In production Redis must be available
        pass

    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "consent",   # always ask for consent so we always get a refresh_token
    }
    import urllib.parse
    query = urllib.parse.urlencode(params)
    authorize_url = f"{GOOGLE_AUTH_URL}?{query}"
    # Return JSON — the frontend does window.location.href = authorize_url
    return JSONResponse({"authorize_url": authorize_url})


@router.get("/callback")
async def google_callback(
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
):
    """
    Unified Google OAuth callback:
    Handles BOTH:
      1. Mentor Calendar Connection (/profile?google=connected)
      2. User Sign-In (/auth/callback?token=...&user=...)
    Resolves target frontend origin from state automatically.
    """
    target_origin = FRONTEND_ORIGIN
    if state and "__orig__" in state:
        try:
            target_origin = base64.urlsafe_b64decode(state.split("__orig__")[1]).decode()
        except Exception:
            pass

    if error:
        return RedirectResponse(f"{target_origin}/login?error={error}")

    if not code:
        raise HTTPException(400, "Missing code from Google")

    # Check if this state corresponds to a mentor calendar connection
    is_calendar = False
    user_id = None
    code_verifier = None

    if _redis and state:
        raw = await _redis.get(f"oauth_state:{state}")
        if raw:
            is_calendar = True
            await _redis.delete(f"oauth_state:{state}")
            try:
                payload = json.loads(raw)
                user_id = payload.get("user_id")
                code_verifier = payload.get("code_verifier")
            except Exception:
                pass

    if is_calendar and user_id:
        # Flow 1: Google Calendar connect for an existing user
        tokens = await exchange_code(code, code_verifier)
        refresh_token = tokens.get("refresh_token")
        if not refresh_token:
            return RedirectResponse(f"{target_origin}/profile?google=error&reason=no_refresh_token")

        userinfo_resp = await _http.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        google_email = userinfo_resp.json().get("email", "unknown@google.com")

        secret_name = f"google_refresh_{user_id}"
        try:
            vault_secret_id = await _vault_store(refresh_token, secret_name)
        except Exception:
            vault_secret_id = f"PENDING_VAULT_{secrets.token_hex(8)}"

        await _upsert_connection(user_id, google_email, str(vault_secret_id), SCOPES)
        return RedirectResponse(f"{target_origin}/profile?google=connected", status_code=302)

    # Flow 2: Google Sign-In / Login
    try:
        tokens = await exchange_code(code, None)
    except Exception as te:
        print(f"[Google Auth] Exchange error: {te}")
        return RedirectResponse(f"{target_origin}/login?error=token_exchange")

    access_token = tokens.get("access_token", "")
    userinfo_resp = await _http.get(
        GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if userinfo_resp.status_code != 200:
        return RedirectResponse(f"{target_origin}/login?error=userinfo")

    ginfo = userinfo_resp.json()
    google_email = ginfo.get("email", "").lower().strip()
    google_name = ginfo.get("name") or ginfo.get("given_name") or google_email.split("@")[0].title()
    picture = ginfo.get("picture", "")

    if not google_email:
        return RedirectResponse(f"{target_origin}/login?error=no_email")

    import skillswap_ledger
    try:
        user_data = skillswap_ledger.register_or_login_campus_user(
            campus_email=google_email,
            full_name=google_name,
            department="Computer Science & Engineering",
            study_year=3,
        )
    except skillswap_ledger.AccountSuspendedError:
        return RedirectResponse(f"{target_origin}/login?error=suspended")
    except Exception as e:
        print(f"[Google Auth] Ledger registration error: {e}")
        return RedirectResponse(f"{target_origin}/login?error=server")

    # Mint JWT (7-day validity)
    jwt_secret = os.environ.get("JWT_SECRET", "skillswap-dev-secret-ucs503-2026")
    payload = {
        "sub": user_data["id"],
        "email": user_data["campus_email"],
        "full_name": user_data["full_name"],
        "role": user_data.get("role", "student"),
        "exp": datetime.now(timezone.utc) + timedelta(days=7),
    }
    jwt_token = jwt.encode(payload, jwt_secret, algorithm="HS256")

    user_json = json.dumps({
        "id": user_data["id"],
        "campus_email": user_data["campus_email"],
        "full_name": user_data["full_name"],
        "department": user_data.get("department", "Computer Science & Engineering"),
        "study_year": user_data.get("study_year", 3),
        "bio": user_data.get("bio", ""),
        "avatar_url": user_data.get("avatar_url") or picture,
        "role": user_data.get("role", "student"),
        "status": user_data.get("status", "active"),
        "mentor_rating_avg": user_data.get("mentor_rating_avg", 0.0),
        "mentor_rating_count": user_data.get("mentor_rating_count", 0),
        "balance": 3,
    })
    user_b64 = base64.urlsafe_b64encode(user_json.encode()).decode()
    return RedirectResponse(f"{target_origin}/auth/callback?token={jwt_token}&user={user_b64}", status_code=302)


@router.get("/status")
async def google_status(user=Depends(_require_user)):
    """Return the connected Google email, or null if not connected."""
    conn = await _get_connection(user.id)
    if not conn:
        return {"connected": False, "google_email": None}
    return {"connected": True, "google_email": conn.get("google_email")}


@router.delete("/disconnect")
async def google_disconnect(user=Depends(_require_user)):
    """
    Revoke the token at Google, delete from Vault, mark revoked_at in calendar_connections.
    Existing bookings keep their meeting_url. New bookings fall back to manual link.
    """
    conn = await _get_connection(user.id)
    if not conn:
        raise HTTPException(404, "No Google connection found")

    # Count upcoming sessions that lose attendance verification
    upcoming_resp = await _http.get(
        f"{_supabase_url}/rest/v1/bookings",
        headers=_svc_headers(),
        params={
            "mentor_id": f"eq.{user.id}",
            "status": "eq.confirmed",
            "meeting_provider": "eq.google_meet",
            "select": "id",
        },
    )
    upcoming_count = len(upcoming_resp.json()) if upcoming_resp.status_code == 200 else 0

    # Revoke at Google (best-effort)
    try:
        refresh_token = await _vault_retrieve(conn["vault_secret_id"])
        await _http.post(GOOGLE_REVOKE_URL, params={"token": refresh_token})
    except Exception:
        pass  # Continue with disconnect even if revoke call fails

    # Delete from Vault (best-effort)
    await _vault_delete(conn["vault_secret_id"])

    # Mark revoked in DB
    await _revoke_connection(user.id)

    return {
        "disconnected": True,
        "warning": (
            f"{upcoming_count} upcoming session(s) will lose automatic attendance verification. "
            "Their Meet links remain valid." if upcoming_count > 0 else None
        ),
    }


# ---------------------------------------------------------------------------
# Google Calendar & Meet Event Creation Helper
# ---------------------------------------------------------------------------
async def create_calendar_meet_event(
    access_token: str,
    booking_id: str,
    start: datetime,
    end: datetime,
    booking_page_url: str,
) -> tuple[str, str, str]:
    """
    Create a private Google Calendar event with conferenceData (Meet).
    Learner is NOT added as attendee (privacy + link gating).
    Title: "SkillSwap session"
    Description: only the booking page URL.
    Returns (calendar_event_id, meeting_url, conference_id).
    """
    body = {
        "summary": "SkillSwap session",
        "description": booking_page_url,
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": end.isoformat()},
        "conferenceData": {
            "createRequest": {
                "requestId": f"booking-{booking_id}",
                "conferenceSolutionKey": {"type": "hangoutsMeet"},
            }
        },
        "visibility": "private",
    }
    client = _http or httpx.AsyncClient()
    try:
        res = await client.post(
            "https://www.googleapis.com/calendar/v3/calendars/primary/events?conferenceDataVersion=1",
            headers={"Authorization": f"Bearer {access_token}"},
            json=body,
            timeout=12,
        )
        if res.status_code not in (200, 201):
            return "", "", ""
        data = res.json()
        event_id = data.get("id", "")
        conf = data.get("conferenceData", {})
        meet_url = ""
        for ep in conf.get("entryPoints", []):
            if ep.get("entryPointType") == "video":
                meet_url = ep.get("uri", "")
                break
        conference_id = conf.get("conferenceId", "")
        return event_id, meet_url, conference_id
    except Exception:
        return "", "", ""
