"use client";

import { ArrowLeft, KeyRound, Loader2, Lock, LogIn, Mail, ShieldCheck, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { sanitizeNextPath, saveCustomerAuth } from "@/lib/customerAuth";

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = sanitizeNextPath(searchParams.get("next"), "/");
  const registerHref =
    nextPath !== "/" ? `/register?next=${encodeURIComponent(nextPath)}` : "/register";

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (submitting) return;
    setError(null);
    if (!identifier.trim() || !password) {
      setError("Enter your email or phone number and your ROOMZA account password.");
      return;
    }
    setSubmitting(true);
    try {
      const auth = await roomzaApi.customerLogin(identifier.trim(), password);
      saveCustomerAuth(auth);
      router.replace(nextPath);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not sign in right now. Please try again."
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
      <div className="mx-auto max-w-xl px-4 sm:px-6">
        <Link
          href="/"
          className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-navy-600 hover:text-navy-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to ROOMZA
        </Link>

        <div className="mt-6 overflow-hidden rounded-3xl border border-navy-900/10 bg-white shadow-luxury">
          <div className="bg-navy-950 px-6 py-8 text-white sm:px-8">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-gold-400/40 bg-navy-800 text-gold-400">
                <KeyRound className="h-5 w-5" />
              </div>
              <div>
                <p className="font-serif text-2xl font-semibold tracking-wide">ROOMZA</p>
                <p className="text-[10px] uppercase tracking-[0.24em] text-gold-300">Customer account</p>
              </div>
            </div>
            <h1 className="mt-6 font-serif text-3xl font-semibold">Welcome back</h1>
            <p className="mt-2 text-sm leading-relaxed text-white/70">
              Sign in to reserve a suite, continue a payment, or open your private booking vault.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-5 p-6 sm:p-8">
            {error && (
              <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900">
                {error}
              </div>
            )}

            <div>
              <label
                htmlFor="login-identifier"
                className="text-xs font-semibold uppercase tracking-wider text-navy-600"
              >
                Email or phone number
              </label>
              <div className="relative mt-1.5">
                <Mail className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-navy-400" />
                <input
                  id="login-identifier"
                  type="text"
                  required
                  autoComplete="username"
                  value={identifier}
                  onChange={(event) => setIdentifier(event.target.value)}
                  placeholder="you@example.sz or +268 76XX XXXX"
                  className="w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 pl-11 text-sm text-navy-900 focus:border-gold-400 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="text-xs font-semibold uppercase tracking-wider text-navy-600"
              >
                Password
              </label>
              <div className="relative mt-1.5">
                <Lock className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-navy-400" />
                <input
                  id="login-password"
                  type="password"
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="Your account password"
                  className="w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 pl-11 text-sm text-navy-900 focus:border-gold-400 focus:outline-none"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-navy-900 via-navy-800 to-navy-900 px-6 py-3.5 text-xs font-bold uppercase tracking-wider text-gold-300 shadow-luxury transition hover:brightness-110 disabled:opacity-60"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Signing in...
                </>
              ) : (
                <>
                  <LogIn className="h-4 w-4" />
                  Sign in
                </>
              )}
            </button>

            <div className="flex items-start gap-2.5 rounded-2xl bg-alabaster-100 p-3.5 text-[11px] leading-relaxed text-navy-700">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-gold-600" />
              <span>
                Your ROOMZA account links your verified identity to bookings made on the website and
                WhatsApp. Never share your password or MoMo PIN.
              </span>
            </div>

            <p className="text-center text-sm text-navy-600">
              New to ROOMZA?{" "}
              <Link
                href={registerHref}
                className="inline-flex items-center gap-1 font-semibold text-gold-700 hover:text-gold-600"
              >
                <UserPlus className="h-3.5 w-3.5" />
                Create an account
              </Link>
            </p>
          </form>
        </div>
      </div>
    </div>
  );
}

export default function CustomerLoginPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-alabaster-50 text-sm text-navy-600">
          <Loader2 className="mr-2 h-4 w-4 animate-spin text-gold-500" />
          Loading sign in...
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
