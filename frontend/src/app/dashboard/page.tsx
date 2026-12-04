"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  Coins,
  Lock,
  BookOpen,
  ArrowRight,
  ShieldCheck,
  Sparkles,
  GraduationCap,
  Calendar,
  Video,
  Star,
  History,
  Clock,
  User,
  CheckCircle2,
  Laptop,
} from "lucide-react";
import ToolsLauncher from "@/components/ToolsLauncher";
import { fetchProfile, UserProfile, fetchUserSessions, UserSessionItem } from "@/lib/api";

export default function DashboardPage() {
  const router = useRouter();
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [sessions, setSessions] = useState<UserSessionItem[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(true);
  const [sessionTab, setSessionTab] = useState<"all" | "upcoming" | "past">("all");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchProfile()
      .then((data) => {
        setProfile(data);
        setLoading(false);
      })
      .catch(() => {
        // If not logged in, redirect to /login
        router.push("/login");
      });

    fetchUserSessions()
      .then((data) => {
        setSessions(data);
        setSessionsLoading(false);
      })
      .catch(() => {
        setSessionsLoading(false);
      });
  }, [router]);

  if (loading) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="animate-pulse space-y-6">
          <div className="h-28 bg-slate-200 rounded-2xl w-full"></div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <div className="h-36 bg-slate-200 rounded-2xl"></div>
            <div className="h-36 bg-slate-200 rounded-2xl"></div>
            <div className="h-36 bg-slate-200 rounded-2xl"></div>
          </div>
        </div>
      </div>
    );
  }

  const offeredCount = profile?.offered_skills?.length || 0;
  const desiredCount = profile?.desired_skills?.length || 0;

  const filteredSessions = sessions.filter((s) => {
    if (sessionTab === "upcoming") {
      return s.status === "confirmed" && s.window_status !== "ended";
    }
    if (sessionTab === "past") {
      return s.status === "completed" || s.window_status === "ended" || s.status === "refunded" || s.status === "cancelled";
    }
    return true;
  });

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 sm:py-10 space-y-8">
      {/* Welcome Banner */}
      <div className="relative overflow-hidden bg-gradient-to-r from-indigo-700 via-indigo-600 to-indigo-800 rounded-3xl p-6 sm:p-8 text-white shadow-xl shadow-indigo-200">
        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="space-y-2">
            <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-indigo-500/30 text-indigo-100 text-xs font-semibold backdrop-blur-md">
              <Sparkles className="w-3.5 h-3.5 text-amber-300" />
              <span>Campus Peer Exchange Node</span>
            </div>
            <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight">
              Welcome back, {profile?.full_name}!
            </h1>
            <p className="text-indigo-100 text-sm max-w-xl">
              {profile?.department} · Year {profile?.study_year} · Active Peer Member
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              href="/search"
              className="px-3.5 py-2 bg-white text-indigo-700 font-bold rounded-xl text-xs sm:text-sm hover:bg-indigo-50 transition-colors shadow-sm inline-flex items-center gap-1.5"
            >
              <Sparkles className="w-4 h-4 text-indigo-600" />
              <span>Find Mentors</span>
            </Link>
            <Link
              href="/availability"
              className="px-3.5 py-2 bg-indigo-500/40 text-white font-semibold rounded-xl text-xs sm:text-sm hover:bg-indigo-500/60 transition-colors backdrop-blur-md inline-flex items-center gap-1.5"
            >
              <span>My Schedule</span>
            </Link>
            <Link
              href="/profile"
              className="px-3.5 py-2 bg-indigo-500/40 text-white font-semibold rounded-xl text-xs sm:text-sm hover:bg-indigo-500/60 transition-colors backdrop-blur-md inline-flex items-center gap-1.5"
            >
              <span>Manage Skills</span>
            </Link>
          </div>
        </div>

        {/* Decorative circle glow */}
        <div className="absolute -right-16 -top-16 w-64 h-64 bg-indigo-500/20 rounded-full blur-3xl pointer-events-none" />
      </div>

      {/* Primary Metrics Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        {/* Available Balance Card */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm hover:shadow-md transition-shadow">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Available Credits
            </span>
            <div className="w-9 h-9 rounded-xl bg-indigo-50 text-indigo-600 flex items-center justify-center">
              <Coins className="w-5 h-5" />
            </div>
          </div>
          <div className="mt-4 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 tabular-nums">
              {(profile?.balance ?? 3).toFixed(2)}
            </span>
            <span className="text-sm font-semibold text-slate-500">hours</span>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Spendable immediately to book peer mentors
          </p>
        </div>

        {/* Escrow Held Card */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm hover:shadow-md transition-shadow">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Escrow Held
            </span>
            <div className="w-9 h-9 rounded-xl bg-amber-50 text-amber-600 flex items-center justify-center">
              <Lock className="w-5 h-5" />
            </div>
          </div>
          <div className="mt-4 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 tabular-nums">
              {(profile?.escrow_balance ?? 0).toFixed(2)}
            </span>
            <span className="text-sm font-semibold text-slate-500">credits</span>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Guaranteed in pending sessions
          </p>
        </div>

        {/* Teaching Skills Card */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm hover:shadow-md transition-shadow">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Teaching Skills
            </span>
            <div className="w-9 h-9 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center">
              <GraduationCap className="w-5 h-5" />
            </div>
          </div>
          <div className="mt-4 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 tabular-nums">
              {offeredCount}
            </span>
            <span className="text-sm font-semibold text-slate-500">offered</span>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Skills you can exchange for credits
          </p>
        </div>

        {/* Learning Goals Card */}
        <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm hover:shadow-md transition-shadow">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Learning Goals
            </span>
            <div className="w-9 h-9 rounded-xl bg-sky-50 text-sky-600 flex items-center justify-center">
              <BookOpen className="w-5 h-5" />
            </div>
          </div>
          <div className="mt-4 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 tabular-nums">
              {desiredCount}
            </span>
            <span className="text-sm font-semibold text-slate-500">goals</span>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Topics you are currently learning
          </p>
        </div>
      </div>

      {/* Skills Preview & Quick Actions */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column: Skills Quick Preview */}
        <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200/80 p-6 shadow-sm space-y-5">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-lg font-bold text-slate-900">Your Active Skill Catalog</h2>
              <p className="text-xs text-slate-500">Configured in US-02 Skill Profile</p>
            </div>
            <Link
              href="/profile"
              className="text-xs font-semibold text-indigo-600 hover:text-indigo-800 flex items-center gap-1"
            >
              <span>Edit Catalog</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Teaching Preview */}
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/80">
              <span className="text-xs font-bold text-slate-700 uppercase tracking-wider block mb-2.5">
                Skills I Teach ({offeredCount})
              </span>
              {offeredCount > 0 ? (
                <div className="space-y-2">
                  {profile?.offered_skills?.slice(0, 3).map((s) => (
                    <div key={s.id} className="flex items-center justify-between bg-white p-2.5 rounded-lg border border-slate-200 text-xs">
                      <span className="font-semibold text-slate-800">{s.name}</span>
                      <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-medium capitalize">
                        {s.level}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-400 py-3 text-center">
                  No teaching skills added yet. Add skills to start earning credits!
                </p>
              )}
            </div>

            {/* Learning Preview */}
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/80">
              <span className="text-xs font-bold text-slate-700 uppercase tracking-wider block mb-2.5">
                Skills I Want to Learn ({desiredCount})
              </span>
              {desiredCount > 0 ? (
                <div className="space-y-2">
                  {profile?.desired_skills?.slice(0, 3).map((s) => (
                    <div key={s.id} className="flex items-center justify-between bg-white p-2.5 rounded-lg border border-slate-200 text-xs">
                      <span className="font-semibold text-slate-800">{s.name}</span>
                      <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 font-medium capitalize">
                        {s.level}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-slate-400 py-3 text-center">
                  No learning goals set. Add goals to get matched with campus mentors.
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Right Column: Time Banking Economy Rules */}
        <div className="bg-gradient-to-br from-slate-900 to-indigo-950 text-white rounded-2xl p-6 shadow-sm flex flex-col justify-between">
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-5 h-5 text-emerald-400" />
              <h3 className="font-bold text-sm tracking-wide uppercase text-indigo-200">
                Time-Banking Rules
              </h3>
            </div>
            <p className="text-xs text-slate-300 leading-relaxed">
              SkillSwap operates on a zero-sum peer time currency. 1 credit equals 1 hour of student knowledge sharing.
            </p>
            <div className="space-y-2.5 text-xs text-slate-300">
              <div className="flex items-center gap-2">
                <div className="w-1.5 h-1.5 rounded-full bg-emerald-400"></div>
                <span>Earn credits by tutoring peers in your strong subjects.</span>
              </div>
              <div className="flex items-center gap-2">
                <div className="w-1.5 h-1.5 rounded-full bg-emerald-400"></div>
                <span>Spend credits to get 1-on-1 help in subjects you want to learn.</span>
              </div>
              <div className="flex items-center gap-2">
                <div className="w-1.5 h-1.5 rounded-full bg-emerald-400"></div>
                <span>Zero financial cost; verified campus student network.</span>
              </div>
            </div>
          </div>

          <div className="mt-6 pt-4 border-t border-slate-800">
            <Link
              href="/wallet"
              className="text-xs font-semibold text-emerald-400 hover:text-emerald-300 flex items-center justify-between"
            >
              <span>View Zero-Sum Ledger Audit</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
        </div>
      </div>

      {/* Session History & Attendance Section */}
      <section id="history" className="bg-white rounded-3xl border border-slate-200/80 p-6 sm:p-8 shadow-sm space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-100">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <History className="w-5 h-5 text-indigo-600" />
              <h2 className="text-xl font-extrabold text-slate-900 tracking-tight">
                Mentoring & Learning Session History
              </h2>
            </div>
            <p className="text-xs text-slate-500">
              Track past sessions you attended or mentored, view Google Meet links, and manage peer ratings.
            </p>
          </div>

          {/* Filter Tabs */}
          <div className="flex items-center p-1 bg-slate-100 rounded-xl self-start sm:self-auto text-xs font-semibold">
            <button
              onClick={() => setSessionTab("all")}
              className={`px-3 py-1.5 rounded-lg transition cursor-pointer ${
                sessionTab === "all"
                  ? "bg-white text-indigo-700 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              All ({sessions.length})
            </button>
            <button
              onClick={() => setSessionTab("upcoming")}
              className={`px-3 py-1.5 rounded-lg transition cursor-pointer ${
                sessionTab === "upcoming"
                  ? "bg-white text-indigo-700 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Upcoming ({sessions.filter((s) => s.status === "confirmed" && s.window_status !== "ended").length})
            </button>
            <button
              onClick={() => setSessionTab("past")}
              className={`px-3 py-1.5 rounded-lg transition cursor-pointer ${
                sessionTab === "past"
                  ? "bg-white text-indigo-700 shadow-xs"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              Past Attendance ({sessions.filter((s) => s.status === "completed" || s.window_status === "ended" || s.status === "refunded" || s.status === "cancelled").length})
            </button>
          </div>
        </div>

        {/* Sessions Content */}
        {sessionsLoading ? (
          <div className="py-12 flex flex-col items-center justify-center space-y-3">
            <div className="w-8 h-8 border-2 border-indigo-600 border-t-transparent rounded-full animate-spin"></div>
            <p className="text-xs text-slate-400">Loading session history...</p>
          </div>
        ) : filteredSessions.length === 0 ? (
          <div className="text-center py-12 px-4 rounded-2xl bg-slate-50 border border-dashed border-slate-200 space-y-3">
            <Calendar className="w-10 h-10 text-slate-300 mx-auto" />
            <h3 className="text-sm font-bold text-slate-700">No sessions found in this view</h3>
            <p className="text-xs text-slate-500 max-w-sm mx-auto">
              {sessionTab === "upcoming"
                ? "You have no upcoming sessions scheduled. Search campus mentors to book a time slot!"
                : "No past attendance history recorded yet."}
            </p>
            <Link
              href="/search"
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-indigo-600 hover:bg-indigo-700 text-white font-semibold text-xs rounded-xl shadow-xs transition"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>Find Mentors & Book</span>
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {filteredSessions.map((s) => {
              const isCompleted = s.status === "completed";
              const isActive = s.window_status === "active";
              const isUpcoming = s.status === "confirmed" && s.window_status === "upcoming";

              return (
                <div
                  key={s.id}
                  className="p-5 rounded-2xl border border-slate-200/80 bg-white hover:border-indigo-200 hover:shadow-md transition-all flex flex-col justify-between space-y-4"
                >
                  <div className="space-y-3">
                    {/* Top row: Role & Status badges */}
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        {s.is_mentor ? (
                          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-indigo-50 text-indigo-700 border border-indigo-200/80">
                            You: Mentor
                          </span>
                        ) : (
                          <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-50 text-emerald-700 border border-emerald-200/80">
                            You: Learner
                          </span>
                        )}
                        <span className="text-xs text-slate-400 font-medium">
                          {s.cost_credits} cr
                        </span>
                      </div>

                      {/* Status Tag */}
                      {isCompleted ? (
                        <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-700 bg-emerald-50 px-2.5 py-0.5 rounded-full border border-emerald-200">
                          <CheckCircle2 className="w-3 h-3 text-emerald-600" />
                          <span>Completed</span>
                        </span>
                      ) : isActive ? (
                        <span className="inline-flex items-center gap-1 text-[11px] font-bold text-rose-700 bg-rose-50 px-2.5 py-0.5 rounded-full border border-rose-200 animate-pulse">
                          <Video className="w-3 h-3 text-rose-600" />
                          <span>Live Now</span>
                        </span>
                      ) : isUpcoming ? (
                        <span className="inline-flex items-center gap-1 text-[11px] font-bold text-blue-700 bg-blue-50 px-2.5 py-0.5 rounded-full border border-blue-200">
                          <Clock className="w-3 h-3 text-blue-600" />
                          <span>Confirmed</span>
                        </span>
                      ) : (
                        <span className="text-[11px] font-semibold text-slate-500 bg-slate-100 px-2 py-0.5 rounded-full capitalize">
                          {s.status}
                        </span>
                      )}
                    </div>

                    {/* Objectives */}
                    <h3 className="font-bold text-slate-900 text-sm line-clamp-1">
                      {s.objectives || "Peer Mentoring Session"}
                    </h3>

                    {/* Partner details */}
                    <div className="flex items-center gap-2.5 py-1 text-xs text-slate-600">
                      <div className="w-7 h-7 rounded-full bg-slate-100 border border-slate-200 flex items-center justify-center text-slate-600 font-bold overflow-hidden shrink-0">
                        {s.partner?.avatar_url ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img src={s.partner.avatar_url} alt="" className="w-full h-full object-cover" />
                        ) : (
                          <User className="w-3.5 h-3.5" />
                        )}
                      </div>
                      <div className="min-w-0">
                        <span className="font-semibold text-slate-800 block truncate">
                          {s.partner?.full_name || "Peer Student"}
                        </span>
                        <span className="text-[11px] text-slate-400 block truncate">
                          {s.is_mentor ? "Learner" : "Mentor"} · {s.partner?.campus_email}
                        </span>
                      </div>
                    </div>

                    {/* Scheduled Time */}
                    <div className="flex items-center gap-1.5 text-xs text-slate-500 bg-slate-50 p-2.5 rounded-xl border border-slate-100">
                      <Calendar className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
                      <span>
                        {new Date(s.scheduled_start).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" })} · {new Date(s.scheduled_start).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                      </span>
                    </div>

                    {/* Review Ratings display */}
                    {s.my_review ? (
                      <div className="flex items-center gap-1.5 text-xs bg-amber-50/70 text-amber-900 p-2 rounded-xl border border-amber-200/60">
                        <Star className="w-3.5 h-3.5 text-amber-500 fill-amber-400 shrink-0" />
                        <span className="font-semibold">Your Review: {s.my_review.rating}/5 stars</span>
                        {s.my_review.comment && (
                          <span className="text-slate-500 text-[11px] truncate italic ml-1">
                            &ldquo;{s.my_review.comment}&rdquo;
                          </span>
                        )}
                      </div>
                    ) : (isCompleted || isActive) ? (
                      <div className="flex items-center gap-1 text-xs text-indigo-600 font-medium">
                        <Star className="w-3.5 h-3.5 text-indigo-500" />
                        <span>Ready for your rating & review</span>
                      </div>
                    ) : null}
                  </div>

                  {/* Action Link */}
                  <div className="pt-2 border-t border-slate-100 flex items-center justify-between">
                    <Link
                      href={`/sessions/${s.id}`}
                      className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2 bg-slate-900 hover:bg-indigo-600 text-white font-bold text-xs rounded-xl shadow-xs transition"
                    >
                      {isActive ? (
                        <>
                          <Video className="w-3.5 h-3.5 text-rose-300" />
                          <span>Join Google Meet</span>
                        </>
                      ) : isCompleted ? (
                        <>
                          <Star className="w-3.5 h-3.5 text-amber-300" />
                          <span>View Summary & Ratings</span>
                        </>
                      ) : (
                        <>
                          <Calendar className="w-3.5 h-3.5" />
                          <span>Open Session Room</span>
                        </>
                      )}
                      <ArrowRight className="w-3.5 h-3.5 ml-1" />
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* US-25: Collaboration Tools Launcher */}
      <section id="collab-tools" className="space-y-4 pt-6 border-t border-slate-200/80 scroll-mt-24">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <div className="p-1.5 rounded-lg bg-indigo-50 text-indigo-600">
                <Laptop className="w-5 h-5" />
              </div>
              <h2 className="text-xl font-bold text-slate-900 tracking-tight">Collaboration Tools</h2>
            </div>
            <p className="text-xs text-slate-500 mt-1">
              Launch shared notebooks, code sandboxes, whiteboards, diagrams, and docs for your peer mentoring sessions.
            </p>
          </div>
        </div>

        <div className="bg-slate-950 p-5 rounded-3xl border border-slate-800 shadow-xl">
          <ToolsLauncher variant="grid" />
        </div>
      </section>
    </div>
  );
}
