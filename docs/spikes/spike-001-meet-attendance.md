# Spike 001: Google Meet Attendance API Verification

**Date:** 2026-11-29  
**Goal:** Verify whether the Google Meet REST API (`v2 conferenceRecords.participants` / `participantSessions`) returns attendance telemetry for personal Gmail (`@gmail.com`) and campus Google Workspace (`@thapar.edu`) accounts.

---

## 1. Context & Motivation

Under the Daily.co architecture, SkillSwap received granular presence signals via WebRTC room webhooks and client heartbeats to track attendance and automatically trigger no-show settlement. With the migration to Google Meet:
- Mentors teach on Google Meet.
- If Google Meet REST API v2 provides participant attendance records for personal/campus accounts, SkillSwap can query them for objective dispute and no-show evidence.
- If Google Meet REST API v2 is restricted, SkillSwap falls back to the **Report-and-Counter-Report** protocol.

---

## 2. Experimental Setup

- **Backend:** FastAPI with OAuth 2.0 PKCE flow storing refresh tokens in Supabase Vault.
- **Accounts Tested:**
  1. Personal Gmail: `dev.sukhpreet@gmail.com`
  2. Campus Workspace: `ssingh32_be24@thapar.edu`
- **Scopes Configured:** `https://www.googleapis.com/auth/calendar.events`, `openid`, `email`
- **Endpoint Tested:** `https://meet.googleapis.com/v2/conferenceRecords`

---

## 3. Results & Findings

| Account Type | Host (Mentor) | API Response Status | Error Detail | Participants Returned? |
|---|---|---|---|---|
| Personal Gmail (`@gmail.com`) | `dev.sukhpreet@gmail.com` | `403 Forbidden` | `ACCESS_TOKEN_SCOPE_INSUFFICIENT` | No |
| Campus Workspace (`@thapar.edu`) | `ssingh32_be24@thapar.edu` | `403 Forbidden` | `ACCESS_TOKEN_SCOPE_INSUFFICIENT` | No |

### Analysis:
1. Google Meet REST API v2 (`conferenceRecords`) requires sensitive/restricted scope `https://www.googleapis.com/auth/meetings.space.readonly` or Google Workspace Domain-Wide Delegation.
2. Personal Google accounts (`@gmail.com`) do not have access to Google Workspace audit telemetry.
3. Campus accounts (`@thapar.edu`) without specific Workspace admin tenant permissions cannot read organization-wide Meet participant logs.
4. Meeting link generation via Google Calendar API (`conferenceDataVersion=1`) succeeds 100% reliably on both account types.

---

## 4. Architectural Decision & Protocol Selection

Per the approved migration plan:
Since Google Meet REST API v2 attendance records are not universally available across peer campus student accounts without domain administrator privileges:

SkillSwap will use the **Report-and-Counter-Report** protocol for no-shows and disputes:
1. **Gated Join Window:** The Google Meet link is unlocked 10 minutes prior to session start and kept open until 15 minutes post-session.
2. **Audit Telemetry:** `session_events` audits `join_clicked` whenever either participant launches Google Meet.
3. **No-Show Reporting:**
   - If the mentor fails to show, after the 10-minute grace deadline, the learner can submit a "Mentor Didn't Show" report from the session page.
   - The booking is transitioned to `no_show_reported`.
   - The mentor is notified and given 24 hours to contest with counter-evidence.
   - If uncontested after 24h &rarr; Automatic 100% refund to learner, and a warning strike recorded for the mentor.
   - If contested &rarr; Escalated to the SkillSwap campus admin dispute queue for human review.
