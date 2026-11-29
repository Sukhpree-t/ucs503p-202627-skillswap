"use client";

import { useEffect, useState, useCallback } from "react";
import { useParams } from "next/navigation";
import {
  Video,
  CheckCircle,
  AlertCircle,
  Clock,
  Shield,
  ArrowLeft,
  Loader2,
  ExternalLink,
  Calendar,
  User,
  Coins,
  Send,
  Flag,
  Star,
  CheckCircle2,
  MessageSquare,
  Link2,
  Plus,
  Globe,
} from "lucide-react";
import Link from "next/link";
import {
  fetchSessionDetails,
  SessionDetailsResponse,
  signOffBooking,
  SignOffResponse,
  setManualMeetLink,
  joinVideoSession,
  submitSessionReview,
  fetchSessionResources,
  addSessionResource,
  SessionResource,
} from "@/lib/api";

export default function SessionRoomPage() {
  const params = useParams();
  const bookingId = params.id as string;

  const [loading, setLoading] = useState(true);
  const [session, setSession] = useState<SessionDetailsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Manual Meet link form state (mentor only)
  const [manualLink, setManualLink] = useState("");
  const [savingLink, setSavingLink] = useState(false);
  const [linkError, setLinkError] = useState<string | null>(null);

  // Settlement / sign-off state
  const [settling, setSettling] = useState(false);
  const [settleStatus, setSettleStatus] = useState<SignOffResponse | null>(null);
  const [showSignOffModal, setShowSignOffModal] = useState(false);

  // Countdown timer until unlock
  const [timeUntilStart, setTimeUntilStart] = useState<string>("");

  // Review & Rating state
  const [rating, setRating] = useState<number>(5);
  const [hoverRating, setHoverRating] = useState<number>(0);
  const [punctuality, setPunctuality] = useState<number>(5);
  const [comment, setComment] = useState<string>("");
  const [submittingReview, setSubmittingReview] = useState<boolean>(false);
  const [reviewSavedMessage, setReviewSavedMessage] = useState<string | null>(null);

  // US-24: Shared workspace resources
  const [resources, setResources] = useState<SessionResource[]>([]);
  const [newUrl, setNewUrl] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [addingResource, setAddingResource] = useState(false);
  const [resourceError, setResourceError] = useState<string | null>(null);

  const loadSession = useCallback(async () => {
    if (!bookingId) return;
    try {
      const data = await fetchSessionDetails(bookingId);
      setSession(data);
      if (data.my_review) {
        setRating(data.my_review.rating);
        setComment(data.my_review.comment || "");
        if (data.my_review.punctuality) setPunctuality(data.my_review.punctuality);
      }
      setError(null);
      // Load collaboration resources
      try {
        const res = await fetchSessionResources(bookingId);
        setResources(res);
      } catch {
        // non-fatal — table may not be migrated yet
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load session details.");
    } finally {
      setLoading(false);
    }
  }, [bookingId]);

  useEffect(() => {
    loadSession();
    // Poll every 10 seconds to auto-refresh meeting link or counterpart sign-off
    const interval = setInterval(loadSession, 10000);
    return () => clearInterval(interval);
  }, [loadSession]);

  // Countdown calculation
  useEffect(() => {
    if (!session) return;
    const updateCountdown = () => {
      const now = new Date().getTime();
      const start = new Date(session.scheduled_start).getTime();
      const unlockTime = start - 10 * 60 * 1000; // 10 min early
      const diff = unlockTime - now;

      if (diff <= 0) {
        setTimeUntilStart("");
      } else {
        const mins = Math.floor(diff / 60000);
        const secs = Math.floor((diff % 60000) / 1000);
        setTimeUntilStart(`${mins}m ${secs < 10 ? "0" : ""}${secs}s`);
      }
    };

    updateCountdown();
    const timer = setInterval(updateCountdown, 1000);
    return () => clearInterval(timer);
  }, [session]);

  const handleOpenMeet = async () => {
    if (!session?.meeting_url) return;
    try {
      // Record join_clicked audit event on backend
      await joinVideoSession(bookingId);
    } catch {
      // Non-blocking for opening Meet
    }
    window.open(session.meeting_url, "_blank", "noopener,noreferrer");
  };

  const handleSaveManualLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!manualLink.trim()) return;
    setSavingLink(true);
    setLinkError(null);
    try {
      const res = await setManualMeetLink(bookingId, manualLink.trim());
      setSession((prev) => (prev ? { ...prev, meeting_url: res.meeting_url, meeting_provider: "manual" } : null));
      setManualLink("");
    } catch (err: unknown) {
      setLinkError(err instanceof Error ? err.message : "Failed to save meeting link.");
    } finally {
      setSavingLink(false);
    }
  };

  const handleSignOff = async () => {
    try {
      setSettling(true);
      const res = await signOffBooking(bookingId);
      setSettleStatus(res);
      setShowSignOffModal(false);
      await loadSession();
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "Sign-off failed.");
    } finally {
      setSettling(false);
    }
  };

  const handleSubmitReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!rating || rating < 1 || rating > 5) return;
    setSubmittingReview(true);
    setReviewSavedMessage(null);
    try {
      await submitSessionReview(bookingId, {
        rating,
        punctuality,
        comment: comment.trim(),
      });
      setReviewSavedMessage("Your review & rating have been saved successfully!");
      await loadSession();
    } catch (err: unknown) {
      alert(err instanceof Error ? err.message : "Failed to submit review.");
    } finally {
      setSubmittingReview(false);
    }
  };

  const handleAddResource = async (e: React.FormEvent) => {
    e.preventDefault();
    setAddingResource(true);
    setResourceError(null);
    try {
      const resource = await addSessionResource(bookingId, newUrl.trim(), newTitle.trim() || newUrl.trim());
      setResources((prev) => [...prev, resource]);
      setNewUrl("");
      setNewTitle("");
    } catch (err: unknown) {
      setResourceError(err instanceof Error ? err.message : "Failed to add link.");
    } finally {
      setAddingResource(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col items-center justify-center p-6 space-y-4">
        <Loader2 className="w-10 h-10 text-indigo-400 animate-spin" />
        <h2 className="text-lg font-semibold text-slate-200">Loading Session Details...</h2>
        <p className="text-xs text-slate-400">Verifying session participant access and escrow status...</p>
      </div>
    );
  }

  if (error || !session) {
    return (
      <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col items-center justify-center p-6">
        <div className="max-w-md w-full bg-slate-900 border border-rose-900/60 rounded-2xl p-8 text-center space-y-5 shadow-2xl">
          <div className="w-14 h-14 rounded-full bg-rose-500/10 text-rose-400 mx-auto flex items-center justify-center">
            <AlertCircle className="w-8 h-8" />
          </div>
          <div>
            <h3 className="text-lg font-bold text-white">Access Denied or Not Found</h3>
            <p className="mt-2 text-sm text-slate-300 leading-relaxed">{error || "Session not found."}</p>
          </div>
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-sm font-semibold transition"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Return to Dashboard</span>
          </Link>
        </div>
      </div>
    );
  }

  const isMentor = session.is_mentor;
  const isSettled = session.status === "settled" || settleStatus?.status === "settled";
  const userSignedOff = isMentor ? session.mentor_signed_off : session.learner_signed_off;
  const counterpartSignedOff = isMentor ? session.learner_signed_off : session.mentor_signed_off;
  const counterpartRole = isMentor ? "Learner" : "Mentor";
  const counterpartName = isMentor ? session.learner?.full_name : session.mentor?.full_name;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {/* Top Session Header */}
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur px-6 py-4 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center space-x-4">
          <Link
            href="/dashboard"
            className="flex items-center text-sm font-medium text-slate-400 hover:text-white transition"
          >
            <ArrowLeft className="w-4 h-4 mr-1.5" />
            Dashboard
          </Link>
          <div className="h-4 w-px bg-slate-800 hidden sm:block" />
          <div className="flex items-center space-x-2">
            <Video className="w-5 h-5 text-indigo-400" />
            <h1 className="text-base font-semibold text-white">SkillSwap Mentoring Session</h1>
            {isMentor ? (
              <span className="px-2.5 py-0.5 text-xs font-bold rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                Mentor
              </span>
            ) : (
              <span className="px-2.5 py-0.5 text-xs font-bold rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                Learner
              </span>
            )}
          </div>
        </div>

        {/* Top actions: Sign-off settlement */}
        <div className="flex items-center space-x-3">
          {isSettled ? (
            <div className="flex items-center space-x-2 px-3 py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-sm font-semibold">
              <CheckCircle className="w-4 h-4 text-emerald-400" />
              <span>Session Settled</span>
            </div>
          ) : userSignedOff ? (
            <div className="flex items-center space-x-2 px-3 py-1.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-300 text-sm font-semibold">
              <Clock className="w-4 h-4 text-amber-400" />
              <span>Waiting for {counterpartRole}</span>
            </div>
          ) : (
            <button
              onClick={() => setShowSignOffModal(true)}
              className="inline-flex items-center px-4 py-2 text-sm font-bold rounded-xl text-white bg-indigo-600 hover:bg-indigo-500 transition shadow-sm border border-indigo-500/30 cursor-pointer"
            >
              <CheckCircle className="w-4 h-4 mr-2" />
              Complete & Sign Off
            </button>
          )}
        </div>
      </header>

      {/* Settlement Status Banner */}
      {isSettled ? (
        <div className="px-6 py-3 border-b text-sm font-medium bg-emerald-950/60 border-emerald-800 text-emerald-200 flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <CheckCircle className="w-5 h-5 text-emerald-400 shrink-0" />
            <span>Both parties confirmed sign-off. Escrow credits successfully settled in the ledger.</span>
          </div>
          <span className="inline-flex items-center px-2 py-0.5 rounded text-xs bg-emerald-900/60 text-emerald-300 border border-emerald-700">
            <Shield className="w-3 h-3 mr-1" />
            Ledger Audit Verified
          </span>
        </div>
      ) : userSignedOff ? (
        <div className="px-6 py-3 border-b text-sm font-medium bg-amber-950/60 border-amber-800 text-amber-200 flex items-center space-x-2">
          <Clock className="w-5 h-5 text-amber-400 shrink-0" />
          <span>You have confirmed sign-off. Waiting for {counterpartName || counterpartRole} to sign off to finalize settlement.</span>
        </div>
      ) : null}

      {/* Main Content Area */}
      <main className="flex-1 max-w-4xl w-full mx-auto p-6 sm:p-10 space-y-8">
        {/* Session Metadata Card */}
        <div className="bg-slate-900/90 border border-slate-800 rounded-3xl p-6 sm:p-8 shadow-xl space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-6 border-b border-slate-800">
            <div>
              <span className="text-xs uppercase font-bold tracking-wider text-indigo-400">
                1-on-1 Peer Session
              </span>
              <h2 className="text-2xl font-extrabold text-white mt-1">
                {session.objectives || "Peer Mentoring Session"}
              </h2>
            </div>
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-800 text-emerald-400 text-xs font-bold border border-slate-700">
                <Coins className="w-3.5 h-3.5 text-emerald-400" />
                <span>{session.cost_credits} Credit in Escrow</span>
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-6 text-sm">
            <div className="space-y-1">
              <span className="text-xs text-slate-400 font-medium">Mentor</span>
              <div className="flex items-center gap-2 text-white font-semibold">
                <User className="w-4 h-4 text-indigo-400" />
                <span>{session.mentor?.full_name || "Campus Mentor"}</span>
              </div>
              <p className="text-xs text-slate-500">{session.mentor?.campus_email}</p>
            </div>

            <div className="space-y-1">
              <span className="text-xs text-slate-400 font-medium">Learner</span>
              <div className="flex items-center gap-2 text-white font-semibold">
                <User className="w-4 h-4 text-emerald-400" />
                <span>{session.learner?.full_name || "Campus Learner"}</span>
              </div>
              <p className="text-xs text-slate-500">{session.learner?.campus_email}</p>
            </div>

            <div className="space-y-1">
              <span className="text-xs text-slate-400 font-medium">Scheduled Time</span>
              <div className="flex items-center gap-2 text-white font-semibold">
                <Calendar className="w-4 h-4 text-amber-400" />
                <span>{new Date(session.scheduled_start).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
              </div>
              <p className="text-xs text-slate-500">
                {new Date(session.scheduled_start).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" })}
              </p>
            </div>
          </div>
        </div>

        {/* Google Meet Hero Card */}
        <div className="bg-gradient-to-b from-slate-900 to-slate-900/80 border border-slate-800 rounded-3xl p-8 sm:p-10 shadow-2xl text-center space-y-6">
          <div className="w-20 h-20 rounded-3xl bg-blue-500/10 border border-blue-500/20 text-blue-400 mx-auto flex items-center justify-center shadow-inner">
            <Video className="w-10 h-10" />
          </div>

          <div className="space-y-2 max-w-lg mx-auto">
            <h3 className="text-xl sm:text-2xl font-bold text-white tracking-tight">
              Google Meet Conference
            </h3>
            <p className="text-sm text-slate-400 leading-relaxed">
              Mentoring sessions on SkillSwap run via Google Meet. Click below to launch the video meeting in a new tab.
            </p>
          </div>

          {/* Join State Display */}
          <div className="pt-2 flex flex-col items-center justify-center space-y-4">
            {timeUntilStart ? (
              /* Outside Join Window (Too Early) */
              <div className="space-y-3">
                <div className="inline-flex items-center gap-2 px-4 py-2 rounded-2xl bg-amber-500/10 border border-amber-500/20 text-amber-300 text-sm font-semibold">
                  <Clock className="w-4 h-4 animate-pulse text-amber-400" />
                  <span>Unlocks in {timeUntilStart}</span>
                </div>
                <p className="text-xs text-slate-500">
                  The Google Meet link unlocks 10 minutes prior to scheduled start time.
                </p>
              </div>
            ) : session.meeting_url ? (
              /* Inside Window and Link Available */
              <div className="space-y-4">
                <button
                  type="button"
                  onClick={handleOpenMeet}
                  className="inline-flex items-center gap-3 px-8 py-4 rounded-2xl bg-blue-600 hover:bg-blue-500 text-white font-extrabold text-base shadow-lg shadow-blue-600/30 hover:shadow-blue-600/50 transition-all transform hover:-translate-y-0.5 cursor-pointer"
                >
                  <Video className="w-6 h-6" />
                  <span>Open Google Meet</span>
                  <ExternalLink className="w-4 h-4 ml-1 opacity-80" />
                </button>
                <p className="text-xs text-slate-400">
                  Google Meet will open in a new tab. Once completed, return here to sign off and release escrow.
                </p>
              </div>
            ) : isMentor ? (
              /* Link Not Set & Current User is Mentor */
              <div className="max-w-md w-full bg-slate-950/60 border border-slate-800 rounded-2xl p-6 text-left space-y-4">
                <div>
                  <h4 className="text-sm font-bold text-white">Provide Google Meet Link</h4>
                  <p className="text-xs text-slate-400 mt-1">
                    Connect Google Calendar in your profile to auto-generate links, or paste a link below for this session:
                  </p>
                </div>

                {linkError && (
                  <div className="p-3 bg-rose-500/10 border border-rose-500/20 rounded-xl text-rose-300 text-xs flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0 text-rose-400" />
                    <span>{linkError}</span>
                  </div>
                )}

                <form onSubmit={handleSaveManualLink} className="space-y-3">
                  <input
                    type="url"
                    required
                    placeholder="https://meet.google.com/xxx-yyyy-zzz"
                    value={manualLink}
                    onChange={(e) => setManualLink(e.target.value)}
                    className="w-full px-4 py-2.5 rounded-xl bg-slate-900 border border-slate-700 text-white text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <button
                    type="submit"
                    disabled={savingLink}
                    className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 bg-blue-600 hover:bg-blue-500 text-white font-bold rounded-xl text-xs transition cursor-pointer disabled:opacity-50"
                  >
                    {savingLink ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                    <span>Save Meet Link for Learner</span>
                  </button>
                </form>
              </div>
            ) : (
              /* Link Not Set & Current User is Learner */
              <div className="space-y-3 py-4">
                <div className="flex items-center gap-2 text-slate-400 text-sm justify-center">
                  <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
                  <span>Waiting for mentor to provide the Google Meet link...</span>
                </div>
                <p className="text-xs text-slate-500">
                  This page will automatically refresh as soon as the mentor provides the link.
                </p>
              </div>
            )}
          </div>
        </div>

        {/* US-24: Shared Workspace Card */}
        <div className="bg-slate-900/90 border border-slate-800 rounded-3xl p-6 sm:p-8 shadow-xl space-y-5">
          <div className="flex items-center gap-2 pb-4 border-b border-slate-800">
            <Link2 className="w-5 h-5 text-indigo-400" />
            <h3 className="text-lg font-bold text-white">Shared Workspace</h3>
          </div>

          {/* Quick-start buttons */}
          <div>
            <p className="text-xs text-slate-400 mb-3">Start a new document and share the link below:</p>
            <div className="flex flex-wrap gap-2">
              {[
                { label: "Google Colab", href: "https://colab.new" },
                { label: "Google Docs", href: "https://docs.new" },
                { label: "Excalidraw", href: "https://excalidraw.com" },
                { label: "FigJam", href: "https://www.figma.com/figjam/" },
                { label: "Canva", href: "https://www.canva.com/design/new" },
              ].map(({ label, href }) => (
                <a
                  key={label}
                  href={href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg bg-indigo-500/10 text-indigo-300 border border-indigo-500/30 hover:bg-indigo-500/20 transition-colors"
                >
                  <Globe className="w-3.5 h-3.5" />
                  {label}
                </a>
              ))}
            </div>
          </div>

          {/* Paste-a-link form */}
          <form onSubmit={handleAddResource} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto] gap-2">
              <input
                type="url"
                placeholder="Paste a collaboration link (https://…)"
                value={newUrl}
                onChange={(e) => setNewUrl(e.target.value)}
                required
                className="bg-slate-800 border border-slate-700 rounded-xl px-3 py-2 text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <input
                type="text"
                placeholder="Label (optional)"
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                maxLength={200}
                className="bg-slate-800 border border-slate-700 rounded-xl px-3 py-2 text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
            </div>
            {resourceError && (
              <p className="text-xs text-rose-400 flex items-start gap-1">
                <AlertCircle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                {resourceError}
              </p>
            )}
            <button
              type="submit"
              disabled={addingResource || !newUrl.trim()}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-semibold text-white transition-colors"
            >
              {addingResource ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
              Add Link
            </button>
          </form>

          {/* Privacy note */}
          <p className="text-xs text-amber-400/80 bg-amber-500/10 border border-amber-500/20 rounded-xl px-3 py-2">
            💡 Set the document to &quot;anyone with the link can edit&quot; and turn off sharing when the session ends.
          </p>

          {/* Added links list */}
          {resources.length > 0 ? (
            <ul className="space-y-2">
              {resources.map((r) => (
                <li
                  key={r.id}
                  className="flex items-center justify-between gap-3 bg-slate-800/60 border border-slate-700/50 rounded-xl px-4 py-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-semibold px-2 py-0.5 rounded-md bg-indigo-500/15 text-indigo-300 border border-indigo-500/25">
                        {r.tool}
                      </span>
                      <span className="text-sm font-medium text-slate-200 truncate">{r.title}</span>
                    </div>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Added by {r.added_by_profile?.full_name ?? "participant"} •{" "}
                      {new Date(r.created_at).toLocaleString()}
                    </p>
                  </div>
                  <a
                    href={r.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="shrink-0 inline-flex items-center gap-1 text-xs font-semibold text-indigo-400 hover:text-indigo-300 transition-colors"
                  >
                    Open <ExternalLink className="w-3.5 h-3.5" />
                  </a>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-500 text-center py-2">No collaboration links added yet.</p>
          )}
        </div>

        {/* User Rating & Review Card */}
        <div className="bg-slate-900/90 border border-slate-800 rounded-3xl p-6 sm:p-8 shadow-xl space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-4 border-b border-slate-800">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <Star className="w-5 h-5 text-amber-400 fill-amber-400" />
                <h3 className="text-lg font-bold text-white">
                  Rate & Review Your Experience
                </h3>
              </div>
              <p className="text-xs text-slate-400">
                Share your feedback on this mentoring session with {counterpartName || counterpartRole}.
              </p>
            </div>
            {session.my_review && (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 self-start sm:self-auto">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Review Submitted</span>
              </span>
            )}
          </div>

          {reviewSavedMessage && (
            <div className="p-3.5 bg-emerald-500/10 border border-emerald-500/20 rounded-xl text-emerald-300 text-xs flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>{reviewSavedMessage}</span>
            </div>
          )}

          <form onSubmit={handleSubmitReview} className="space-y-5">
            {/* 5-Star Interactive Rating Selector */}
            <div className="space-y-2">
              <label className="block text-xs font-semibold text-slate-300">
                Overall Session Rating ({isMentor ? "Mentee Engagement" : "Teaching Quality"})
              </label>
              <div className="flex items-center gap-2">
                {[1, 2, 3, 4, 5].map((starVal) => {
                  const isFilled = (hoverRating || rating) >= starVal;
                  return (
                    <button
                      key={starVal}
                      type="button"
                      onMouseEnter={() => setHoverRating(starVal)}
                      onMouseLeave={() => setHoverRating(0)}
                      onClick={() => setRating(starVal)}
                      className="p-1 rounded-lg hover:scale-110 transition-transform cursor-pointer focus:outline-none"
                    >
                      <Star
                        className={`w-8 h-8 transition-colors ${
                          isFilled
                            ? "text-amber-400 fill-amber-400 drop-shadow-[0_0_8px_rgba(251,191,36,0.5)]"
                            : "text-slate-600 hover:text-slate-500"
                        }`}
                      />
                    </button>
                  );
                })}
                <span className="ml-2 text-xs font-bold text-amber-400">
                  {rating === 5 && "5/5 - Outstanding"}
                  {rating === 4 && "4/5 - Very Good"}
                  {rating === 3 && "3/5 - Good"}
                  {rating === 2 && "2/5 - Fair"}
                  {rating === 1 && "1/5 - Poor"}
                </span>
              </div>
            </div>

            {/* Punctuality Rating */}
            <div className="space-y-1.5">
              <label className="block text-xs font-semibold text-slate-300">
                Punctuality & Communication (1 to 5)
              </label>
              <div className="flex items-center gap-1.5">
                {[1, 2, 3, 4, 5].map((num) => (
                  <button
                    key={num}
                    type="button"
                    onClick={() => setPunctuality(num)}
                    className={`px-3 py-1.5 rounded-lg text-xs font-bold transition cursor-pointer ${
                      punctuality === num
                        ? "bg-indigo-600 text-white shadow-sm"
                        : "bg-slate-800 text-slate-400 hover:text-white"
                    }`}
                  >
                    {num} ★
                  </button>
                ))}
              </div>
            </div>

            {/* Comment / Review Notes */}
            <div className="space-y-1.5">
              <label className="block text-xs font-semibold text-slate-300">
                Comments & Constructive Feedback (Optional)
              </label>
              <textarea
                rows={3}
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder={`Tell us what went well or how ${counterpartName || counterpartRole} helped you...`}
                className="w-full px-4 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-white text-xs sm:text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 placeholder-slate-600 resize-none"
              />
            </div>

            <div className="flex items-center justify-between pt-1">
              <p className="text-[11px] text-slate-500">
                Ratings are aggregated into public peer profiles to help the campus community.
              </p>
              <button
                type="submit"
                disabled={submittingReview}
                className="inline-flex items-center gap-2 px-5 py-2.5 bg-amber-500 hover:bg-amber-400 text-slate-950 font-extrabold text-xs rounded-xl shadow-md transition disabled:opacity-50 cursor-pointer"
              >
                {submittingReview ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Saving...</span>
                  </>
                ) : (
                  <>
                    <Star className="w-3.5 h-3.5 fill-slate-950" />
                    <span>{session.my_review ? "Update Review" : "Submit Rating & Review"}</span>
                  </>
                )}
              </button>
            </div>
          </form>

          {/* Show partner's review if they also reviewed */}
          {session.partner_review && (
            <div className="mt-4 pt-4 border-t border-slate-800/80 bg-slate-950/40 rounded-2xl p-4 space-y-1.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-300">
                  {counterpartName}&apos;s Review of You:
                </span>
                <span className="flex items-center gap-1 text-amber-400 font-bold">
                  <Star className="w-3 h-3 fill-amber-400" />
                  {session.partner_review.rating} / 5
                </span>
              </div>
              {session.partner_review.comment && (
                <p className="text-xs text-slate-400 italic">
                  &ldquo;{session.partner_review.comment}&rdquo;
                </p>
              )}
            </div>
          )}
        </div>

        {/* Footer Actions: Sign-off & Dispute */}
        <div className="flex flex-col sm:flex-row items-center justify-between gap-4 pt-4 border-t border-slate-800/80 text-xs text-slate-400">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-indigo-400" />
            <span>Escrow protection active until both participants sign off.</span>
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={() => alert("To report a mentor no-show or session issue, contact campus admin support.")}
              className="inline-flex items-center gap-1.5 text-slate-500 hover:text-rose-400 transition cursor-pointer"
            >
              <Flag className="w-3.5 h-3.5" />
              <span>Report No-Show / Issue</span>
            </button>
          </div>
        </div>
      </main>

      {/* Sign-Off Confirmation Modal */}
      {showSignOffModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-sm animate-in fade-in duration-150">
          <div className="bg-slate-900 border border-slate-800 rounded-3xl max-w-md w-full p-6 sm:p-7 space-y-5 shadow-2xl">
            <div className="flex items-center space-x-3 text-indigo-400">
              <Shield className="w-6 h-6" />
              <h3 className="text-lg font-bold text-white">Confirm Session Completion</h3>
            </div>
            <p className="text-sm text-slate-300 leading-relaxed">
              Confirming sign-off verifies that the Google Meet mentoring session took place. Once both participants sign off, the escrowed credit will be permanently transferred to the mentor.
            </p>
            <div className="bg-slate-950/80 rounded-xl p-3 text-xs text-slate-400 border border-slate-800">
              Note: Sign-off is valid only once the scheduled start time has arrived.
            </div>
            <div className="flex items-center justify-end space-x-3 pt-2">
              <button
                type="button"
                onClick={() => setShowSignOffModal(false)}
                className="px-4 py-2.5 rounded-xl text-xs font-semibold text-slate-400 hover:text-white bg-slate-800 hover:bg-slate-700 transition cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={settling}
                onClick={handleSignOff}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-500 transition disabled:opacity-50 cursor-pointer shadow-md shadow-indigo-600/20"
              >
                {settling ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>Signing Off...</span>
                  </>
                ) : (
                  <>
                    <CheckCircle className="w-4 h-4" />
                    <span>Confirm Sign-Off</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
