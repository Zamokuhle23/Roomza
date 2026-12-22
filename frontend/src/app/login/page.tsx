"use client";

import { ArrowLeft, KeyRound, Loader2, Lock, LogIn, Mail, MailCheck, ShieldCheck, UserPlus } from "lucide-react";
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

  const [mode, setMode] = useState<"password" | "email">("password");
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [codeSent, setCodeSent] = useState(false);
  const [info, setInfo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [sendingCode, setSendingCode] = useState(false);
  const [verifyingCode, setVerifyingCode] = useState(false);

  function switchMode(nextMode: "password" | "email") {
    setMode(nextMode);
    setError(null);
    setInfo(null);
  }

  async function handlePasswordSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (submitting) return;
    setError(null);
    setInfo(null);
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

  async function handleRequestCode() {
    if (sendingCode) return;
    const cleanEmail = email.trim();
    setError(null);
    setInfo(null);
    if (!cleanEmail || !cleanEmail.includes("@")) {
      setError("Enter the email address linked to your ROOMZA account.");
      return;
    }
    setSendingCode(true);
    try {
      const response = await roomzaApi.customerRequestEmailCode(cleanEmail);
      setCodeSent(true);
      setCode("");
      setInfo(response.detail);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not send a sign-in code right now. Please try again."
      );
    } finally {
      setSendingCode(false);
    }
  }

  async function handleEmailCodeSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (verifyingCode) return;
    const cleanEmail = email.trim();
    const cleanCode = code.replace(/\s/g, "").trim();
    setError(null);
    if (!cleanEmail || !cleanEmail.includes("@")) {
      setError("Enter the email address linked to your ROOMZA account.");
      return;
    }
    if (!codeSent) {
      setError("Request a sign-in code for your email first.");
      return;
    }
    if (!/^\d{6}$/.test(cleanCode)) {
      setError("Enter the 6-digit code from your ROOMZA email.");
      return;
    }
    setVerifyingCode(true);
    try {
      const auth = await roomzaApi.customerVerifyEmailCode(cleanEmail, cleanCode);
      saveCustomerAuth(auth);
      router.replace(nextPath);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not verify that code right now. Please try again."
      );
    } finally {
      setVerifyingCode(false);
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

          <div className="border-b border-navy-900/10 px-6 pt-5 sm:px-8">
            <div className="grid grid-cols-2 gap-2 rounded-2xl bg-alabaster-100 p-1.5" role="tablist" aria-label="Sign in method">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "password"}
                onClick={() => switchMode("password")}
                className={`rounded-xl px-3 py-2 text-xs font-bold uppercase tracking-wider transition ${
                  mode === "password" ? "bg-navy-900 text-gold-300 shadow-sm" : "text-navy-600 hover:text-navy-900"
                }`}
              >
                Password
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "email"}
                onClick={() => switchMode("email")}
                className={`inline-flex items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-bold uppercase tracking-wider transition ${
                  mode === "email" ? "bg-navy-900 text-gold-300 shadow-sm" : "text-navy-600 hover:text-navy-900"
                }`}
              >
                <MailCheck className="h-3.5 w-3.5" />
                Email code
              </button>
            </div>
          </div>

          <form
            onSubmit={mode === "password" ? handlePasswordSubmit : handleEmailCodeSubmit}
            className="space-y-5 p-6 sm:p-8"
          >
            {error && (
              <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900">
                {error}
              </div>
            )}
            {info && !error && (
              <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
                {info}
              </div>
            )}

            {mode === "password" ? (
              <>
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
              </>
            ) : (
              <>
                <div>
                  <label
                    htmlFor="login-email"
                    className="text-xs font-semibold uppercase tracking-wider text-navy-600"
                  >
                    Email address
                  </label>
                  <div className="relative mt-1.5">
                    <Mail className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-navy-400" />
                    <input
                      id="login-email"
                      type="email"
                      required
                      autoComplete="email"
                      value={email}
                      onChange={(event) => {
                        setEmail(event.target.value);
                        if (codeSent) {
                          setCodeSent(false);
                          setCode("");
                          setInfo(null);
                        }
                      }}
                      placeholder="you@example.sz"
                      className="w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 pl-11 text-sm text-navy-900 focus:border-gold-400 focus:outline-none"
                    />
                  </div>
                </div>

                <button
                  type="button"
                  onClick={() => void handleRequestCode()}
                  disabled={sendingCode}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-2xl border border-navy-900/15 bg-white px-6 py-3.5 text-xs font-bold uppercase tracking-wider text-navy-800 transition hover:border-gold-400 disabled:opacity-60"
                >
                  {sendingCode ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Sending code...
                    </>
                  ) : (
                    <>
                      <Mail className="h-4 w-4" />
                      {codeSent ? "Resend verification code" : "Send verification code"}
                    </>
                  )}
                </button>

                {codeSent && (
                  <div>
                    <label
                      htmlFor="login-code"
                      className="text-xs font-semibold uppercase tracking-wider text-navy-600"
                    >
                      6-digit verification code
                    </label>
                    <div className="relative mt-1.5">
                      <ShieldCheck className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-navy-400" />
                      <input
                        id="login-code"
                        type="text"
                        inputMode="numeric"
                        pattern="[0-9]*"
                        maxLength={6}
                        required
                        autoComplete="one-time-code"
                        value={code}
                        onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))}
                        placeholder="Enter the code from your email"
                        className="w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 pl-11 font-mono text-lg tracking-[0.35em] text-navy-900 focus:border-gold-400 focus:outline-none"
                      />
                    </div>
                    <p className="mt-1.5 text-[11px] text-navy-500">
                      Check your inbox and spam folder. The code expires in 10 minutes and can be used once.
                    </p>
                  </div>
                )}

                <button
                  type="submit"
                  disabled={verifyingCode || !codeSent}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-navy-900 via-navy-800 to-navy-900 px-6 py-3.5 text-xs font-bold uppercase tracking-wider text-gold-300 shadow-luxury transition hover:brightness-110 disabled:opacity-60"
                >
                  {verifyingCode ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Verifying...
                    </>
                  ) : (
                    <>
                      <LogIn className="h-4 w-4" />
                      Verify &amp; sign in
                    </>
                  )}
                </button>
              </>
            )}

            <div className="flex items-start gap-2.5 rounded-2xl bg-alabaster-100 p-3.5 text-[11px] leading-relaxed text-navy-700">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-gold-600" />
              <span>
                Your ROOMZA account links your verified identity to bookings made on the website and
                WhatsApp. Never share your password, email code or MoMo PIN.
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
