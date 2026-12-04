"""
SkillSwap FastAPI backend (talks to Supabase Postgres via PostgREST + RPC, Redis for locks/heartbeats)

requirements.txt
    fastapi
    uvicorn[standard]
    httpx
    redis>=5
    pyjwt
    sentence-transformers      # 384-dim all-MiniLM-L6-v2, matches vector(384) in the schema
    pydantic>=2

.env
    SUPABASE_URL=https://<project>.supabase.co
    SUPABASE_ANON_KEY=...
    SUPABASE_SERVICE_KEY=...          # server only, never ship to the browser
    REDIS_URL=rediss://default:<pw>@<host>.upstash.io:6379
    JITSI_DOMAIN=meet.yourdomain.com  # must be a JWT-enabled Jitsi (self-hosted or 8x8 JaaS)
    JITSI_APP_ID=skillswap
    JITSI_APP_SECRET=<shared secret>
    FRONTEND_ORIGIN=http://localhost:3000

Run:  uvicorn skillswap_backend:app --reload
(Split into routers/services once it grows: auth.py, booking.py, session.py, disputes.py, admin.py.)
"""
import asyncio
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import httpx
import jwt  # PyJWT
import redis.asyncio as aioredis
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://fuaxsnqlwbcdkzgmredt.supabase.co").rstrip("/")
ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImZ1YXhzbnFsd2JjZGt6Z21yZWR0Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTUyNDg5MTUsImV4cCI6MjExMDgyNDkxNX0.NkaPQGZOCA_QMNs2seqw1yTUsmfxLEbephC631EXCvY")
SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", ANON_KEY)
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0")
JITSI_DOMAIN = os.environ.get("JITSI_DOMAIN", "meet.example.com")
JITSI_APP_ID = os.environ.get("JITSI_APP_ID", "skillswap")
JITSI_APP_SECRET = os.environ.get("JITSI_APP_SECRET", "change-me")
FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "http://localhost:3000")
JWT_SECRET = os.environ.get("JWT_SECRET", "skillswap-dev-secret-ucs503-2026")
USE_LOCAL_DB = os.environ.get("USE_LOCAL_DB", "0") == "1"
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "")
GOOGLE_REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI", "http://localhost:8001/auth/google/callback")

import skillswap_ledger
import skillswap_rpc
import skillswap_daily
import skillswap_google
skillswap_ledger.init_db()

LOCK_TTL_SECONDS = 30            # QR6
HEARTBEAT_TTL_SECONDS = 30
JOIN_EARLY = timedelta(minutes=10)
ROOM_AFTER_END = timedelta(minutes=15)
SWEEP_INTERVAL_SECONDS = 30

# ---------------------------------------------------------------------------
# US-24: Collaboration link allowlist
# ---------------------------------------------------------------------------
RESOURCE_ALLOWLIST: dict[str, str] = {
    "colab.research.google.com": "Google Colab",
    "docs.google.com": "Google Docs",
    "drive.google.com": "Google Drive",
    "figma.com": "Figma",
    "miro.com": "Miro",
    "canva.com": "Canva",
    "excalidraw.com": "Excalidraw",
    "tldraw.com": "tldraw",
    "kaggle.com": "Kaggle",
    "github.com": "GitHub",
    "replit.com": "Replit",
    "codesandbox.io": "CodeSandbox",
    "stackblitz.com": "StackBlitz",
    "codepen.io": "CodePen",
    "notion.so": "Notion",
    "notion.site": "Notion",
    "overleaf.com": "Overleaf",
    "app.diagrams.net": "draw.io",
    "hackmd.io": "HackMD",
    "deepnote.com": "Deepnote",
}

RESOURCE_LINK_CAP = 10


def validate_resource_url(url: str) -> tuple[str, str]:
    """Return (tool_name, url) or raise HTTPException 400."""
    low = url.lower().lstrip()
    if low.startswith("javascript:") or low.startswith("data:"):
        raise HTTPException(400, "URL scheme not allowed (javascript: / data: rejected)")
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise HTTPException(400, "Only HTTPS links are allowed")
    if parsed.username or parsed.password:
        raise HTTPException(400, "URLs with embedded credentials are not allowed")
    host = (parsed.hostname or "").lower()
    if not host:
        raise HTTPException(400, "URL must have a valid hostname")
    for allowed, tool_name in RESOURCE_ALLOWLIST.items():
        if host == allowed or host.endswith("." + allowed):
            return tool_name, url
    raise HTTPException(
        400,
        f"Host '{host}' is not in the allowed collaboration tools list. "
        "Allowed: Google Docs, Figma, GitHub, Notion, Excalidraw, and others.",
    )

http: Optional[httpx.AsyncClient] = httpx.AsyncClient(timeout=15)
redis: Any = None
_embedder = None


def get_http_client() -> httpx.AsyncClient:
    global http
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if http is None or http.is_closed or getattr(http, "_loop_ref", None) != loop:
        http = httpx.AsyncClient(timeout=15)
        setattr(http, "_loop_ref", loop)
    return http


# ----------------------------------------------------------------------------
# lifespan: shared clients + no-show sweeper
# ----------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    global http, redis
    http = httpx.AsyncClient(timeout=15)
    skillswap_ledger.init_db()
    sweeper = None
    try:
        redis = aioredis.from_url(REDIS_URL, decode_responses=True)
        await redis.ping()
        sweeper = asyncio.create_task(no_show_sweeper())
    except Exception as e:
        print(f"[Warning] Redis not connected ({e}). Running with local in-memory fallback.")
        redis = None

    # Wire Google OAuth module
    skillswap_google.init(redis, http, SUPABASE_URL, SERVICE_KEY)

    yield

    if sweeper:
        sweeper.cancel()
    await http.aclose()
    if redis:
        await redis.aclose()


app = FastAPI(title="SkillSwap API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r".*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ----------------------------------------------------------------------------
# Supabase helpers
# ----------------------------------------------------------------------------
ERROR_MAP = {
    "SLOT_UNAVAILABLE": (409, "This slot is no longer available."),
    "INSUFFICIENT_BALANCE": (402, "Not enough credits. Teach a session to earn more."),
    "OWN_SLOT": (400, "You cannot book your own slot."),
    "FORBIDDEN": (403, "You are not part of this booking."),
    "ADMIN_ONLY": (403, "Admin access required."),
    "NOT_SETTLEABLE": (409, "This session has already been settled."),
    "ALREADY_SETTLED": (409, "This session is already settled, so a dispute can no longer be raised."),
    "ALREADY_RESOLVED": (409, "This dispute was already resolved."),
    "INVALID_SPLIT": (422, "Split amount must be between 1 and cost - 1."),
    "INVALID_OUTCOME": (422, "Outcome must be refund_learner, pay_mentor or split."),
    "NOT_REFUNDABLE": (409, "Escrow is no longer held for this booking."),
    "duplicate key": (409, "A dispute is already open for this session."),
}


def raise_from_pg(r: httpx.Response):
    try:
        msg = r.json().get("message", "") + " " + r.json().get("details", "")
    except Exception:
        msg = r.text
    for key, (code, text) in ERROR_MAP.items():
        if key in msg:
            raise HTTPException(code, text)
    raise HTTPException(500, f"Database error: {msg[:200]}")


def _headers(token: Optional[str], service: bool):
    # Always use valid Supabase API key for PostgREST transport; user identity is passed via RPC params
    bearer = SERVICE_KEY if service else ANON_KEY
    return {"apikey": ANON_KEY, "Authorization": f"Bearer {bearer}"}


async def rpc(fn: str, params: dict, token: Optional[str] = None, service: bool = False):
    c = get_http_client()
    r = await c.post(f"{SUPABASE_URL}/rest/v1/rpc/{fn}", json=params, headers=_headers(token, service))
    if r.status_code >= 400:
        raise_from_pg(r)
    return r.json() if r.content else None


async def select(table: str, params: dict, token: Optional[str] = None, service: bool = False):
    c = get_http_client()
    r = await c.get(f"{SUPABASE_URL}/rest/v1/{table}", params=params, headers=_headers(token, service))
    if r.status_code >= 400:
        raise_from_pg(r)
    return r.json()


async def insert(table: str, row: dict, token: Optional[str] = None, service: bool = False):
    c = get_http_client()
    h = {**_headers(token, service), "Prefer": "return=representation"}
    r = await c.post(f"{SUPABASE_URL}/rest/v1/{table}", json=row, headers=h)
    if r.status_code >= 400:
        raise_from_pg(r)
    return r.json()


async def patch(table: str, match: dict, values: dict, token: Optional[str] = None, service: bool = False):
    c = get_http_client()
    h = {**_headers(token, service), "Prefer": "return=representation"}
    r = await c.patch(f"{SUPABASE_URL}/rest/v1/{table}", params=match, json=values, headers=h)
    if r.status_code >= 400:
        raise_from_pg(r)
    return r.json()


async def delete_row(table: str, match: dict, token: Optional[str] = None, service: bool = False):
    c = get_http_client()
    h = {**_headers(token, service), "Prefer": "return=minimal"}
    r = await c.delete(f"{SUPABASE_URL}/rest/v1/{table}", params=match, headers=h)
    if r.status_code >= 400:
        raise_from_pg(r)
    return True


# ----------------------------------------------------------------------------
# Auth: validate token via local JWT secret or Supabase Auth
# ----------------------------------------------------------------------------
class Caller(BaseModel):
    id: str
    token: str
    email: Optional[str] = None
    role: str = "peer"


async def current_user(authorization: str = Header(default="")) -> Caller:
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Missing bearer token")
    token = authorization.split(" ", 1)[1]

    # 1. Try local JWT verification
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        user_id = payload.get("sub")
        email = payload.get("email")
        role = payload.get("role", "peer")
        if user_id:
            try:
                prof = skillswap_ledger.get_profile_data(user_id)
                if prof.get("status") == "suspended":
                    raise HTTPException(403, "Account suspended: contact an admin")
                return Caller(id=user_id, token=token, email=email, role=role)
            except Exception:
                return Caller(id=user_id, token=token, email=email, role=role)
    except jwt.PyJWTError:
        pass

    # 2. Fallback to Supabase Auth if remote is configured
    if "localhost" not in SUPABASE_URL:
        r = await get_http_client().get(f"{SUPABASE_URL}/auth/v1/user", headers={"apikey": ANON_KEY, "Authorization": f"Bearer {token}"})
        if r.status_code != 200:
            raise HTTPException(401, "Invalid or expired session")
        u = r.json()
        prof = await select("profiles", {"id": f"eq.{u['id']}", "select": "status,suspension_reason,role"}, service=True)
        if prof and prof[0]["status"] == "suspended":
            raise HTTPException(403, f"Account suspended: {prof[0].get('suspension_reason') or 'contact an admin'}")
        role = prof[0].get("role", "peer") if prof else "peer"
        return Caller(id=u["id"], token=token, email=u.get("email"), role=role)

    raise HTTPException(401, "Invalid or expired session token")


async def require_admin(user: Caller = Depends(current_user)) -> Caller:
    if user.role != "admin":
        raise HTTPException(403, "Admin access required.")
    return user


# Wire Google OAuth router (must be after current_user is defined)
skillswap_google.set_auth_dependency(current_user)
app.include_router(skillswap_google.router)


# ----------------------------------------------------------------------------
# SPRINT 1: US-01 Campus SSO & Authentication
# ----------------------------------------------------------------------------
@app.get("/config")
async def get_app_config():
    return {
        "starter_credits": skillswap_ledger.DEFAULT_STARTER_CREDITS,
        "campus_domain": "thapar.edu",
        "campus_node": "Campus Peer Exchange (UCS503)",
    }


class CampusLoginIn(BaseModel):
    email: str = Field(min_length=3)
    full_name: Optional[str] = None
    department: Optional[str] = "Computer Science & Engineering"
    study_year: Optional[int] = 3


def _resolve_frontend_origin(request: Request) -> str:
    """Resolve originating frontend URL so OAuth redirects back to the caller."""
    combined = " ".join([
        request.headers.get("origin", ""),
        request.headers.get("referer", ""),
        request.headers.get("x-forwarded-host", ""),
    ])
    if "skillswap-nine-lake.vercel.app" in combined:
        return "https://skillswap-nine-lake.vercel.app"
    if "localhost:3000" in combined:
        return "http://localhost:3000"
    return FRONTEND_ORIGIN


def _hydrate_local_user_from_supabase(supa_prof: dict, balance: int = 3) -> dict:
    """Mirror an existing Supabase profile + account into local SQLite while preserving zero-sum ledger invariant."""
    import uuid as _uuid
    uid = supa_prof["id"]
    email = (supa_prof.get("campus_email") or "").strip().lower()
    full_name = supa_prof.get("full_name") or (email.split("@")[0].title() if email else "Peer Learner")
    avatar_url = supa_prof.get("avatar_url") or f"https://api.dicebear.com/7.x/bottts/svg?seed={email or uid}"
    dept = supa_prof.get("department") or "Computer Science & Engineering"
    year = supa_prof.get("study_year") or 3
    if not isinstance(year, int) or not (1 <= year <= 6):
        year = 3
    bio = supa_prof.get("bio") or "Peer learner and mentor eager to exchange skills."
    role = supa_prof.get("role") if supa_prof.get("role") in ("peer", "admin") else "peer"
    status = supa_prof.get("status") if supa_prof.get("status") in ("active", "suspended") else "active"
    target_balance = max(0, int(balance))
    now = datetime.now(timezone.utc).isoformat()

    conn = skillswap_ledger.get_connection()
    try:
        with conn:
            # Remove any stale local placeholder for the same email with a different UUID
            if email:
                stale = conn.execute(
                    "SELECT id FROM profiles WHERE campus_email = ? AND id != ?", (email, uid)
                ).fetchone()
                if stale:
                    conn.execute("DELETE FROM accounts WHERE owner_id = ?", (stale["id"],))
                    conn.execute("DELETE FROM profiles WHERE id = ?", (stale["id"],))

            existing = conn.execute("SELECT id FROM profiles WHERE id = ?", (uid,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE profiles
                    SET full_name = ?, avatar_url = ?, department = ?, study_year = ?,
                        bio = ?, role = ?, status = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (full_name, avatar_url, dept, year, bio, role, status, now, uid),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO profiles (id, campus_email, full_name, avatar_url, department, study_year, bio, role, status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (uid, email, full_name, avatar_url, dept, year, bio, role, status, now, now),
                )

            mint_acc = conn.execute("SELECT id, balance FROM accounts WHERE kind = 'mint'").fetchone()
            if not mint_acc:
                mint_id = str(_uuid.uuid4())
                conn.execute(
                    "INSERT INTO accounts (id, kind, owner_id, balance, created_at) VALUES (?, 'mint', NULL, 0, ?)",
                    (mint_id, now),
                )
            else:
                mint_id = mint_acc["id"]

            # Keep SUM(accounts.balance) == 0 before applying double-entry delta
            non_mint_sum = conn.execute(
                "SELECT COALESCE(SUM(balance), 0) AS total FROM accounts WHERE kind != 'mint'"
            ).fetchone()["total"]
            conn.execute("UPDATE accounts SET balance = ? WHERE id = ?", (-non_mint_sum, mint_id))

            acc = conn.execute("SELECT id, balance FROM accounts WHERE owner_id = ?", (uid,)).fetchone()
            if not acc:
                acc_id = str(_uuid.uuid4())
                conn.execute(
                    "INSERT INTO accounts (id, kind, owner_id, balance, created_at) VALUES (?, 'user', ?, 0, ?)",
                    (acc_id, uid, now),
                )
                current_balance = 0
            else:
                acc_id = acc["id"]
                current_balance = acc["balance"]

            delta = target_balance - current_balance
            if delta > 0:
                skillswap_ledger.post_transfer(
                    from_acc_id=mint_id,
                    to_acc_id=acc_id,
                    amount=delta,
                    tx_type="starter_grant",
                    description="Synced balance from Supabase",
                    conn=conn,
                )
            elif delta < 0:
                skillswap_ledger.post_transfer(
                    from_acc_id=acc_id,
                    to_acc_id=mint_id,
                    amount=-delta,
                    tx_type="settlement",
                    description="Reconciled balance from Supabase",
                    conn=conn,
                )
    finally:
        conn.close()

    return {
        "id": uid,
        "campus_email": email,
        "full_name": full_name,
        "avatar_url": avatar_url,
        "department": dept,
        "study_year": year,
        "bio": bio,
        "role": role,
        "status": status,
        "balance": target_balance,
    }


async def _upsert_user_across_stores(
    email: str,
    full_name: str,
    department: str = "Computer Science & Engineering",
    study_year: int = 3,
    avatar_url: Optional[str] = None,
) -> dict:
    """
    Look up or register user while keeping Supabase and local SQLite UUIDs identical.
    """
    email_norm = email.strip().lower()
    if not USE_LOCAL_DB:
        try:
            supa_rows = await select("profiles", {"campus_email": f"eq.{email_norm}"}, service=True)
            if supa_rows:
                sp = supa_rows[0]
                if sp.get("status") == "suspended":
                    raise skillswap_ledger.AccountSuspendedError(
                        sp.get("suspension_reason") or "Account suspended by campus administrator"
                    )
                if avatar_url and sp.get("avatar_url") != avatar_url:
                    try:
                        await patch("profiles", {"id": f"eq.{sp['id']}"}, {"avatar_url": avatar_url}, service=True)
                        sp["avatar_url"] = avatar_url
                    except Exception:
                        pass
                acc_rows = await select("accounts", {"owner_id": f"eq.{sp['id']}", "kind": "eq.user"}, service=True)
                if not acc_rows:
                    await insert("accounts", {"owner_id": sp["id"], "kind": "user", "balance": 3}, service=True)
                    bal = 3
                else:
                    bal = acc_rows[0].get("balance", 3)
                return _hydrate_local_user_from_supabase(sp, balance=bal)
        except skillswap_ledger.AccountSuspendedError:
            raise
        except Exception as se:
            print(f"[Warning] Supabase lookup by email failed, falling back to local ledger: {se}")

    user_data = skillswap_ledger.register_or_login_campus_user(
        campus_email=email_norm,
        full_name=full_name,
        avatar_url=avatar_url,
        department=department,
        study_year=study_year,
    )

    if not USE_LOCAL_DB:
        try:
            supa_prof = await select("profiles", {"id": f"eq.{user_data['id']}"}, service=True)
            if not supa_prof:
                await insert("profiles", {
                    "id": user_data["id"],
                    "campus_email": user_data["campus_email"],
                    "full_name": user_data["full_name"],
                    "department": user_data.get("department") or department,
                    "study_year": user_data.get("study_year") or study_year,
                    "role": user_data.get("role") or "peer",
                    "status": user_data.get("status") or "active",
                    "avatar_url": avatar_url or user_data.get("avatar_url"),
                }, service=True)
            supa_acc = await select("accounts", {"owner_id": f"eq.{user_data['id']}", "kind": "eq.user"}, service=True)
            if not supa_acc:
                await insert("accounts", {
                    "owner_id": user_data["id"],
                    "kind": "user",
                    "balance": user_data.get("balance", 3),
                }, service=True)
        except Exception as se:
            print(f"[Warning] Failed to sync profile/account to Supabase: {se}")

    return user_data


def _is_allowed_edu_email(email: str) -> bool:
    """Allow only academic .edu email domains (e.g. student@thapar.edu or *.edu.in)."""
    import re
    em = (email or "").strip().lower()
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.edu(\.[a-z]{2})?$", em))


@app.post("/auth/campus-sso")
async def campus_sso_login(
    body: CampusLoginIn,
    x_sso_simulate_down: Optional[str] = Header(default=None),
):
    app_env = os.environ.get("APP_ENV", os.environ.get("NODE_ENV", "development")).lower()
    if app_env in ("production", "prod"):
        raise HTTPException(
            status_code=403,
            detail="Campus SSO simulated authentication is only permitted in development mode.",
        )

    if os.environ.get("SSO_FORCE_UNAVAILABLE") == "1" or x_sso_simulate_down == "true":
        raise HTTPException(
            status_code=503,
            detail="Campus SSO Identity Provider is currently unavailable. Please check campus network or try again later.",
        )

    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(400, "Please provide a valid campus email address (e.g., student@campus.edu).")
    if not _is_allowed_edu_email(email):
        raise HTTPException(403, "Only .edu campus email addresses are allowed.")

    full_name = body.full_name or email.split("@")[0].replace(".", " ").title()

    try:
        user_data = await _upsert_user_across_stores(
            email=email,
            full_name=full_name,
            department=body.department or "Computer Science & Engineering",
            study_year=body.study_year or 3,
        )
    except skillswap_ledger.AccountSuspendedError as se:
        raise HTTPException(
            status_code=403,
            detail=f"Account suspended: {se.reason}",
        )
    except skillswap_ledger.SSOUnavailableError as ue:
        raise HTTPException(
            status_code=503,
            detail=str(ue),
        )
    except Exception as e:
        raise HTTPException(500, f"Authentication error: {str(e)}")

    # Sign JWT token (valid for 7 days)
    payload = {
        "sub": user_data["id"],
        "email": user_data["campus_email"],
        "full_name": user_data["full_name"],
        "role": user_data.get("role", "peer"),
        "exp": datetime.now(timezone.utc) + timedelta(days=7),
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm="HS256")
    return {"token": token, "user": user_data}


@app.get("/auth/me")
async def get_current_user_profile(user: Caller = Depends(current_user)):
    return await get_my_profile(user)


@app.post("/auth/logout")
async def logout():
    return {"ok": True, "message": "Successfully logged out."}


# ----------------------------------------------------------------------------
# Google Sign-In (US-login-google) — works in production, any email domain
# ----------------------------------------------------------------------------
_GOOGLE_LOGIN_SCOPES = "openid email profile"
_GOOGLE_LOGIN_REDIRECT = os.environ.get(
    "GOOGLE_LOGIN_REDIRECT_URI",
    os.environ.get("GOOGLE_REDIRECT_URI", "http://localhost:8001/auth/google/callback"),
)
_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"


@app.get("/auth/google/login")
async def google_login_start(request: Request):
    """Redirect browser to Google OAuth consent screen for sign-in."""
    import urllib.parse, secrets as _secrets, base64
    nonce = _secrets.token_urlsafe(16)
    target_origin = _resolve_frontend_origin(request)
    encoded_origin = base64.urlsafe_b64encode(target_origin.encode()).decode()
    state = f"{nonce}__orig__{encoded_origin}"

    if redis:
        try:
            await redis.set(f"glogin:state:{state}", "1", ex=600)
        except Exception:
            pass
    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": _GOOGLE_LOGIN_REDIRECT,
        "response_type": "code",
        "scope": _GOOGLE_LOGIN_SCOPES,
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    url = _GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params)
    from fastapi.responses import RedirectResponse as _RR
    return _RR(url)


@app.get("/auth/google/login/callback")
async def google_login_callback(
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
):
    """Exchange code for tokens, upsert user, return JWT via redirect."""
    from fastapi.responses import RedirectResponse as _RR
    import urllib.parse, base64

    target_origin = FRONTEND_ORIGIN
    if state and "__orig__" in state:
        try:
            target_origin = base64.urlsafe_b64decode(state.split("__orig__")[1]).decode()
        except Exception:
            pass

    if error or not code:
        return _RR(f"{target_origin}/login?error={error or 'missing_code'}")

    if redis and state:
        try:
            ok = await redis.delete(f"glogin:state:{state}")
            if not ok:
                print(f"[Warning] Redis state not found for {state}, proceeding with Google exchange")
        except Exception:
            pass

    token_resp = await http.post(
        _GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri": _GOOGLE_LOGIN_REDIRECT,
            "grant_type": "authorization_code",
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if token_resp.status_code != 200:
        print(f"[Google Login] Token exchange failed: {token_resp.text}")
        return _RR(f"{target_origin}/login?error=token_exchange")

    tokens = token_resp.json()
    access_token = tokens.get("access_token", "")

    info_resp = await http.get(
        _GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if info_resp.status_code != 200:
        return _RR(f"{target_origin}/login?error=userinfo")

    ginfo = info_resp.json()
    google_email: str = ginfo.get("email", "").lower().strip()
    google_name: str = ginfo.get("name") or ginfo.get("given_name") or google_email.split("@")[0].title()
    picture: str = ginfo.get("picture", "")

    if not google_email:
        return _RR(f"{target_origin}/login?error=no_email")

    if not _is_allowed_edu_email(google_email):
        return _RR(f"{target_origin}/login?error=edu_only")

    try:
        user_data = await _upsert_user_across_stores(
            email=google_email,
            full_name=google_name,
            department="Computer Science & Engineering",
            study_year=3,
            avatar_url=picture or None,
        )
    except skillswap_ledger.AccountSuspendedError:
        return _RR(f"{target_origin}/login?error=suspended")
    except Exception as e:
        print(f"[Google Login] Upsert error: {e}")
        return _RR(f"{target_origin}/login?error=server")

    payload = {
        "sub": user_data["id"],
        "email": user_data["campus_email"],
        "full_name": user_data["full_name"],
        "role": user_data.get("role", "peer"),
        "exp": datetime.now(timezone.utc) + timedelta(days=7),
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm="HS256")

    import json as _json
    user_b64 = __import__("base64").urlsafe_b64encode(
        _json.dumps(user_data).encode()
    ).decode().rstrip("=")
    redirect_url = f"{target_origin}/auth/callback?token={urllib.parse.quote(token)}&user={user_b64}"
    return _RR(redirect_url, status_code=302)


# ----------------------------------------------------------------------------
# SPRINT 1: US-02 Manage Skill Profile
# ----------------------------------------------------------------------------
class ProfileUpdateIn(BaseModel):
    bio: Optional[str] = None
    department: Optional[str] = None
    study_year: Optional[int] = None


class SkillAddIn(BaseModel):
    skill_name: str = Field(min_length=1)
    kind: str = Field(pattern="^(offered|desired)$")
    level: str = Field(pattern="^(beginner|intermediate|advanced)$")
    hourly_rate_credits: Optional[int] = 1
    description: Optional[str] = None


async def _ensure_supabase_skills_synced(user_id: str, profile_data: dict):
    """Sync a user's SQLite skills into Supabase skills + user_skills tables."""
    if USE_LOCAL_DB:
        return
    try:
        all_items = [
            ("offered", sk) for sk in (profile_data.get("offered_skills") or [])
        ] + [
            ("desired", sk) for sk in (profile_data.get("desired_skills") or [])
        ]
        for kind, sk in all_items:
            sname = (sk.get("name") or "").strip()
            slug = (sk.get("slug") or sname.lower().replace(" ", "-").replace("&", "and")).strip()
            cat = sk.get("category") or "Peer Catalog"
            if not sname or not slug:
                continue

            # Find or create catalog skill in Supabase
            supa_skills = await select("skills", {"slug": f"eq.{slug}", "select": "id"}, service=True)
            if supa_skills:
                supa_skill_id = supa_skills[0]["id"]
            else:
                created = await insert("skills", {
                    "id": sk.get("skill_id"),
                    "name": sname,
                    "slug": slug,
                    "category": cat,
                }, service=True)
                supa_skill_id = created[0]["id"]

            # Upsert user_skills row in Supabase
            existing = await select(
                "user_skills",
                {"user_id": f"eq.{user_id}", "skill_id": f"eq.{supa_skill_id}", "kind": f"eq.{kind}", "select": "id"},
                service=True,
            )
            payload = {
                "level": sk.get("level") or "intermediate",
                "description": sk.get("description"),
                "hourly_rate_credits": sk.get("hourly_rate_credits") if kind == "offered" else None,
            }
            if existing:
                await patch("user_skills", {"id": f"eq.{existing[0]['id']}"}, payload, service=True)
            else:
                await insert("user_skills", {
                    "id": sk.get("id"),
                    "user_id": user_id,
                    "skill_id": supa_skill_id,
                    "kind": kind,
                    **payload,
                }, service=True)
    except Exception as se:
        print(f"[Warning] Failed to sync user_skills to Supabase: {se}")


async def _get_live_supabase_wallet(user_id: str, include_history: bool = False) -> dict:
    """Query live available balance, locked escrow balance, and optional ledger history from Supabase."""
    accs = await select("accounts", {"owner_id": f"eq.{user_id}", "kind": "eq.user", "select": "id,balance"}, service=True)
    if accs:
        acc_id = accs[0]["id"]
        available = int(accs[0].get("balance") or 0)
    else:
        acc_id = user_id
        available = 3

    held_bookings = await select(
        "bookings",
        {
            "or": f"(learner_id.eq.{user_id},mentor_id.eq.{user_id})",
            "escrow_status": "eq.held",
            "select": "id,cost_credits,status",
        },
        service=True,
    ) or []
    escrow = sum(
        int(b.get("cost_credits") or 0)
        for b in held_bookings
        if b.get("status") in ("confirmed", "in_progress", "disputed")
    )

    history = []
    if include_history and accs:
        rows = await select(
            "ledger_entries",
            {
                "account_id": f"eq.{acc_id}",
                "select": "transaction_id,direction,amount,created_at,ledger_transactions(id,type,description,created_at)",
                "order": "created_at.desc",
                "limit": "50",
            },
            service=True,
        ) or []
        for r in rows:
            tx = r.get("ledger_transactions") or {}
            tx_type = tx.get("type") or "transfer"
            amt = int(r.get("amount") or 0)
            direction = r.get("direction") or "credit"
            history.append({
                "transaction_id": r.get("transaction_id") or tx.get("id") or "",
                "type": tx_type,
                "description": tx.get("description") or tx_type.replace("_", " ").title(),
                "created_at": tx.get("created_at") or r.get("created_at"),
                "direction": direction,
                "amount": amt,
                "delta": amt if direction == "credit" else -amt,
            })

    return {
        "account_id": acc_id,
        "available_balance": available,
        "escrow_balance": escrow,
        "total_balance": available + escrow,
        "history": history,
    }


@app.get("/profile/me")
async def get_my_profile(user: Caller = Depends(current_user)):
    supa_prof_row = None
    live_wallet = None

    if not USE_LOCAL_DB:
        try:
            profs = await select("profiles", {"id": f"eq.{user.id}"}, service=True)
            if profs:
                supa_prof_row = profs[0]
            live_wallet = await _get_live_supabase_wallet(user.id, include_history=False)
        except Exception as se:
            print(f"[Warning] Failed to fetch live Supabase profile/wallet for {user.id}: {se}")

    try:
        prof = skillswap_ledger.get_profile_data(user.id)
    except ValueError:
        if not USE_LOCAL_DB and supa_prof_row:
            try:
                bal = live_wallet["available_balance"] if live_wallet else 3
                _hydrate_local_user_from_supabase(supa_prof_row, balance=bal)
                supa_usk = await select(
                    "user_skills",
                    {"user_id": f"eq.{user.id}", "select": "kind,level,description,hourly_rate_credits,skills(name)"},
                    service=True,
                )
                for row in (supa_usk or []):
                    sk_name = (row.get("skills") or {}).get("name")
                    if sk_name:
                        skillswap_ledger.add_user_skill(
                            user_id=user.id,
                            skill_name=sk_name,
                            kind=row.get("kind") or "offered",
                            level=row.get("level") or "intermediate",
                            hourly_rate_credits=row.get("hourly_rate_credits"),
                            description=row.get("description"),
                        )
                prof = skillswap_ledger.get_profile_data(user.id)
            except Exception as se:
                print(f"[Warning] Failed to hydrate profile {user.id} from Supabase: {se}")
                raise HTTPException(404, "Profile not found")
        else:
            raise HTTPException(404, "Profile not found")

    if not USE_LOCAL_DB:
        if supa_prof_row:
            for field in ("mentor_rating_avg", "mentor_rating_count", "learner_rating_avg", "learner_rating_count"):
                if supa_prof_row.get(field) is not None:
                    prof[field] = supa_prof_row[field]
        if live_wallet:
            prof["balance"] = live_wallet["available_balance"]
            prof["escrow_balance"] = live_wallet["escrow_balance"]
    else:
        prof.setdefault("escrow_balance", 0)

    return prof


@app.put("/profile/me")
async def update_my_profile(body: ProfileUpdateIn, user: Caller = Depends(current_user)):
    try:
        updated = skillswap_ledger.update_profile(
            user_id=user.id,
            bio=body.bio,
            department=body.department,
            study_year=body.study_year,
        )
    except ValueError:
        await get_my_profile(user)
        updated = skillswap_ledger.update_profile(
            user_id=user.id,
            bio=body.bio,
            department=body.department,
            study_year=body.study_year,
        )
    if not USE_LOCAL_DB:
        try:
            vals = {}
            if body.bio is not None:
                vals["bio"] = body.bio
            if body.department is not None:
                vals["department"] = body.department
            if body.study_year is not None:
                vals["study_year"] = body.study_year
            if vals:
                await patch("profiles", {"id": f"eq.{user.id}"}, vals, service=True)
        except Exception as se:
            print(f"[Warning] Failed to sync profile update to Supabase: {se}")
    return updated


@app.get("/skills")
async def list_skills_catalog():
    conn = skillswap_ledger.get_connection()
    skills = conn.execute("SELECT * FROM skills ORDER BY category, name").fetchall()
    return [dict(s) for s in skills]


@app.post("/profile/skills")
async def add_skill_to_profile(body: SkillAddIn, user: Caller = Depends(current_user)):
    if not body.skill_name.strip():
        raise HTTPException(422, "Skill name cannot be empty.")
    try:
        updated = skillswap_ledger.add_user_skill(
            user_id=user.id,
            skill_name=body.skill_name.strip(),
            kind=body.kind,
            level=body.level,
            hourly_rate_credits=body.hourly_rate_credits,
            description=body.description,
        )
        await _ensure_supabase_skills_synced(user.id, updated)
        return updated
    except ValueError as ve:
        raise HTTPException(422, str(ve))
    except Exception as e:
        raise HTTPException(500, f"Error saving skill: {str(e)}")


@app.delete("/profile/skills/{user_skill_id}")
async def remove_skill_from_profile(user_skill_id: str, user: Caller = Depends(current_user)):
    try:
        updated = skillswap_ledger.delete_user_skill(user.id, user_skill_id)
        if not USE_LOCAL_DB:
            try:
                await delete_row("user_skills", {"id": f"eq.{user_skill_id}", "user_id": f"eq.{user.id}"}, service=True)
            except Exception as se:
                print(f"[Warning] Failed to delete skill from Supabase: {se}")
        return updated
    except Exception as e:
        raise HTTPException(500, f"Error removing skill: {str(e)}")


# ----------------------------------------------------------------------------
# SPRINT 1: US-04 View Wallet and History (Zero-Sum Invariant)
# ----------------------------------------------------------------------------
@app.get("/wallet/me")
async def get_my_wallet(user: Caller = Depends(current_user)):
    try:
        if not USE_LOCAL_DB:
            return await _get_live_supabase_wallet(user.id, include_history=True)
        return skillswap_ledger.get_wallet_summary(user.id)
    except Exception as e:
        raise HTTPException(500, f"Wallet error: {str(e)}")


@app.get("/wallet/ledger")
async def get_my_ledger(user: Caller = Depends(current_user)):
    try:
        if not USE_LOCAL_DB:
            summary = await _get_live_supabase_wallet(user.id, include_history=True)
            return summary["history"]
        summary = skillswap_ledger.get_wallet_summary(user.id)
        return summary["history"]
    except Exception as e:
        raise HTTPException(500, f"Ledger error: {str(e)}")


@app.get("/wallet/audit")
async def get_ledger_audit(user: Caller = Depends(current_user)):
    report = skillswap_ledger.audit_ledger()
    return report


# ----------------------------------------------------------------------------
# 1. SEARCH  (UC-03 / FR5, FR6)
# ----------------------------------------------------------------------------
def embed(text: str) -> list[float]:
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer
        _embedder = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
    return _embedder.encode(text, normalize_embeddings=True).tolist()


class SearchIn(BaseModel):
    goal: str = Field(min_length=1)
    max_rate: Optional[int] = None
    min_rating: float = 0
    limit: int = 20


class SlotCreateIn(BaseModel):
    start_time: str
    end_time: str
    rate_credits: int = Field(default=1, gt=0)
    skill_id: Optional[str] = None


@app.get("/slots/mine")
async def get_my_slots(user: Caller = Depends(current_user)):
    if USE_LOCAL_DB:
        return skillswap_ledger.get_mentor_slots(user.id)
    return await select("availability_slots", {
        "mentor_id": f"eq.{user.id}",
        "order": "start_time.desc",
        "select": "*",
    }, service=True)


@app.post("/slots")
async def create_availability_slot_endpoint(body: SlotCreateIn, user: Caller = Depends(current_user)):
    if not USE_LOCAL_DB:
        # Ensure mentor profile exists in SQLite with full schema columns
        try:
            skillswap_ledger.get_profile_data(user.id)
        except ValueError:
            profs = await select("profiles", {"id": f"eq.{user.id}", "select": "*"}, service=True)
            if profs:
                _hydrate_local_user_from_supabase(profs[0])

    try:
        slot = skillswap_ledger.create_availability_slot(
            mentor_id=user.id,
            start_time=body.start_time,
            end_time=body.end_time,
            rate_credits=body.rate_credits,
            skill_id=body.skill_id,
        )
        if not USE_LOCAL_DB:
            try:
                await insert("availability_slots", {
                    "id": slot["id"],
                    "mentor_id": slot["mentor_id"],
                    "skill_id": None,
                    "start_time": slot["start_time"],
                    "end_time": slot["end_time"],
                    "rate_credits": slot["rate_credits"],
                    "status": slot.get("status", "open"),
                }, service=True)
            except Exception as se:
                # Roll back local SQLite slot so mentor isn't misled into thinking it published
                try:
                    conn = skillswap_ledger.get_connection()
                    with conn:
                        conn.execute("DELETE FROM availability_slots WHERE id = ?", (slot["id"],))
                    conn.close()
                except Exception:
                    pass
                raise HTTPException(502, f"Failed to publish slot to database: {se}")
        return slot
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(400, str(ve))
    except Exception as e:
        raise HTTPException(500, f"Error creating slot: {str(e)}")


@app.delete("/slots/{slot_id}")
async def cancel_slot_endpoint(slot_id: str, user: Caller = Depends(current_user)):
    try:
        slot = skillswap_ledger.cancel_availability_slot(user.id, slot_id)
        if not USE_LOCAL_DB:
            try:
                await patch("availability_slots", {"id": f"eq.{slot_id}"}, {"status": "cancelled"}, service=True)
            except Exception as se:
                print(f"[Warning] Failed to sync slot cancellation to Supabase: {se}")
        return slot
    except ValueError as ve:
        raise HTTPException(400, str(ve))
    except Exception as e:
        raise HTTPException(500, f"Error cancelling slot: {str(e)}")


@app.get("/slots/mentor/{mentor_id}")
async def get_mentor_open_slots(mentor_id: str):
    if USE_LOCAL_DB:
        return skillswap_ledger.get_mentor_slots(mentor_id, status_filter="open")
    now_iso = datetime.now(timezone.utc).isoformat()
    return await select("availability_slots", {
        "mentor_id": f"eq.{mentor_id}",
        "status": "eq.open",
        "start_time": f"gt.{now_iso}",
        "order": "start_time.asc",
        "select": "*",
    }, service=True)


_TEST_EMAIL_PREFIXES = (
    "mentor_race_",
    "mentor_resilience_",
    "mentor_gist_",
    "mentor_redis_",
    "learner_",
    "user_",
    "test.",
)
_TEST_EXACT_EMAILS = {
    "test@thapar.edu",
    "mentor_31e54e8b@thapar.edu",
    "mentor_7ba8b04f@thapar.edu",
}
_TEST_EXACT_NAMES = {
    "Racing Mentor",
    "Resilience Mentor",
    "Dr. GiST Index Verifier",
    "Prof. Concurrency REDIS_ON",
    "Dr. Concurrency Mentor",
    "Prof. Distributed Systems",
    "SSO Test User",
}
_SEARCH_STOPWORDS = {
    "or", "and", "with", "for", "the", "a", "an", "to", "in", "of", "on", "by", "learn", "&",
}


def _is_synthetic_test_mentor(email: Optional[str], full_name: Optional[str]) -> bool:
    em = (email or "").strip().lower()
    nm = (full_name or "").strip()
    if em in _TEST_EXACT_EMAILS or any(em.startswith(p) for p in _TEST_EMAIL_PREFIXES):
        return True
    if nm in _TEST_EXACT_NAMES:
        return True
    return False


@app.get("/search/mentors")
async def search_mentors_get(
    q: str = Query("", description="Learning goal query"),
    max_rate: Optional[int] = Query(None),
    min_rating: float = Query(0.0),
    limit: int = Query(20),
):
    if USE_LOCAL_DB:
        results = skillswap_ledger.search_mentors_by_goal(
            goal=q,
            max_rate=max_rate,
            min_rating=min_rating,
            limit=limit,
        )
        return {"results": results, "suggest_broader": len(results) == 0}

    # Supabase mode — fast batch lookup of real mentors with open future slots
    goal_stripped = q.strip()
    now_iso = datetime.now(timezone.utc).isoformat()

    slot_params = {
        "status": "eq.open",
        "start_time": f"gt.{now_iso}",
        "order": "start_time.asc",
        "limit": "500",
        "select": "id,mentor_id,start_time,end_time,rate_credits",
    }
    if max_rate is not None:
        slot_params["rate_credits"] = f"lte.{max_rate}"

    slots_raw = await select("availability_slots", slot_params, service=True)
    if not slots_raw:
        return {"results": [], "suggest_broader": True}

    mentor_slot_map = {}
    for s in slots_raw:
        mid = s.get("mentor_id")
        if mid and mid not in mentor_slot_map:
            mentor_slot_map[mid] = s

    mentor_ids = list(mentor_slot_map.keys())
    if not mentor_ids:
        return {"results": [], "suggest_broader": True}

    in_clause = f"({','.join(mentor_ids)})"

    mentors_raw = await select(
        "profiles",
        {
            "id": f"in.{in_clause}",
            "status": "eq.active",
            "mentor_rating_avg": f"gte.{min_rating}",
            "select": "id,campus_email,full_name,avatar_url,department,study_year,bio,mentor_rating_avg,mentor_rating_count",
        },
        service=True,
    )
    if not mentors_raw:
        return {"results": [], "suggest_broader": True}

    # Filter out automated pytest / synthetic load-test mentors
    real_mentors = [
        m for m in mentors_raw
        if not _is_synthetic_test_mentor(m.get("campus_email"), m.get("full_name"))
    ]
    if not real_mentors:
        return {"results": [], "suggest_broader": True}

    real_in_clause = f"({','.join(m['id'] for m in real_mentors)})"
    skills_by_user = {}
    try:
        skills_raw = await select(
            "user_skills",
            {
                "user_id": f"in.{real_in_clause}",
                "kind": "eq.offered",
                "select": "id,user_id,level,description,hourly_rate_credits,skill_id,skills(id,name,category)",
            },
            service=True,
        )
        for sk in (skills_raw or []):
            uid = sk.get("user_id")
            if uid not in skills_by_user:
                skills_by_user[uid] = []
            if isinstance(sk.get("skills"), dict):
                sk["skill_name"] = sk["skills"].get("name", "")
                sk["category"] = sk["skills"].get("category", "")
            else:
                sk["skill_name"] = sk.get("skill_id", "")
                sk["category"] = ""
            skills_by_user[uid].append(sk)
    except Exception:
        skills_by_user = {}

    results = []
    goal_lower = goal_stripped.lower()
    raw_words = [w for w in goal_lower.split() if w not in _SEARCH_STOPWORDS]
    goal_words = raw_words if raw_words else ([goal_lower] if goal_lower else [])

    for m in real_mentors:
        mid = m["id"]
        next_slot = mentor_slot_map.get(mid)
        slot_rate = (next_slot.get("rate_credits") if next_slot else None) or 1
        skills = skills_by_user.get(mid, [])

        matched_skill = skills[0]["skill_name"] if skills else None
        effective_rate = skills[0].get("hourly_rate_credits") or slot_rate if skills else slot_rate
        best_score = 0.5 if not goal_words else 0.0

        if goal_words:
            bio_dept_name = " ".join([
                m.get("bio") or "",
                m.get("department") or "",
                m.get("full_name") or "",
            ]).lower()

            for sk in skills:
                sname = (sk.get("skill_name") or "").lower()
                scat = (sk.get("category") or "").lower()
                sdesc = (sk.get("description") or "").lower()
                skill_text = f"{sname} {scat} {sdesc}"
                hits = sum(1 for w in goal_words if w in skill_text)
                meta_hits = sum(1 for w in goal_words if w in bio_dept_name)
                if hits == 0 and meta_hits == 0:
                    continue
                score = min(1.0, 0.55 + 0.35 * (hits / len(goal_words)) + 0.1 * (meta_hits / len(goal_words)))
                if sname and (goal_lower in sname or any(w in sname for w in goal_words)):
                    score = max(score, 0.9)
                if score > best_score:
                    best_score = score
                    matched_skill = sk["skill_name"]
                    effective_rate = sk.get("hourly_rate_credits") or slot_rate

            if best_score == 0.0:
                meta_hits = sum(1 for w in goal_words if w in bio_dept_name)
                if meta_hits > 0:
                    best_score = round(0.5 + 0.3 * (meta_hits / len(goal_words)), 3)

            # Skip non-matching mentors when user entered a specific query
            if best_score == 0.0:
                continue

        results.append({
            "mentor_id": m["id"],
            "full_name": m.get("full_name") or "Peer Mentor",
            "avatar_url": m.get("avatar_url"),
            "department": m.get("department") or "Campus Mentor",
            "study_year": m.get("study_year") or "Senior",
            "bio": m.get("bio") or "Passionate peer mentor ready to help you learn and grow.",
            "rating": m.get("mentor_rating_avg", 0),
            "rating_count": m.get("mentor_rating_count", 0),
            "matched_skill": matched_skill or "Peer Mentorship",
            "rate_credits": effective_rate,
            "similarity": round(best_score, 3),
            "match_score": int(round(best_score * 100)),
            "offered_skills": [{"id": s.get("id"), "skill_name": s.get("skill_name"), "category": s.get("category"),
                                 "level": s.get("level"), "description": s.get("description"),
                                 "hourly_rate_credits": s.get("hourly_rate_credits")} for s in skills],
            "next_slot": next_slot,
        })

    results.sort(key=lambda x: (x["similarity"], x["rating"]), reverse=True)
    return {"results": results[:limit], "suggest_broader": len(results) == 0}


@app.post("/search")
async def search(body: SearchIn, user: Caller = Depends(current_user)):
    goal = body.goal.strip()
    if not goal:
        raise HTTPException(422, "Please enter what you want to learn.")
    if USE_LOCAL_DB:
        results = skillswap_ledger.search_mentors_by_goal(
            goal=goal,
            max_rate=body.max_rate,
            min_rating=body.min_rating,
            limit=body.limit,
        )
        return {"results": results, "suggest_broader": len(results) == 0}
    else:
        vec = await asyncio.to_thread(embed, goal)
        results = await rpc("match_mentors", {
            "query_embedding": vec, "max_rate": body.max_rate,
            "min_rating": body.min_rating, "match_count": body.limit,
        }, service=True)
        return {"results": results, "suggest_broader": len(results) == 0}


@app.get("/mentors/{mentor_id}")
async def get_mentor_profile(mentor_id: str):
    if USE_LOCAL_DB:
        try:
            return skillswap_ledger.get_mentor_public_profile(mentor_id)
        except ValueError as ve:
            raise HTTPException(404, str(ve))
        except Exception as e:
            raise HTTPException(500, f"Error fetching mentor profile: {str(e)}")

    # Supabase mode
    profiles = await select(
        "profiles",
        {"id": f"eq.{mentor_id}", "select": "id,full_name,avatar_url,department,study_year,bio,mentor_rating_avg,mentor_rating_count,status"},
        service=True,
    )
    if not profiles:
        raise HTTPException(404, "Mentor not found")
    m = profiles[0]
    if m.get("status") != "active":
        raise HTTPException(404, "Mentor not found or inactive")

    skills = await select(
        "user_skills",
        {"user_id": f"eq.{mentor_id}", "kind": "eq.offered",
         "select": "id,level,description,hourly_rate_credits,skill_id,skills(id,name,category)"},
        service=True,
    )
    for sk in skills:
        if isinstance(sk.get("skills"), dict):
            sk["skill_name"] = sk["skills"].get("name", "")
            sk["category"] = sk["skills"].get("category", "")
        else:
            sk["skill_name"] = ""
            sk["category"] = ""

    now_iso = datetime.now(timezone.utc).isoformat()
    slots = await select(
        "availability_slots",
        {"mentor_id": f"eq.{mentor_id}", "status": "eq.open",
         "start_time": f"gt.{now_iso}", "order": "start_time.asc", "select": "*"},
        service=True,
    )
    return {
        "id": m["id"],
        "full_name": m.get("full_name"),
        "avatar_url": m.get("avatar_url"),
        "department": m.get("department"),
        "study_year": m.get("study_year"),
        "bio": m.get("bio"),
        "rating": m.get("mentor_rating_avg", 0),
        "rating_count": m.get("mentor_rating_count", 0),
        "offered_skills": [{"id": s["id"], "skill_name": s["skill_name"], "category": s["category"],
                             "level": s.get("level"), "description": s.get("description"),
                             "hourly_rate_credits": s.get("hourly_rate_credits")} for s in skills],
        "open_slots": slots,
    }


@app.get("/mentors/{mentor_id}/slots")
async def mentor_slots(mentor_id: str):
    if USE_LOCAL_DB:
        return skillswap_ledger.get_mentor_slots(mentor_id, status_filter="open")
    return await select("availability_slots", {
        "mentor_id": f"eq.{mentor_id}", "status": "eq.open",
        "start_time": f"gt.{datetime.now(timezone.utc).isoformat()}",
        "order": "start_time.asc", "select": "*",
    })


# ----------------------------------------------------------------------------
# 2. BOOKING  (UC-04 / FR8-FR12, FR17)  Redis mutex  ->  book_slot() ACID RPC
# ----------------------------------------------------------------------------
RELEASE_LUA = "if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('del',KEYS[1]) else return 0 end"


class BookingIn(BaseModel):
    slot_id: str
    objectives: Optional[str] = None


@app.get("/api/v1/bookings/precheck/{slot_id}")
async def booking_precheck(slot_id: str, user: Caller = Depends(current_user)):
    slots = await select("availability_slots", {"id": f"eq.{slot_id}", "select": "*"}, token=user.token)
    if not slots:
        raise HTTPException(404, "Slot not found")
    slot = slots[0]
    if slot["mentor_id"] == user.id:
        raise HTTPException(400, "You cannot book your own slot. Please sign in as a different student (e.g. Maya Patel) to book this session.")
    accounts = await select("accounts", {"owner_id": f"eq.{user.id}", "kind": "eq.user", "select": "*"}, token=user.token)
    bal = accounts[0]["balance"] if accounts else 0
    cost = slot["rate_credits"]
    if bal < cost:
        raise HTTPException(402, detail={
            "error": "INSUFFICIENT_FUNDS",
            "required": cost,
            "current": bal,
            "shortfall": cost - bal,
            "message": f"You need {cost} credits, but only have {bal}. Teach a session to earn more credits!"
        })
    return {"can_book": True, "required": cost, "current": bal}


@app.get("/api/v1/notifications")
async def list_notifications(user: Caller = Depends(current_user)):
    return await select("notifications", {"user_id": f"eq.{user.id}", "order": "created_at.desc"}, token=user.token)


@app.post("/booking", status_code=201)
@app.post("/api/v1/bookings", status_code=201)
async def book(
    body: BookingIn,
    user: Caller = Depends(current_user),
    x_disable_redis_lock: Optional[str] = Header(default=None),
):
    use_lock = x_disable_redis_lock != "true" and redis is not None
    lock_key = lock_val = None
    if use_lock:
        lock_key, lock_val = f"lock:slot:{body.slot_id}", str(uuid.uuid4())
        if not await redis.set(lock_key, lock_val, nx=True, ex=LOCK_TTL_SECONDS):
            raise HTTPException(409, "This slot is no longer available.")
    try:
        booking_id = await rpc("book_slot", {
            "p_slot_id": body.slot_id,
            "p_objectives": body.objectives or "Peer mentoring session",
            "p_learner_id": user.id
        }, service=True)
        try:
            with skillswap_ledger.get_connection() as conn:
                conn.execute("UPDATE availability_slots SET status = 'booked' WHERE id = ?", (body.slot_id,))
        except Exception:
            pass

        # Attempt to auto-generate Google Meet link if mentor is connected
        try:
            b_info = (await select("bookings", {"id": f"eq.{booking_id}", "select": "mentor_id,scheduled_start,scheduled_end"}, service=True))[0]
            mentor_id = b_info["mentor_id"]
            start_dt = datetime.fromisoformat(b_info["scheduled_start"].replace("Z", "+00:00"))
            end_dt = datetime.fromisoformat(b_info["scheduled_end"].replace("Z", "+00:00"))
            
            token = await skillswap_google.get_access_token_for_user(mentor_id)
            if token:
                booking_url = f"{FRONTEND_ORIGIN}/sessions/{booking_id}"
                event_id, meet_url, _ = await skillswap_google.create_calendar_meet_event(token, booking_id, start_dt, end_dt, booking_url)
                if meet_url:
                    await patch("bookings", {"id": f"eq.{booking_id}"}, {
                        "meeting_url": meet_url,
                        "meeting_provider": "google_meet",
                        "calendar_event_id": event_id
                    }, service=True)
                    await insert("session_events", {
                        "booking_id": booking_id,
                        "event_type": "meet_link_created"
                    }, service=True)
        except Exception as ge:
            print(f"[Warning] Google Meet link creation on booking failed: {ge}")

        return {"booking_id": booking_id, "status": "confirmed"}
    except HTTPException:
        raise
    except Exception as e:
        err_msg = str(e)
        if "OWN_SLOT" in err_msg or "own slot" in err_msg.lower():
            raise HTTPException(400, "You cannot book your own slot. Please sign in as a different student (e.g. Maya Patel) to book this session.")
        if "SLOT_UNAVAILABLE" in err_msg or "already booked" in err_msg.lower():
            raise HTTPException(409, "This slot is no longer available.")
        if "INSUFFICIENT_BALANCE" in err_msg:
            raise HTTPException(402, "Insufficient credit balance to book this session.")
        raise HTTPException(500, f"Booking failed: {err_msg}")
    finally:
        if use_lock and redis and lock_key:
            await redis.eval(RELEASE_LUA, 1, lock_key, lock_val)


async def provision_room(booking_id: str):
    b = (await select("bookings", {"id": f"eq.{booking_id}", "select": "scheduled_end"}, service=True))[0]
    end = datetime.fromisoformat(b["scheduled_end"].replace("Z", "+00:00"))
    await insert("session_rooms", {
        "booking_id": booking_id, "room_name": f"skillswap-{uuid.uuid4().hex[:16]}",
        "jitsi_domain": JITSI_DOMAIN, "expires_at": (end + ROOM_AFTER_END).isoformat(),
    }, service=True)
    await insert("session_events", {"booking_id": booking_id, "event_type": "room_created"}, service=True)


@app.get("/bookings/{booking_id}/ics", response_class=PlainTextResponse)
async def booking_ics(booking_id: str, user: Caller = Depends(current_user)):
    rows = await select("bookings", {"id": f"eq.{booking_id}", "select": "*"}, token=user.token)  # RLS: participants only
    if not rows:
        raise HTTPException(404, "Booking not found")
    b = rows[0]
    fmt = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).strftime("%Y%m%dT%H%M%SZ")
    ics = "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SkillSwap//EN", "BEGIN:VEVENT",
        f"UID:{b['id']}@skillswap", f"DTSTAMP:{fmt(datetime.now(timezone.utc).isoformat())}",
        f"DTSTART:{fmt(b['scheduled_start'])}", f"DTEND:{fmt(b['scheduled_end'])}",
        "SUMMARY:SkillSwap session", f"DESCRIPTION:{b.get('objectives') or ''}",
        "BEGIN:VALARM", "TRIGGER:-PT15M", "ACTION:DISPLAY", "DESCRIPTION:Session starts soon", "END:VALARM",
        "END:VEVENT", "END:VCALENDAR",
    ])
    return PlainTextResponse(ics, media_type="text/calendar")


# ----------------------------------------------------------------------------
# 3. SESSION  (UC-06 / FR13, FR23)  join token + heartbeats
# ----------------------------------------------------------------------------
class ManualLinkIn(BaseModel):
    meeting_url: str


async def get_booking_for(user: Caller, booking_id: str) -> dict:
    rows = await select(
        "bookings",
        {
            "id": f"eq.{booking_id}",
            "select": "*,mentor:profiles!bookings_mentor_id_fkey(id,full_name,campus_email),learner:profiles!bookings_learner_id_fkey(id,full_name,campus_email)",
        },
        service=True,
    )
    if not rows or user.id not in (rows[0]["learner_id"], rows[0]["mentor_id"]):
        raise HTTPException(403, "UNAUTHORIZED_PARTICIPANT: You are not a participant in this booking.")
    return rows[0]


@app.get("/bookings/{booking_id}")
@app.get("/api/v1/bookings/{booking_id}")
@app.get("/sessions/{booking_id}")
@app.get("/api/v1/sessions/{booking_id}")
async def get_booking_details(booking_id: str, user: Caller = Depends(current_user)):
    b = await get_booking_for(user, booking_id)
    now = datetime.now(timezone.utc)
    start = datetime.fromisoformat(b["scheduled_start"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(b["scheduled_end"].replace("Z", "+00:00"))
    
    is_mentor = (user.id == b["mentor_id"])
    window_open = (now >= start - JOIN_EARLY) and (now <= end + ROOM_AFTER_END)
    
    if now < start - JOIN_EARLY:
        window_status = "upcoming"
    elif now > end + ROOM_AFTER_END:
        window_status = "ended"
    else:
        window_status = "active"

    # Auto-generate Google Meet link if not set yet and mentor has Google connected
    if not b.get("meeting_url"):
        try:
            token = await skillswap_google.get_access_token_for_user(b["mentor_id"])
            if token:
                booking_url = f"{FRONTEND_ORIGIN}/sessions/{booking_id}"
                event_id, meet_url, _ = await skillswap_google.create_calendar_meet_event(token, booking_id, start, end, booking_url)
                if meet_url:
                    await patch("bookings", {"id": f"eq.{booking_id}"}, {
                        "meeting_url": meet_url,
                        "meeting_provider": "google_meet",
                        "calendar_event_id": event_id
                    }, service=True)
                    b["meeting_url"] = meet_url
                    b["meeting_provider"] = "google_meet"
                    await insert("session_events", {
                        "booking_id": booking_id,
                        "event_type": "meet_link_created"
                    }, service=True)
        except Exception as ge:
            print(f"[Warning] Auto-generating Meet link failed: {ge}")

    # Gated access: return meeting_url only to participants during window (or mentor anytime)
    visible_url = b.get("meeting_url") if (window_open or is_mentor) else None

    # Fetch reviews and partner details
    partner_id = b["learner_id"] if is_mentor else b["mentor_id"]
    partner = b.get("learner") if is_mentor else b.get("mentor")
    if not partner:
        partner = {"id": partner_id, "full_name": "Peer User", "campus_email": ""}

    revs = await select("reviews", {"booking_id": f"eq.{booking_id}"}, service=True) or []
    my_review = None
    partner_review = None
    for r in revs:
        if r.get("reviewer_id") == user.id:
            my_review = r
        elif r.get("reviewer_id") == partner_id:
            partner_review = r

    return {
        **b,
        "is_mentor": is_mentor,
        "partner": partner,
        "window_open": window_open,
        "window_status": window_status,
        "meeting_url": visible_url,
        "my_review": my_review,
        "partner_review": partner_review,
    }


@app.get("/sessions")
@app.get("/api/v1/sessions")
async def list_user_sessions(user: Caller = Depends(current_user)):
    bookings = await select(
        "bookings",
        {
            "or": f"(learner_id.eq.{user.id},mentor_id.eq.{user.id})",
            "select": "*,mentor:profiles!bookings_mentor_id_fkey(id,full_name,campus_email,avatar_url),learner:profiles!bookings_learner_id_fkey(id,full_name,campus_email,avatar_url)",
            "order": "scheduled_start.desc",
        },
        service=True,
    )
    if not bookings:
        return []

    booking_ids = [b["id"] for b in bookings]
    revs = []
    if booking_ids:
        b_ids_param = ",".join(booking_ids)
        revs = await select("reviews", {"booking_id": f"in.({b_ids_param})"}, service=True) or []

    reviews_map = {}
    for r in revs:
        reviews_map[(r["booking_id"], r["reviewer_id"])] = r

    now = datetime.now(timezone.utc)
    res = []
    for b in bookings:
        is_mentor = (user.id == b["mentor_id"])
        partner_id = b["learner_id"] if is_mentor else b["mentor_id"]
        partner = b.get("learner") if is_mentor else b.get("mentor")
        if not partner:
            partner = {"id": partner_id, "full_name": "Peer User", "campus_email": ""}

        start = datetime.fromisoformat(b["scheduled_start"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(b["scheduled_end"].replace("Z", "+00:00"))
        window_open = (now >= start - JOIN_EARLY) and (now <= end + ROOM_AFTER_END)

        if now < start - JOIN_EARLY:
            window_status = "upcoming"
        elif now > end + ROOM_AFTER_END:
            window_status = "ended"
        else:
            window_status = "active"

        visible_url = b.get("meeting_url") if (window_open or is_mentor) else None

        res.append({
            **b,
            "is_mentor": is_mentor,
            "partner": partner,
            "window_open": window_open,
            "window_status": window_status,
            "meeting_url": visible_url,
            "my_review": reviews_map.get((b["id"], user.id)),
            "partner_review": reviews_map.get((b["id"], partner_id)),
        })
    return res


class ReviewRequest(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    punctuality: Optional[int] = Field(None, ge=1, le=5)
    comment: Optional[str] = ""


@app.post("/sessions/{booking_id}/review")
@app.post("/api/v1/sessions/{booking_id}/review")
async def create_session_review(booking_id: str, body: ReviewRequest, user: Caller = Depends(current_user)):
    b = await get_booking_for(user, booking_id)
    is_learner = (user.id == b["learner_id"])
    is_mentor = (user.id == b["mentor_id"])
    if not (is_learner or is_mentor):
        raise HTTPException(403, "Not a participant in this booking")

    reviewer_role = "learner" if is_learner else "mentor"
    reviewee_id = b["mentor_id"] if is_learner else b["learner_id"]

    existing = await select("reviews", {
        "booking_id": f"eq.{booking_id}",
        "reviewer_id": f"eq.{user.id}"
    }, service=True)

    review_data = {
        "booking_id": booking_id,
        "reviewer_id": user.id,
        "reviewee_id": reviewee_id,
        "reviewer_role": reviewer_role,
        "rating": body.rating,
        "punctuality": body.punctuality,
        "comment": body.comment or "",
    }

    if existing:
        res = await patch("reviews", {
            "booking_id": f"eq.{booking_id}",
            "reviewer_id": f"eq.{user.id}"
        }, review_data, service=True)
        return {"status": "updated", "review": res[0] if isinstance(res, list) and res else res}
    else:
        res = await insert("reviews", review_data, service=True)
        return {"status": "created", "review": res[0] if isinstance(res, list) and res else res}


# ---------------------------------------------------------------------------
# US-24: Collaboration resources endpoints
# ---------------------------------------------------------------------------

class ResourceRequest(BaseModel):
    url: str
    title: str


@app.post("/api/v1/sessions/{booking_id}/resources", status_code=201)
async def add_session_resource(
    booking_id: str, body: ResourceRequest, user: Caller = Depends(current_user)
):
    b = await get_booking_for(user, booking_id)
    if b["status"] in ("completed", "refunded", "cancelled"):
        raise HTTPException(409, "Cannot add links to a settled or closed session")
    tool, url = validate_resource_url(body.url.strip())
    
    # Try Supabase first, fallback to Redis if migration not yet applied in DB
    try:
        existing = await select(
            "session_resources",
            {"booking_id": f"eq.{booking_id}", "select": "id"},
            service=True,
        )
        if len(existing or []) >= RESOURCE_LINK_CAP:
            raise HTTPException(409, f"Maximum {RESOURCE_LINK_CAP} collaboration links per session reached")
        row = await insert(
            "session_resources",
            {
                "booking_id": booking_id,
                "added_by": user.id,
                "tool": tool,
                "title": body.title.strip()[:200] or tool,
                "url": url,
            },
            service=True,
        )
        return row[0] if isinstance(row, list) else row
    except HTTPException as he:
        if he.status_code == 409 or "Maximum" in str(he.detail):
            raise
        # If PGRST205 or other schema error, fall back to Redis
    except Exception:
        pass

    # Fallback to Redis cache if table schema missing in database
    import json
    key = f"session_resources:{booking_id}"
    existing_raw = await redis.get(key) if redis else None
    items = json.loads(existing_raw) if existing_raw else []
    if len(items) >= RESOURCE_LINK_CAP:
        raise HTTPException(409, f"Maximum {RESOURCE_LINK_CAP} collaboration links per session reached")
    
    caller_prof = await select("profiles", {"id": f"eq.{user.id}", "select": "id,full_name"}, service=True)
    prof_info = caller_prof[0] if caller_prof else {"id": user.id, "full_name": user.email or "Participant"}
    
    new_item = {
        "id": str(uuid.uuid4()),
        "booking_id": booking_id,
        "added_by": user.id,
        "tool": tool,
        "title": body.title.strip()[:200] or tool,
        "url": url,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "added_by_profile": prof_info,
    }
    items.append(new_item)
    if redis:
        await redis.set(key, json.dumps(items), ex=86400 * 7)
    return new_item


@app.get("/api/v1/sessions/{booking_id}/resources")
async def get_session_resources(booking_id: str, user: Caller = Depends(current_user)):
    await get_booking_for(user, booking_id)  # validates participant
    try:
        rows = await select(
            "session_resources",
            {
                "booking_id": f"eq.{booking_id}",
                "select": "*,added_by_profile:profiles!session_resources_added_by_fkey(id,full_name)",
                "order": "created_at.asc",
            },
            service=True,
        )
        return rows or []
    except Exception:
        import json
        key = f"session_resources:{booking_id}"
        existing_raw = await redis.get(key) if redis else None
        return json.loads(existing_raw) if existing_raw else []


@app.post("/sessions/{booking_id}/join")
@app.post("/api/v1/sessions/{booking_id}/join")
@app.post("/bookings/{booking_id}/join")
async def join_session(booking_id: str, user: Caller = Depends(current_user)):
    b = await get_booking_for(user, booking_id)
    if b["escrow_status"] != "held":
        raise HTTPException(400, "ESCROW_NOT_HELD: This session escrow is no longer active.")
    now = datetime.now(timezone.utc)
    start = datetime.fromisoformat(b["scheduled_start"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(b["scheduled_end"].replace("Z", "+00:00"))
    
    is_mentor = (user.id == b["mentor_id"])
    window_open = (now >= start - JOIN_EARLY) and (now <= end + ROOM_AFTER_END)

    if not window_open and not is_mentor:
        if now < start - JOIN_EARLY:
            raise HTTPException(425, f"SESSION_NOT_STARTED: The Meet link unlocks 10 minutes before the session at {b['scheduled_start']}.")
        if now > end + ROOM_AFTER_END:
            raise HTTPException(410, "SESSION_WINDOW_EXPIRED: This session window has expired.")

    # Record join_clicked audit event
    try:
        await insert("session_events", {
            "booking_id": booking_id,
            "event_type": "join_clicked"
        }, service=True)
    except Exception:
        pass

    if b["status"] == "confirmed":
        await patch("bookings", {"id": f"eq.{booking_id}"}, {"status": "in_progress"}, service=True)

    return {
        "booking_id": booking_id,
        "meeting_url": b.get("meeting_url"),
        "meeting_provider": b.get("meeting_provider", "none"),
        "window_open": window_open,
        "is_mentor": is_mentor,
        "scheduled_start": b["scheduled_start"],
        "scheduled_end": b["scheduled_end"],
    }


@app.post("/sessions/{booking_id}/manual-link")
@app.post("/api/v1/sessions/{booking_id}/manual-link")
async def set_manual_meeting_link(booking_id: str, body: ManualLinkIn, user: Caller = Depends(current_user)):
    b = await get_booking_for(user, booking_id)
    if user.id != b["mentor_id"]:
        raise HTTPException(403, "Only the mentor can set the meeting link for this session.")
    url = body.meeting_url.strip()
    if not url.startswith("http://") and not url.startswith("https://"):
        raise HTTPException(400, "Invalid URL. Please provide a full meeting link (e.g. https://meet.google.com/...)")
    
    await patch("bookings", {"id": f"eq.{booking_id}"}, {
        "meeting_url": url,
        "meeting_provider": "manual"
    }, service=True)
    try:
        await insert("session_events", {
            "booking_id": booking_id,
            "event_type": "meet_link_manual"
        }, service=True)
    except Exception:
        pass
    return {"status": "ok", "meeting_url": url, "meeting_provider": "manual"}


@app.post("/sessions/{booking_id}/heartbeat")
@app.post("/api/v1/sessions/{booking_id}/heartbeat")
@app.post("/bookings/{booking_id}/heartbeat")
async def heartbeat(booking_id: str, user: Caller = Depends(current_user)):
    """Frontend calls this every ~10s while in the room."""
    await get_booking_for(user, booking_id)
    key = f"hb:{booking_id}:{user.id}"
    was_alive = False
    if redis:
        was_alive = bool(await redis.exists(key))
        await redis.set(key, "1", ex=HEARTBEAT_TTL_SECONDS)
    if not was_alive:
        await insert("session_events", {"booking_id": booking_id, "user_id": user.id,
                                        "event_type": "heartbeat_resumed"}, service=True)
    return {"ok": True}


@app.get("/sessions/{booking_id}/presence")
@app.get("/api/v1/sessions/{booking_id}/presence")
@app.get("/bookings/{booking_id}/presence")
async def presence(booking_id: str, user: Caller = Depends(current_user)):
    b = await get_booking_for(user, booking_id)
    other = b["mentor_id"] if user.id == b["learner_id"] else b["learner_id"]
    is_online = bool(await redis.exists(f"hb:{booking_id}:{other}")) if redis else False
    return {"other_online": is_online}


# ----------------------------------------------------------------------------
# 4. SETTLEMENT, DISPUTES  (FR24, FR15, FR26)
# ----------------------------------------------------------------------------
@app.post("/bookings/{booking_id}/sign-off")
@app.post("/api/v1/bookings/{booking_id}/sign-off")
@app.post("/api/v1/sessions/{booking_id}/sign-off")
async def sign_off(booking_id: str, user: Caller = Depends(current_user)):
    b = await get_booking_for(user, booking_id)
    now = datetime.now(timezone.utc)
    start = datetime.fromisoformat(b["scheduled_start"].replace("Z", "+00:00"))
    if now < start:
        raise HTTPException(400, "EARLY_SIGN_OFF_REJECTED: Cannot sign off before scheduled start time.")

    try:
        result = await asyncio.to_thread(skillswap_rpc.sign_off_booking_rpc, booking_id=booking_id, user_id=user.id)
    except Exception as e:
        err_str = str(e)
        if "EARLY_SIGN_OFF_REJECTED" in err_str:
            raise HTTPException(400, "EARLY_SIGN_OFF_REJECTED: Cannot sign off before scheduled start time.")
        if "NOT_SETTLEABLE" in err_str:
            raise HTTPException(409, "NOT_SETTLEABLE: This session has already been settled or refunded.")
        if "FORBIDDEN" in err_str:
            raise HTTPException(403, "FORBIDDEN: You are not part of this booking.")
        raise HTTPException(500, f"Sign-off failed: {err_str}")

    if result == "settled":
        # 1. Best-effort Daily room deletion to keep room quota under 50
        room_name = f"skillswap-{booking_id}"
        await asyncio.to_thread(skillswap_daily.delete_room, room_name=room_name)

        # 2. Automated Ledger Audit (service_role audit_ledger(p_auto := true))
        try:
            audit = await asyncio.to_thread(skillswap_rpc.audit_ledger_rpc, p_auto=True)
            passed = audit.get("passed", False) if isinstance(audit, dict) else False
        except Exception as e:
            logger.error("Audit RPC call failed: %s", e)
            audit = {"passed": False, "error": str(e)}
            passed = False

        if not passed:
            logger.critical("LEDGER AUDIT FAILED AFTER SETTLEMENT %s: %s", booking_id, audit)
            # Alert all admin users via in-app notifications
            await asyncio.to_thread(
                skillswap_rpc.alert_all_admins_rpc,
                title="URGENT: Ledger Drift Detected",
                body=f"Automated audit failed after settlement of booking {booking_id}.",
                data={"booking_id": booking_id, "audit_result": audit}
            )
            # Never rollback or hide it! Return settled with audit_passed=False
            return {
                "result": "settled",
                "status": "settled",
                "audit_passed": False,
                "audit_report": audit,
                "warning": "Settlement preserved; urgent admin alert logged."
            }

        return {"result": "settled", "status": "settled", "audit_passed": True}

    return {"result": result, "status": result}


@app.post("/api/v1/admin/rooms/cleanup")
async def cleanup_rooms(user: Caller = Depends(current_user)):
    cleaned = await asyncio.to_thread(skillswap_daily.cleanup_expired_rooms)
    return {"cleaned_rooms": cleaned}


class DisputeIn(BaseModel):
    reason: str   # mentor_no_show | poor_quality | learner_misconduct | technical_issue | other
    details: Optional[str] = None


@app.post("/bookings/{booking_id}/dispute", status_code=201)
async def raise_dispute(booking_id: str, body: DisputeIn, user: Caller = Depends(current_user)):
    dispute_id = await rpc("raise_dispute", {"p_booking_id": booking_id, "p_reason": body.reason,
                                             "p_details": body.details}, service=True)
    return {"dispute_id": dispute_id, "status": "open"}


@app.post("/disputes/{dispute_id}/withdraw")
async def withdraw_dispute(dispute_id: str, user: Caller = Depends(current_user)):      # UC-07 A1
    rows = await select("disputes", {"id": f"eq.{dispute_id}", "select": "*"}, service=True)
    if not rows or rows[0]["raised_by"] != user.id:
        raise HTTPException(403, "Only the person who raised the dispute can withdraw it.")
    if rows[0]["status"] not in ("open", "info_requested"):
        raise HTTPException(409, "This dispute can no longer be withdrawn.")
    await patch("disputes", {"id": f"eq.{dispute_id}"}, {"status": "withdrawn",
                                                         "resolved_at": datetime.now(timezone.utc).isoformat()}, service=True)
    await patch("bookings", {"id": f"eq.{rows[0]['booking_id']}"},
                {"status": "in_progress", "escrow_status": "held"}, service=True)    # unfreeze, settlement continues
    return {"status": "withdrawn"}


# ----------------------------------------------------------------------------
# 5. ADMIN  (UC-08, UC-09 / FR30-FR32)
# ----------------------------------------------------------------------------
@app.get("/admin/disputes")
async def admin_disputes(status: str = "open", admin: Caller = Depends(require_admin)):
    return await select("disputes", {
        "status": f"eq.{status}", "order": "created_at.asc",
        "select": "*,booking:bookings(*,learner:profiles!bookings_learner_id_fkey(full_name,strike_count),"
                  "mentor:profiles!bookings_mentor_id_fkey(full_name,strike_count))",
    }, service=True)


class ResolveIn(BaseModel):
    outcome: str                      # refund_learner | pay_mentor | split
    learner_share: Optional[int] = None
    notes: Optional[str] = None
    strike_mentor: bool = False


@app.post("/admin/disputes/{dispute_id}/resolve")
async def admin_resolve(dispute_id: str, body: ResolveIn, admin: Caller = Depends(require_admin)):
    await rpc("resolve_dispute", {
        "p_dispute_id": dispute_id, "p_outcome": body.outcome, "p_learner_share": body.learner_share,
        "p_notes": body.notes, "p_strike_mentor": body.strike_mentor,
    }, service=True)
    await rpc("audit_ledger", {"p_auto": True}, service=True)
    return {"status": "resolved"}


class MoreInfoIn(BaseModel):
    message: str


@app.post("/admin/disputes/{dispute_id}/request-info")
async def admin_request_info(dispute_id: str, body: MoreInfoIn, admin: Caller = Depends(require_admin)):   # A1
    d = (await patch("disputes", {"id": f"eq.{dispute_id}"}, {"status": "info_requested"}, service=True))[0]
    b = (await select("bookings", {"id": f"eq.{d['booking_id']}", "select": "learner_id,mentor_id"}, service=True))[0]
    for uid in (b["learner_id"], b["mentor_id"]):
        await insert("notifications", {"user_id": uid, "type": "dispute_update",
                                       "title": "Admin needs more information", "body": body.message}, service=True)
    return {"status": "info_requested"}


@app.post("/admin/audit")
async def admin_audit(admin: Caller = Depends(require_admin)):
    return await rpc("audit_ledger", {"p_auto": False}, service=True)


@app.get("/admin/audits")
async def admin_audits(admin: Caller = Depends(require_admin)):
    return await select("audit_reports", {"order": "created_at.desc", "limit": "50"}, service=True)


class SuspendIn(BaseModel):
    reason: str


@app.post("/admin/users/{user_id}/suspend")
async def admin_suspend(user_id: str, body: SuspendIn, admin: Caller = Depends(require_admin)):
    await patch("profiles", {"id": f"eq.{user_id}"}, {"status": "suspended", "suspension_reason": body.reason}, service=True)
    return {"status": "suspended"}


@app.post("/admin/users/{user_id}/reinstate")
async def admin_reinstate(user_id: str, admin: Caller = Depends(require_admin)):
    await patch("profiles", {"id": f"eq.{user_id}"}, {"status": "active", "suspension_reason": None}, service=True)
    return {"status": "active"}


# ----------------------------------------------------------------------------
# 6. NO-SHOW SWEEPER  (FR25)  runs every 30s in the background
#    Replace with a cron/worker (e.g. Render cron, Supabase pg_cron + Edge Function) if you run >1 API instance.
# ----------------------------------------------------------------------------
async def no_show_sweeper():
    while True:
        try:
            await sweep_no_shows()
        except asyncio.CancelledError:
            raise
        except Exception as e:           # never let the loop die
            print("sweeper error:", e)
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)


async def sweep_no_shows():
    now = datetime.now(timezone.utc).isoformat()
    overdue = await select("bookings", {
        "status": "eq.confirmed", "escrow_status": "eq.held",
        "grace_deadline": f"lt.{now}", "select": "id,learner_id,mentor_id",
    }, service=True)
    for b in overdue:
        # one sweeper at a time per booking
        if not await redis.set(f"sweep:{b['id']}", "1", nx=True, ex=300):
            continue
        try:
            joined = {e["user_id"] for e in await select("session_events", {
                "booking_id": f"eq.{b['id']}", "event_type": "eq.joined", "select": "user_id"}, service=True)}
            mentor_in, learner_in = b["mentor_id"] in joined, b["learner_id"] in joined
            if not mentor_in:
                # mentor absent (alone or with learner absent too): refund learner, strike only if the learner showed up
                await rpc("refund_booking", {"p_booking_id": b["id"], "p_strike_mentor": learner_in}, service=True)
            elif not learner_in:
                # learner absent: flag both sides; mentor can raise a dispute / admin decides (SRS: "flags an absent learner")
                for uid, text in ((b["learner_id"], "You missed your session."),
                                  (b["mentor_id"], "The learner did not join. You can raise a dispute.")):
                    await insert("notifications", {"user_id": uid, "type": "no_show", "title": text,
                                                   "data": {"booking_id": b["id"]}}, service=True)
                await patch("bookings", {"id": f"eq.{b['id']}"}, {"status": "in_progress"}, service=True)
        except Exception as err:
            print(f"[Sweeper] Error processing booking {b['id']}: {err}")


@app.get("/health")
async def health():
    return {"ok": True}
