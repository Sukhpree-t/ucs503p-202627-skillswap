"""
scripts/spike_meet_attendance.py — Spike 001: Google Meet Attendance API Verification.

Tests whether the Meet REST API (v2 conferenceRecords.participants / participantSessions)
returns attendance data for test accounts (personal Gmail vs campus Google Workspace).

Usage:
  PYTHONPATH=. python3 scripts/spike_meet_attendance.py [user_id_or_email]
"""
import asyncio
import os
import sys
import json
import httpx
from datetime import datetime, timedelta, timezone

# Load .env
env_path = os.path.join(os.path.dirname(__file__), "..", ".env")
if os.path.exists(env_path):
    with open(env_path) as f:
        for line in f:
            if "=" in line and not line.startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ[k] = v

import skillswap_google

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")


async def get_mentor_connection(target: str = ""):
    async with httpx.AsyncClient() as http:
        headers = {
            "apikey": SERVICE_KEY,
            "Authorization": f"Bearer {SERVICE_KEY}",
            "Content-Type": "application/json",
        }
        # Find connection by user_id or google_email
        url = f"{SUPABASE_URL}/rest/v1/calendar_connections"
        params = {"revoked_at": "is.null", "limit": "1"}
        if target:
            if "@" in target:
                params["google_email"] = f"eq.{target}"
            else:
                params["user_id"] = f"eq.{target}"
        res = await http.get(url, headers=headers, params=params)
        rows = res.json()
        if not rows:
            print("[Error] No active calendar_connection found in DB.")
            print("Please connect Google Calendar from http://localhost:3000/profile first!")
            return None
        return rows[0]


async def create_test_meet_event(access_token: str) -> tuple[str, str, str]:
    """Create a 30-min calendar event with Google Meet conference data."""
    start = datetime.now(timezone.utc) + timedelta(minutes=2)
    end = start + timedelta(minutes=30)
    body = {
        "summary": "SkillSwap Spike Test Session",
        "description": "Testing Google Meet attendance tracking API",
        "start": {"dateTime": start.isoformat()},
        "end": {"dateTime": end.isoformat()},
        "conferenceData": {
            "createRequest": {
                "requestId": f"spike-{int(datetime.now().timestamp())}",
                "conferenceSolutionKey": {"type": "hangoutsMeet"},
            }
        },
        "visibility": "private",
    }
    async with httpx.AsyncClient() as http:
        res = await http.post(
            "https://www.googleapis.com/calendar/v3/calendars/primary/events?conferenceDataVersion=1",
            headers={"Authorization": f"Bearer {access_token}"},
            json=body,
        )
        if res.status_code not in (200, 201):
            print(f"[Error] Failed to create Calendar event: {res.status_code} {res.text}")
            return "", "", ""
        data = res.json()
        event_id = data.get("id")
        conf = data.get("conferenceData", {})
        entry_points = conf.get("entryPoints", [])
        meet_url = ""
        for ep in entry_points:
            if ep.get("entryPointType") == "video":
                meet_url = ep.get("uri", "")
                break
        conference_id = conf.get("conferenceId", "")
        return event_id, meet_url, conference_id


async def check_meet_conference_records(access_token: str, meeting_code: str):
    """Query Google Meet REST API v2 for conference records."""
    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient() as http:
        # Try listing conference records filtered by space.meetingCode
        url = "https://meet.googleapis.com/v2/conferenceRecords"
        print(f"\n--- Querying Meet REST API: {url} ---")
        res = await http.get(url, headers=headers, params={"pageSize": 10})
        print(f"Status: {res.status_code}")
        try:
            records = res.json()
            print(json.dumps(records, indent=2))
        except Exception as e:
            print("Response text:", res.text)
            return

        if res.status_code == 403:
            print("\n[!] 403 Forbidden: Google Meet REST API v2 may require a Google Workspace edition")
            print("    or additional scope: https://www.googleapis.com/auth/meetings.space.readonly")
        elif res.status_code == 200:
            rec_list = records.get("conferenceRecords", [])
            print(f"\nFound {len(rec_list)} conference record(s).")
            for rec in rec_list:
                rec_name = rec.get("name")
                print(f"\nChecking participants for {rec_name}...")
                part_res = await http.get(f"https://meet.googleapis.com/v2/{rec_name}/participants", headers=headers)
                print(f"Participants status: {part_res.status_code}")
                if part_res.status_code == 200:
                    print(json.dumps(part_res.json(), indent=2))


async def main():
    target = sys.argv[1] if len(sys.argv) > 1 else ""
    async with httpx.AsyncClient() as http:
        skillswap_google.init(None, http, SUPABASE_URL, SERVICE_KEY)
        conn = await get_mentor_connection(target)
        if not conn:
            return

        user_id = conn["user_id"]
        google_email = conn["google_email"]
        print(f"\nFound connection for user_id={user_id} ({google_email})")
        print("Retrieving access token from Supabase Vault...")
        token = await skillswap_google.get_access_token_for_user(user_id)
        if not token:
            print("[Error] Could not get access token for mentor.")
            return

        print("Access token retrieved successfully!")
        print("\nStep 1: Creating test Google Calendar event with Meet conference data...")
        event_id, meet_url, conf_id = await create_test_meet_event(token)
        if not meet_url:
            print("[Error] Failed to obtain Meet URL.")
            return

        print(f"\nSUCCESS! Google Meet session created:")
        print(f"  Event ID:      {event_id}")
        print(f"  Meet URL:      {meet_url}")
        print(f"  Conference ID: {conf_id}")

        print("\n" + "=" * 60)
        print("ACTION REQUIRED FOR SPIKE TESTING:")
        print(f"1. Open this Meet link: {meet_url}")
        print("2. Join with Account 1 (Mentor / Host)")
        print("3. Join with Account 2 (Learner / Guest)")
        print("4. Stay in the call for ~1 minute, then leave the call.")
        print("=" * 60)

        # Check conference records
        input("\nPress ENTER after both accounts have joined and left the meeting...")
        meeting_code = conf_id or (meet_url.split("/")[-1] if "/" in meet_url else "")
        await check_meet_conference_records(token, meeting_code)


if __name__ == "__main__":
    asyncio.run(main())
