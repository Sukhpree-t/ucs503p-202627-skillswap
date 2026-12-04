/**
 * SkillSwap API Client
 * Talks to Python FastAPI backend at http://localhost:8000
 */

export const API_BASE =
  typeof window !== "undefined" && window.location.protocol === "https:" && (!process.env.NEXT_PUBLIC_API_URL || process.env.NEXT_PUBLIC_API_URL.startsWith("http://"))
    ? "/backend-api"
    : (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001");

export interface UserProfile {
  id: string;
  campus_email: string;
  full_name: string;
  avatar_url?: string;
  department?: string;
  study_year?: number;
  bio?: string;
  role: string;
  status: string;
  mentor_rating_avg: number;
  mentor_rating_count: number;
  learner_rating_avg: number;
  learner_rating_count: number;
  balance: number;
  escrow_balance?: number;
  offered_skills?: UserSkill[];
  desired_skills?: UserSkill[];
}

export interface UserSkill {
  id: string;
  skill_id: string;
  name: string;
  slug: string;
  category?: string;
  level: "beginner" | "intermediate" | "advanced";
  description?: string;
  hourly_rate_credits?: number;
  embedding_stale?: boolean;
}

export interface AppConfig {
  starter_credits: number;
  campus_domain: string;
  campus_node: string;
}

export async function fetchAppConfig(): Promise<AppConfig> {
  return apiRequest<AppConfig>("/config");
}

export interface SkillCatalogItem {
  id: string;
  name: string;
  slug: string;
  category: string;
}

export interface LedgerTransactionItem {
  transaction_id: string;
  type: string;
  description: string;
  created_at: string;
  direction: "debit" | "credit";
  amount: number;
  delta: number;
}

export interface WalletSummary {
  account_id: string;
  available_balance: number;
  escrow_balance: number;
  total_balance: number;
  history: LedgerTransactionItem[];
}

export interface LedgerAuditResult {
  report_id: string;
  passed: boolean;
  zero_sum_delta: number;
  total_debits: number;
  total_credits: number;
  total_issued: number;
  audited_at: string;
}

// Storage helpers
export function getAuthToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("skillswap_token");
}

export function setAuthSession(token: string, user: UserProfile): void {
  if (typeof window === "undefined") return;
  localStorage.setItem("skillswap_token", token);
  localStorage.setItem("skillswap_user", JSON.stringify(user));
}

export function clearAuthSession(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem("skillswap_token");
  localStorage.removeItem("skillswap_user");
}

export function getStoredUser(): UserProfile | null {
  if (typeof window === "undefined") return null;
  const raw = localStorage.getItem("skillswap_user");
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

// API caller
async function apiRequest<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const token = getAuthToken();
  const headers: HeadersInit = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };

  if (token) {
    (headers as Record<string, string>)["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let errorMsg = `Server error (${res.status})`;
    try {
      const errData = await res.json();
      errorMsg = errData.detail || errData.message || errorMsg;
    } catch {
      // ignore
    }
    throw new Error(errorMsg);
  }

  return res.json() as Promise<T>;
}

// Auth API (US-01)
export async function campusSSOLogin(params: {
  email: string;
  full_name?: string;
  department?: string;
  study_year?: number;
}): Promise<{ token: string; user: UserProfile }> {
  const data = await apiRequest<{ token: string; user: UserProfile }>("/auth/campus-sso", {
    method: "POST",
    body: JSON.stringify(params),
  });
  setAuthSession(data.token, data.user);
  return data;
}

export async function fetchAuthMe(): Promise<UserProfile> {
  const user = await apiRequest<UserProfile>("/auth/me");
  if (typeof window !== "undefined") {
    localStorage.setItem("skillswap_user", JSON.stringify(user));
  }
  return user;
}

// Profile API (US-02)
export async function fetchProfile(): Promise<UserProfile> {
  return apiRequest<UserProfile>("/profile/me");
}

export async function updateProfileDetails(params: {
  bio?: string;
  department?: string;
  study_year?: number;
}): Promise<UserProfile> {
  return apiRequest<UserProfile>("/profile/me", {
    method: "PUT",
    body: JSON.stringify(params),
  });
}

export async function fetchSkillsCatalog(): Promise<SkillCatalogItem[]> {
  return apiRequest<SkillCatalogItem[]>("/skills");
}

export async function addProfileSkill(params: {
  skill_name: string;
  kind: "offered" | "desired";
  level: "beginner" | "intermediate" | "advanced";
  hourly_rate_credits?: number;
  description?: string;
}): Promise<UserProfile> {
  return apiRequest<UserProfile>("/profile/skills", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export async function deleteProfileSkill(userSkillId: string): Promise<UserProfile> {
  return apiRequest<UserProfile>(`/profile/skills/${userSkillId}`, {
    method: "DELETE",
  });
}

// Wallet & Ledger API (US-04)
export async function fetchWalletSummary(): Promise<WalletSummary> {
  return apiRequest<WalletSummary>("/wallet/me");
}

export async function fetchLedgerAudit(): Promise<LedgerAuditResult> {
  return apiRequest<LedgerAuditResult>("/wallet/audit");
}

// ----------------------------------------------------------------------------
// SPRINT 2: Availability & Discovery (US-08, US-05, US-07)
// ----------------------------------------------------------------------------

export interface AvailabilitySlot {
  id: string;
  mentor_id: string;
  skill_id?: string | null;
  skill_name?: string | null;
  start_time: string;
  end_time: string;
  rate_credits: number;
  status: "open" | "booked" | "cancelled";
  created_at: string;
}

export interface MentorSearchResult {
  mentor_id: string;
  full_name: string;
  avatar_url?: string;
  department?: string;
  study_year?: number;
  bio?: string;
  rating: number;
  rating_count: number;
  matched_skill: string;
  rate_credits: number;
  similarity: number;
  match_score: number;
  offered_skills: Array<{ id: string; skill_name: string; level: string; hourly_rate_credits: number; category?: string }>;
  next_slot?: AvailabilitySlot | null;
}

export interface MentorPublicProfile {
  id: string;
  full_name: string;
  avatar_url?: string;
  department?: string;
  study_year?: number;
  bio?: string;
  mentor_rating_avg: number;
  mentor_rating_count: number;
  offered_skills: Array<{ id: string; skill_name: string; level: string; hourly_rate_credits: number; category?: string }>;
  open_slots: AvailabilitySlot[];
}

export async function fetchMySlots(): Promise<AvailabilitySlot[]> {
  return apiRequest<AvailabilitySlot[]>("/slots/mine");
}

export async function createAvailabilitySlot(params: {
  start_time: string;
  end_time: string;
  rate_credits: number;
  skill_id?: string;
}): Promise<AvailabilitySlot> {
  return apiRequest<AvailabilitySlot>("/slots", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export async function deleteAvailabilitySlot(slotId: string): Promise<AvailabilitySlot> {
  return apiRequest<AvailabilitySlot>(`/slots/${slotId}`, {
    method: "DELETE",
  });
}

export async function searchMentors(
  goal: string,
  maxRate?: number,
  minRating: number = 0.0
): Promise<{ results: MentorSearchResult[]; suggest_broader: boolean }> {
  let url = `/search/mentors?q=${encodeURIComponent(goal.trim())}&min_rating=${minRating}`;
  if (maxRate !== undefined) {
    url += `&max_rate=${maxRate}`;
  }
  return apiRequest<{ results: MentorSearchResult[]; suggest_broader: boolean }>(url);
}

export async function fetchMentorProfile(mentorId: string): Promise<MentorPublicProfile> {
  return apiRequest<MentorPublicProfile>(`/mentors/${mentorId}`);
}

export async function fetchMentorSlots(mentorId: string): Promise<AvailabilitySlot[]> {
  return apiRequest<AvailabilitySlot[]>(`/slots/mentor/${mentorId}`);
}

export interface BookingResponse {
  booking_id: string;
  status: string;
}

export interface BookingPrecheckResponse {
  can_book: boolean;
  required: number;
  current: number;
}

export interface NotificationItem {
  id: string;
  user_id: string;
  type: string;
  title: string;
  body?: string;
  data?: Record<string, unknown>;
  read_at?: string;
  created_at: string;
}

export async function bookSessionSlot(slotId: string, objectives?: string): Promise<BookingResponse> {
  return apiRequest<BookingResponse>("/booking", {
    method: "POST",
    body: JSON.stringify({ slot_id: slotId, objectives }),
  });
}

export async function fetchBookingPrecheck(slotId: string): Promise<BookingPrecheckResponse> {
  return apiRequest<BookingPrecheckResponse>(`/api/v1/bookings/precheck/${slotId}`);
}

export async function fetchNotifications(): Promise<NotificationItem[]> {
  return apiRequest<NotificationItem[]>("/api/v1/notifications");
}

export interface JoinSessionResponse {
  room_name: string;
  url: string;
  token: string;
  jti: string;
  expires_at: string;
  is_owner: boolean;
}

export interface SignOffResponse {
  result: string;
  status: string;
  audit_passed?: boolean;
  warning?: string;
  discrepancy?: unknown;
}

export async function joinVideoSession(bookingId: string): Promise<JoinSessionResponse> {
  return apiRequest<JoinSessionResponse>(`/api/v1/sessions/${bookingId}/join`, {
    method: "POST",
  });
}

export async function sendSessionHeartbeat(bookingId: string): Promise<{ ok: boolean }> {
  return apiRequest<{ ok: boolean }>(`/api/v1/sessions/${bookingId}/heartbeat`, {
    method: "POST",
  });
}

export async function signOffBooking(bookingId: string): Promise<SignOffResponse> {
  return apiRequest<SignOffResponse>(`/api/v1/bookings/${bookingId}/sign-off`, {
    method: "POST",
  });
}

export interface SessionDetailsResponse {
  id: string;
  slot_id: string;
  learner_id: string;
  mentor_id: string;
  scheduled_start: string;
  scheduled_end: string;
  status: string;
  escrow_status: string;
  cost_credits: number;
  objectives?: string;
  meeting_url?: string | null;
  meeting_provider?: string;
  calendar_event_id?: string | null;
  learner_signed_off: boolean;
  mentor_signed_off: boolean;
  settled_at?: string | null;
  is_mentor: boolean;
  window_open: boolean;
  window_status: "upcoming" | "active" | "ended";
  mentor?: { id: string; full_name: string; campus_email: string; avatar_url?: string };
  learner?: { id: string; full_name: string; campus_email: string; avatar_url?: string };
  partner?: { id: string; full_name: string; campus_email: string; avatar_url?: string };
  my_review?: SessionReview;
  partner_review?: SessionReview;
}

export interface SessionReview {
  id: string;
  booking_id: string;
  reviewer_id: string;
  reviewee_id: string;
  reviewer_role: "learner" | "mentor";
  rating: number;
  punctuality?: number;
  comment?: string;
  created_at: string;
}

export interface UserSessionItem {
  id: string;
  slot_id: string;
  learner_id: string;
  mentor_id: string;
  skill_id?: string;
  objectives?: string;
  cost_credits: number;
  scheduled_start: string;
  scheduled_end: string;
  status: "confirmed" | "completed" | "cancelled" | "refunded" | "disputed" | "in_progress";
  escrow_status: "held" | "released" | "refunded" | "disputed";
  meeting_url?: string;
  meeting_provider?: string;
  calendar_event_id?: string;
  is_mentor: boolean;
  partner?: {
    id: string;
    full_name: string;
    campus_email: string;
    avatar_url?: string;
    department?: string;
  };
  window_open: boolean;
  window_status: "upcoming" | "active" | "ended";
  my_review?: SessionReview;
  partner_review?: SessionReview;
}

export async function fetchUserSessions(): Promise<UserSessionItem[]> {
  return apiRequest<UserSessionItem[]>("/api/v1/sessions");
}

export async function submitSessionReview(
  bookingId: string,
  review: { rating: number; punctuality?: number; comment?: string }
): Promise<{ status: string; review: SessionReview }> {
  return apiRequest<{ status: string; review: SessionReview }>(`/api/v1/sessions/${bookingId}/review`, {
    method: "POST",
    body: JSON.stringify(review),
  });
}

export async function fetchSessionDetails(bookingId: string): Promise<SessionDetailsResponse> {
  return apiRequest<SessionDetailsResponse>(`/api/v1/sessions/${bookingId}`);
}

export async function setManualMeetLink(
  bookingId: string,
  meetingUrl: string
): Promise<{ status: string; meeting_url: string }> {
  return apiRequest<{ status: string; meeting_url: string }>(`/api/v1/sessions/${bookingId}/manual-link`, {
    method: "POST",
    body: JSON.stringify({ meeting_url: meetingUrl }),
  });
}

// US-24: Collaboration resources
export interface SessionResource {
  id: string;
  booking_id: string;
  added_by: string;
  tool: string;
  title: string;
  url: string;
  created_at: string;
  added_by_profile?: { id: string; full_name: string };
}

export async function fetchSessionResources(bookingId: string): Promise<SessionResource[]> {
  return apiRequest<SessionResource[]>(`/api/v1/sessions/${bookingId}/resources`);
}

export async function addSessionResource(
  bookingId: string,
  url: string,
  title: string
): Promise<SessionResource> {
  return apiRequest<SessionResource>(`/api/v1/sessions/${bookingId}/resources`, {
    method: "POST",
    body: JSON.stringify({ url, title }),
  });
}
