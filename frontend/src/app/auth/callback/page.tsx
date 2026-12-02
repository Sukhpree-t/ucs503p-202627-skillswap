"use client";

/**
 * /auth/callback
 * Landing page after Google Sign-In OAuth redirect from the backend.
 * Reads ?token=<jwt>&user=<base64-json> from the URL, stores them,
 * then redirects to /dashboard.
 */

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2, AlertCircle } from "lucide-react";
import { setAuthSession } from "@/lib/api";

function base64urlDecode(str: string): string {
  // Pad to multiple of 4
  const padded = str + "===".slice((str.length + 3) % 4);
  return atob(padded.replace(/-/g, "+").replace(/_/g, "/"));
}

export default function AuthCallbackPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const token = params.get("token");
    const userB64 = params.get("user");
    const err = params.get("error");

    if (err) {
      const messages: Record<string, string> = {
        edu_only: "Only .edu campus email addresses are allowed. Please sign in with your university .edu Google account.",
        invalid_state: "Security check failed. Please try again.",
        token_exchange: "Could not complete Google sign-in. Please try again.",
        userinfo: "Could not fetch your Google profile. Please try again.",
        no_email: "Your Google account has no verified email.",
        suspended: "Your account has been suspended. Contact your campus admin.",
        server: "A server error occurred. Please try again later.",
      };
      setError(messages[err] || "Sign-in failed. Please try again.");
      return;
    }

    if (!token || !userB64) {
      setError("Invalid callback — missing credentials. Please sign in again.");
      return;
    }

    try {
      const userJson = base64urlDecode(userB64);
      const user = JSON.parse(userJson);
      setAuthSession(token, user);
      router.replace("/dashboard");
    } catch {
      setError("Could not read your profile. Please try signing in again.");
    }
  }, [router]);

  if (error) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
        <div className="bg-white rounded-2xl shadow-xl border border-slate-200 p-8 max-w-md w-full text-center">
          <div className="w-12 h-12 rounded-full bg-rose-100 flex items-center justify-center mx-auto mb-4">
            <AlertCircle className="w-6 h-6 text-rose-600" />
          </div>
          <h2 className="text-lg font-bold text-slate-900 mb-2">Sign-in failed</h2>
          <p className="text-slate-600 text-sm mb-6">{error}</p>
          <a
            href="/login"
            className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-indigo-600 text-white text-sm font-semibold hover:bg-indigo-700 transition-colors"
          >
            Back to login
          </a>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center">
      <div className="text-center">
        <Loader2 className="w-8 h-8 animate-spin text-indigo-600 mx-auto mb-3" />
        <p className="text-slate-600 text-sm font-medium">Signing you in with Google…</p>
      </div>
    </div>
  );
}
