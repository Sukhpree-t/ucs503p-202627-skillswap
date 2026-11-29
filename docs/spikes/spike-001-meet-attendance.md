# Spike 001: Google Meet Attendance API Verification

**Date:** 2026-11-29  
**Goal:** Verify whether the Google Meet REST API (`v2 conferenceRecords.participants` / `participantSessions`) returns attendance telemetry for personal Gmail (`@gmail.com`) and campus Google Workspace (`@thapar.edu`) accounts.

---

## 1. Context & Motivation

Under the Daily.co architecture, SkillSwap received granular presence signals via WebRTC room webhooks and client heartbeats to track attendance and automatically trigger no-show settlement. With the migration to Google Meet:
- Mentors teach on Google Meet.
- If Google Meet REST API v2 provides participant attendance records for personal/campus accounts, SkillSwap can query them for objective dispute and no-show evidence.
- If Google Meet REST API v2 requires Google Workspace Enterprise or does not return participant records for regular Google accounts, SkillSwap will fall back to **report-and-counter-report** (learner reports "mentor didn't show" after grace period, mentor has 24h to respond).

---

## 2. Experimental Setup

- **Backend:** FastAPI with OAuth 2.0 PKCE flow storing refresh tokens in Supabase Vault.
- **Scopes Requested:**
  - `https://www.googleapis.com/auth/calendar.events` (Write calendar events + generate Meet space)
  - `openid`
  - `email`
- **API Tested:** `https://meet.googleapis.com/v2/conferenceRecords`
- **Test Script:** `scripts/spike_meet_attendance.py`

---

## 3. Results

*(To be filled upon user execution of the live OAuth consent & two-account call)*

| Account Type | Host (Mentor) | Guest (Learner) | API Response Status | Participants Returned? | Notes |
|---|---|---|---|---|---|
| Personal Gmail (`@gmail.com`) | Pending test | Pending test | TBD | TBD | |
| Campus Workspace (`@thapar.edu`) | Pending test | Pending test | TBD | TBD | |

---

## 4. Architectural Decision & Recommendation

- If Meet REST API attendance records are available:
  - Query attendance telemetry 15 minutes post-session to substantiate no-show reports.
- If Meet REST API returns 403 / is restricted:
  - Implement **Report & Counter-Report** protocol:
    1. Learner clicks "Mentor Didn't Show" after 15-minute grace deadline.
    2. Booking marked `no_show_reported`.
    3. Mentor notified and given 24 hours to dispute.
    4. Uncontested -> Auto-refund to learner + mentor warning strike.
    5. Contested -> Escalated to admin dispute queue (`disputes` table).
