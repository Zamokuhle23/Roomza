"use client";

import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  FileText,
  Loader2,
  Lock,
  LogIn,
  MessageCircle,
  ShieldCheck,
  Upload,
  UserCheck,
  UserPlus,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { saveCustomerAuth } from "@/lib/customerAuth";
import type { IdentityRegistrationPublic, IdentityStatus } from "@/types/roomza";

const STATUS_COPY: Record<
  Exclude<IdentityStatus, "NOT_STARTED">,
  { title: string; body: string; tone: "green" | "amber" | "blue" | "red" }
> = {
  VERIFIED: {
    title: "Account linked and identity verified",
    body: "Your ROOMZA account is ready. Return to WhatsApp and message us to continue — your pending booking resumes automatically.",
    tone: "green",
  },
  MANUAL_REVIEW: {
    title: "Registration received — awaiting verification review",
    body: "Your documents were submitted securely and are awaiting review by the ROOMZA verification team. This is not yet a completed verification. We will update you on WhatsApp once the review is finished.",
    tone: "amber",
  },
  PENDING: {
    title: "Verification in progress",
    body: "Your documents were submitted securely and verification is in progress. We will update you on WhatsApp once it is complete.",
    tone: "blue",
  },
  FAILED: {
    title: "Verification not completed",
    body: "We could not complete your identity verification with the details provided. Message ROOMZA on WhatsApp and a team member will help you, or ask for a new registration link.",
    tone: "red",
  },
};

function whatsappHref(phone: string): string {
  const digits = (phone || "").replace(/\D/g, "");
  return digits ? `https://wa.me/${digits}` : "";
}

function formatDate(value: string | null | undefined): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export default function IdentityRegistrationPage() {
  const params = useParams<{ token: string }>();
  const token = Array.isArray(params?.token) ? params.token[0] : params?.token || "";

  const [session, setSession] = useState<IdentityRegistrationPublic | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [mode, setMode] = useState<"register" | "login">("register");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [address, setAddress] = useState("");
  const [consent, setConsent] = useState(false);
  const [idDocument, setIdDocument] = useState<File | null>(null);
  const [selfie, setSelfie] = useState<File | null>(null);
  const [loginIdentifier, setLoginIdentifier] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    if (!token) {
      setLoadError("This registration link is missing or invalid.");
      setLoading(false);
      return;
    }
    setLoading(true);
    roomzaApi
      .getIdentityRegistration(token)
      .then((data) => {
        if (!active) return;
        setSession(data);
        setFullName(data.full_name || "");
        setEmail(data.email || "");
        setMode(data.account_exists ? "login" : "register");
        setLoadError(null);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          setLoadError("This registration link is invalid or has expired. Message ROOMZA on WhatsApp and ask for a new link.");
        } else {
          setLoadError(err instanceof Error ? err.message : "Could not load your registration link. Please try again.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    if (submitting || !token) return;
    if (fullName.trim().length < 2) {
      setFormError("Please enter your full legal name.");
      return;
    }
    if (!email.trim()) {
      setFormError("Please enter your email address for your ROOMZA account.");
      return;
    }
    if (password.length < 8) {
      setFormError("Create a password with at least 8 characters.");
      return;
    }
    if (address.trim().length < 5) {
      setFormError("Please enter your full residential address.");
      return;
    }
    if (!idDocument) {
      setFormError("Please attach a clear photo or PDF of your national ID document.");
      return;
    }
    if (!selfie) {
      setFormError("Please attach a live selfie photo.");
      return;
    }
    if (!consent) {
      setFormError("Please tick the consent box so ROOMZA can verify your identity.");
      return;
    }

    const fd = new FormData();
    fd.append("full_name", fullName.trim());
    fd.append("email", email.trim());
    fd.append("password", password);
    fd.append("residential_address", address.trim());
    fd.append("consent", "true");
    fd.append("id_document", idDocument);
    fd.append("selfie", selfie);

    setSubmitting(true);
    try {
      const updated = await roomzaApi.submitIdentityRegistration(token, fd);
      if (updated.access && updated.refresh && updated.customer) {
        saveCustomerAuth({
          access: updated.access,
          refresh: updated.refresh,
          customer: updated.customer,
        });
      }
      setSession(updated);
      setPassword("");
      setIdDocument(null);
      setSelfie(null);
      setConsent(false);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not submit your registration. Please try again.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    if (submitting || !token) return;
    if (!loginIdentifier.trim() || !loginPassword) {
      setFormError("Enter the email or phone number and password for your existing ROOMZA account.");
      return;
    }
    setSubmitting(true);
    try {
      const updated = await roomzaApi.loginIdentityRegistration(
        token,
        loginIdentifier.trim(),
        loginPassword
      );
      if (updated.access && updated.refresh && updated.customer) {
        saveCustomerAuth({
          access: updated.access,
          refresh: updated.refresh,
          customer: updated.customer,
        });
      }
      setSession(updated);
      setLoginPassword("");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setFormError(
        err instanceof ApiError
          ? err.message
          : "Could not link your ROOMZA account right now. Please try again."
      );
    } finally {
      setSubmitting(false);
    }
  }

  const waLink = whatsappHref(session?.business_phone || "");
  const expiresLabel = formatDate(session?.expires_at);
  const statusCopy =
    session && session.status !== "NOT_STARTED" ? STATUS_COPY[session.status] : null;
  const showForm = Boolean(session && !session.expired && !session.submitted && !statusCopy);

  return (
    <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
      <div className="mx-auto max-w-3xl px-4 sm:px-6">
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
                <ShieldCheck className="h-5 w-5" />
              </div>
              <div>
                <p className="font-serif text-2xl font-semibold tracking-wide">ROOMZA</p>
                <p className="text-[10px] uppercase tracking-[0.24em] text-gold-300">Secure guest verification</p>
              </div>
            </div>
            <h1 className="mt-6 font-serif text-3xl font-semibold">Identity verification</h1>
            <p className="mt-2 max-w-xl text-sm leading-relaxed text-white/70">
              Complete this one-time secure check in your browser before confirming your ROOMZA reservation.
            </p>
            {session && (
              <div className="mt-5 flex flex-wrap gap-2 text-[11px] text-white/75">
                <span className="rounded-full border border-white/15 bg-white/5 px-3 py-1">
                  WhatsApp ending {session.whatsapp_number_masked || "••••"}
                </span>
                {showForm && expiresLabel && (
                  <span className="rounded-full border border-white/15 bg-white/5 px-3 py-1">
                    Link expires {expiresLabel}
                  </span>
                )}
              </div>
            )}
          </div>

          <div className="p-6 sm:p-8">
            {loading && (
              <div className="flex items-center justify-center gap-3 py-16 text-sm text-navy-600">
                <Loader2 className="h-5 w-5 animate-spin text-gold-500" />
                Loading your secure link...
              </div>
            )}

            {!loading && loadError && (
              <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-center">
                <XCircle className="mx-auto h-8 w-8 text-rose-600" />
                <h2 className="mt-3 font-serif text-xl font-semibold text-navy-900">Link unavailable</h2>
                <p className="mt-2 text-sm text-navy-700">{loadError}</p>
                <Link
                  href="/"
                  className="mt-5 inline-flex items-center gap-2 rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
                >
                  Return to ROOMZA
                </Link>
              </div>
            )}

            {!loading && !loadError && session?.expired && !statusCopy && (
              <div className="rounded-2xl border border-amber-200 bg-amber-50 p-6 text-center">
                <Clock className="mx-auto h-8 w-8 text-amber-600" />
                <h2 className="mt-3 font-serif text-xl font-semibold text-navy-900">This link has expired</h2>
                <p className="mt-2 text-sm text-navy-700">
                  For your security, verification links are time-limited. Message ROOMZA on WhatsApp and ask for a new link.
                </p>
              </div>
            )}

            {!loading && !loadError && statusCopy && session && (
              <div
                className={`rounded-2xl border p-6 ${
                  statusCopy.tone === "green"
                    ? "border-emerald-200 bg-emerald-50"
                    : statusCopy.tone === "amber"
                      ? "border-amber-200 bg-amber-50"
                      : statusCopy.tone === "blue"
                        ? "border-sky-200 bg-sky-50"
                        : "border-rose-200 bg-rose-50"
                }`}
              >
                <div className="flex items-start gap-4">
                  {statusCopy.tone === "green" ? (
                    <CheckCircle2 className="mt-0.5 h-8 w-8 shrink-0 text-emerald-600" />
                  ) : statusCopy.tone === "red" ? (
                    <XCircle className="mt-0.5 h-8 w-8 shrink-0 text-rose-600" />
                  ) : (
                    <Clock
                      className={`mt-0.5 h-8 w-8 shrink-0 ${
                        statusCopy.tone === "blue" ? "text-sky-600" : "text-amber-600"
                      }`}
                    />
                  )}
                  <div>
                    <h2 className="font-serif text-2xl font-semibold text-navy-900">{statusCopy.title}</h2>
                    <p className="mt-2 text-sm leading-relaxed text-navy-700">{statusCopy.body}</p>
                    {typeof session.result_summary?.message === "string" && session.result_summary.message && (
                      <p className="mt-3 rounded-xl bg-white/70 px-4 py-3 text-xs text-navy-700">
                        {session.result_summary.message}
                      </p>
                    )}
                    {session.status !== "VERIFIED" && (
                      <p className="mt-3 text-xs text-navy-600">
                        No booking is confirmed and no payment is taken on this page.
                      </p>
                    )}
                    <div className="mt-5 flex flex-wrap gap-3">
                      {session.status === "VERIFIED" || session.status === "MANUAL_REVIEW" ? (
                        waLink ? (
                          <a
                            href={waLink}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
                          >
                            <MessageCircle className="h-4 w-4" />
                            Open WhatsApp
                          </a>
                        ) : null
                      ) : null}
                      {session.status === "FAILED" && waLink ? (
                        <a
                          href={waLink}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
                        >
                          <MessageCircle className="h-4 w-4" />
                          Contact ROOMZA on WhatsApp
                        </a>
                      ) : null}
                      <Link
                        href="/"
                        className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 bg-white px-5 py-2.5 text-xs font-semibold text-navy-800 hover:border-gold-400"
                      >
                        Return to ROOMZA
                      </Link>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {showForm && session && (
              <div className="space-y-6">
                <div className="grid grid-cols-2 gap-1.5 rounded-2xl bg-alabaster-100 p-1.5">
                  <button
                    type="button"
                    onClick={() => {
                      setMode("register");
                      setFormError(null);
                    }}
                    className={`inline-flex items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-xs font-semibold uppercase tracking-wider transition ${
                      mode === "register"
                        ? "bg-navy-900 text-gold-300 shadow"
                        : "text-navy-700 hover:bg-white"
                    }`}
                  >
                    <UserPlus className="h-3.5 w-3.5" />
                    Create account
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setMode("login");
                      setFormError(null);
                    }}
                    className={`inline-flex items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-xs font-semibold uppercase tracking-wider transition ${
                      mode === "login"
                        ? "bg-navy-900 text-gold-300 shadow"
                        : "text-navy-700 hover:bg-white"
                    }`}
                  >
                    <LogIn className="h-3.5 w-3.5" />
                    Sign in & link
                  </button>
                </div>

                {formError && (
                  <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900">
                    {formError}
                  </div>
                )}

                {mode === "login" ? (
                  <form onSubmit={handleLogin} className="space-y-5">
                    <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-5 text-sm text-navy-700">
                      <p className="flex items-start gap-2">
                        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-gold-600" />
                        <span>
                          Already registered on the ROOMZA website or another WhatsApp number? Sign in to
                          securely link this WhatsApp number to your existing account. Your identity status
                          and bookings stay with the same account.
                        </span>
                      </p>
                    </div>

                    <div>
                      <label htmlFor="login_identifier" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                        Email or phone number
                      </label>
                      <input
                        id="login_identifier"
                        type="text"
                        required
                        autoComplete="username"
                        value={loginIdentifier}
                        onChange={(e) => setLoginIdentifier(e.target.value)}
                        placeholder="you@example.sz or +268 76XX XXXX"
                        className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-white px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                      />
                    </div>

                    <div>
                      <label htmlFor="login_password" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                        Account password
                      </label>
                      <input
                        id="login_password"
                        type="password"
                        required
                        autoComplete="current-password"
                        value={loginPassword}
                        onChange={(e) => setLoginPassword(e.target.value)}
                        placeholder="Your ROOMZA account password"
                        className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-white px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                      />
                    </div>

                    <button
                      type="submit"
                      disabled={submitting}
                      className="inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-navy-900 via-navy-800 to-navy-900 py-3.5 text-xs font-bold uppercase tracking-wider text-gold-300 shadow-luxury transition hover:brightness-110 disabled:opacity-60"
                    >
                      {submitting ? (
                        <>
                          <Loader2 className="h-4 w-4 animate-spin" />
                          Linking your account...
                        </>
                      ) : (
                        <>
                          <LogIn className="h-4 w-4" />
                          Sign in & link WhatsApp
                        </>
                      )}
                    </button>

                    <p className="text-center text-xs text-navy-500">
                      New to ROOMZA?{" "}
                      <button
                        type="button"
                        onClick={() => {
                          setMode("register");
                          setFormError(null);
                        }}
                        className="font-semibold text-gold-700 underline"
                      >
                        Create an account instead
                      </button>
                    </p>
                  </form>
                ) : (
                  <form onSubmit={handleSubmit} className="space-y-6">
                    <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-5 text-sm text-navy-700">
                      <p className="flex items-start gap-2">
                        <Lock className="mt-0.5 h-4 w-4 shrink-0 text-gold-600" />
                        <span>
                          ROOMZA needs to verify your identity once before your first booking. Your residential address is
                          encrypted, your documents are stored privately and are automatically deleted after{" "}
                          <strong>{session.retention_days} days</strong>. This page never asks for payment.
                        </span>
                      </p>
                    </div>

                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="sm:col-span-1">
                        <label htmlFor="full_name" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                          Full legal name
                        </label>
                        <input
                          id="full_name"
                          type="text"
                          required
                          autoComplete="name"
                          value={fullName}
                          onChange={(e) => setFullName(e.target.value)}
                          placeholder="As shown on your national ID"
                          className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-white px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                        />
                      </div>
                      <div className="sm:col-span-1">
                        <label htmlFor="email" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                          Email
                        </label>
                        <input
                          id="email"
                          type="email"
                          required
                          autoComplete="email"
                          value={email}
                          onChange={(e) => setEmail(e.target.value)}
                          placeholder="you@example.sz"
                          className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-white px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label htmlFor="account_password" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                          Create account password
                        </label>
                        <input
                          id="account_password"
                          type="password"
                          required
                          minLength={8}
                          autoComplete="new-password"
                          value={password}
                          onChange={(e) => setPassword(e.target.value)}
                          placeholder="At least 8 characters"
                          className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-white px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label htmlFor="address" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                          Residential address
                        </label>
                        <textarea
                          id="address"
                          required
                          rows={3}
                          autoComplete="street-address"
                          value={address}
                          onChange={(e) => setAddress(e.target.value)}
                          placeholder="House/street, area, town/city, Eswatini"
                          className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-white px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                        />
                        <p className="mt-1.5 text-xs text-navy-500">
                          Stored encrypted and only shown to authorised ROOMZA verification administrators.
                        </p>
                      </div>
                    </div>

                    <div className="grid gap-4 sm:grid-cols-2">
                      <label className="block cursor-pointer rounded-2xl border border-dashed border-navy-900/20 bg-alabaster-50 p-5 transition hover:border-gold-400">
                        <span className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-navy-700">
                          <FileText className="h-4 w-4 text-gold-600" />
                          National ID document
                        </span>
                        <span className="mt-2 block text-xs text-navy-600">
                          Clear photo of your national ID (front) or passport page. JPG, PNG, WEBP or PDF.
                        </span>
                        <span className="mt-3 flex items-center gap-2 rounded-xl border border-navy-900/15 bg-white px-3 py-2.5 text-xs text-navy-700">
                          <Upload className="h-3.5 w-3.5 shrink-0 text-navy-500" />
                          <span className="truncate">{idDocument ? idDocument.name : "Choose file"}</span>
                        </span>
                        <input
                          type="file"
                          accept="image/jpeg,image/png,image/webp,application/pdf"
                          className="sr-only"
                          onChange={(e) => setIdDocument(e.target.files?.[0] || null)}
                        />
                      </label>

                      <label className="block cursor-pointer rounded-2xl border border-dashed border-navy-900/20 bg-alabaster-50 p-5 transition hover:border-gold-400">
                        <span className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-navy-700">
                          <UserCheck className="h-4 w-4 text-gold-600" />
                          Live selfie
                        </span>
                        <span className="mt-2 block text-xs text-navy-600">
                          A recent photo of your face. Do not upload a photo of your ID or a screenshot.
                        </span>
                        <span className="mt-3 flex items-center gap-2 rounded-xl border border-navy-900/15 bg-white px-3 py-2.5 text-xs text-navy-700">
                          <Upload className="h-3.5 w-3.5 shrink-0 text-navy-500" />
                          <span className="truncate">{selfie ? selfie.name : "Choose photo"}</span>
                        </span>
                        <input
                          type="file"
                          accept="image/jpeg,image/png,image/webp"
                          capture="user"
                          className="sr-only"
                          onChange={(e) => setSelfie(e.target.files?.[0] || null)}
                        />
                      </label>
                    </div>

                    <label className="flex items-start gap-3 rounded-2xl border border-navy-900/10 bg-white p-4 text-sm text-navy-700">
                      <input
                        type="checkbox"
                        checked={consent}
                        onChange={(e) => setConsent(e.target.checked)}
                        className="mt-1 h-4 w-4 rounded border-navy-300 text-navy-900 focus:ring-gold-400"
                      />
                      <span>
                        I consent to ROOMZA processing my identity information and documents to verify my identity for
                        accommodation bookings, in line with the ROOMZA privacy policy and the Eswatini Data Protection Act,
                        2022. Consent version: <strong>{session.consent_version}</strong>.
                      </span>
                    </label>

                    <button
                      type="submit"
                      disabled={submitting}
                      className="inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-gold-400 to-gold-500 py-3.5 text-xs font-bold uppercase tracking-wider text-navy-950 shadow-goldGlow transition hover:brightness-110 disabled:opacity-60"
                    >
                      {submitting ? (
                        <>
                          <Loader2 className="h-4 w-4 animate-spin" />
                          Submitting securely...
                        </>
                      ) : (
                        <>
                          <ShieldCheck className="h-4 w-4" />
                          Create account & submit verification
                        </>
                      )}
                    </button>

                    <p className="text-center text-xs text-navy-500">
                      After submitting, return to WhatsApp and message ROOMZA. Submitting this form does not confirm a
                      booking or take any payment.
                    </p>
                  </form>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="mt-6 flex flex-wrap items-center justify-center gap-4 text-[11px] text-navy-500">
          <span className="inline-flex items-center gap-1.5">
            <Lock className="h-3.5 w-3.5" />
            Encrypted private storage
          </span>
          <span className="inline-flex items-center gap-1.5">
            <ShieldCheck className="h-3.5 w-3.5" />
            Official ROOMZA verification
          </span>
          <span className="inline-flex items-center gap-1.5">
            <MessageCircle className="h-3.5 w-3.5" />
            Support via WhatsApp
          </span>
        </div>
      </div>
    </div>
  );
}
