"use client";

import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  FileText,
  Loader2,
  Lock,
  LogIn,
  ShieldCheck,
  Upload,
  UserCheck,
  UserPlus,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { sanitizeNextPath, saveCustomerAuth } from "@/lib/customerAuth";
import type { CustomerRegisterResponse } from "@/types/roomza";

function statusCopy(registration: CustomerRegisterResponse["registration"]) {
  switch (registration.status) {
    case "VERIFIED":
      return {
        title: "Account created and identity verified",
        body: "Your ROOMZA account is ready. You can now reserve a suite and pay securely with MTN MoMo.",
        tone: "green" as const,
      };
    case "FAILED":
      return {
        title: "Identity verification not completed",
        body: "Your account was created, but we could not verify the details provided. Contact ROOMZA support on WhatsApp for help.",
        tone: "red" as const,
      };
    case "PENDING":
      return {
        title: "Account created — verification in progress",
        body: "Your documents were submitted securely. We will update you on WhatsApp once identity verification is complete.",
        tone: "blue" as const,
      };
    default:
      return {
        title: "Account created — awaiting verification review",
        body: "Your documents were submitted securely and are awaiting review. Booking stays locked until verification is complete.",
        tone: "amber" as const,
      };
  }
}

function RegisterForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = sanitizeNextPath(searchParams.get("next"), "/");
  const loginHref = nextPath !== "/" ? `/login?next=${encodeURIComponent(nextPath)}` : "/login";

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [whatsappNumber, setWhatsappNumber] = useState("");
  const [password, setPassword] = useState("");
  const [address, setAddress] = useState("");
  const [consent, setConsent] = useState(false);
  const [idDocument, setIdDocument] = useState<File | null>(null);
  const [selfie, setSelfie] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [accountExists, setAccountExists] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<CustomerRegisterResponse | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (submitting) return;
    setError(null);
    setAccountExists(false);
    if (fullName.trim().length < 2) {
      setError("Please enter your full legal name.");
      return;
    }
    if (!email.trim()) {
      setError("Please enter your email address.");
      return;
    }
    if (whatsappNumber.replace(/\D/g, "").length < 8) {
      setError("Please enter a valid WhatsApp number, for example +268 76XX XXXX.");
      return;
    }
    if (password.length < 8) {
      setError("Create a password with at least 8 characters.");
      return;
    }
    if (address.trim().length < 5) {
      setError("Please enter your full residential address.");
      return;
    }
    if (!idDocument) {
      setError("Please attach a clear photo or PDF of your national ID document.");
      return;
    }
    if (!selfie) {
      setError("Please attach a live selfie photo.");
      return;
    }
    if (!consent) {
      setError("Please tick the consent box so ROOMZA can verify your identity.");
      return;
    }

    const formData = new FormData();
    formData.append("full_name", fullName.trim());
    formData.append("email", email.trim());
    formData.append("whatsapp_number", whatsappNumber.trim());
    formData.append("password", password);
    formData.append("residential_address", address.trim());
    formData.append("consent", "true");
    formData.append("id_document", idDocument);
    formData.append("selfie", selfie);

    setSubmitting(true);
    try {
      const response = await roomzaApi.customerRegister(formData);
      saveCustomerAuth({
        access: response.access,
        refresh: response.refresh,
        customer: response.customer,
      });
      if (response.customer.can_book && nextPath !== "/") {
        router.replace(nextPath);
        return;
      }
      setResult(response);
      setPassword("");
      setIdDocument(null);
      setSelfie(null);
      setConsent(false);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      if (err instanceof ApiError) {
        setAccountExists(err.code === "account_exists" || err.status === 409);
        setError(err.message);
      } else {
        setError("Could not create your account right now. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  if (result) {
    const copy = statusCopy(result.registration);
    return (
      <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
        <div className="mx-auto max-w-2xl px-4 sm:px-6">
          <Link
            href="/"
            className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-navy-600 hover:text-navy-900"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to ROOMZA
          </Link>

          <div
            className={`mt-6 rounded-3xl border p-7 shadow-luxury ${
              copy.tone === "green"
                ? "border-emerald-200 bg-emerald-50"
                : copy.tone === "red"
                  ? "border-rose-200 bg-rose-50"
                  : copy.tone === "blue"
                    ? "border-sky-200 bg-sky-50"
                    : "border-amber-200 bg-amber-50"
            }`}
          >
            <div className="flex items-start gap-4">
              {copy.tone === "green" ? (
                <CheckCircle2 className="mt-0.5 h-8 w-8 shrink-0 text-emerald-600" />
              ) : copy.tone === "red" ? (
                <XCircle className="mt-0.5 h-8 w-8 shrink-0 text-rose-600" />
              ) : (
                <Clock
                  className={`mt-0.5 h-8 w-8 shrink-0 ${
                    copy.tone === "blue" ? "text-sky-600" : "text-amber-600"
                  }`}
                />
              )}
              <div>
                <h1 className="font-serif text-3xl font-semibold text-navy-900">{copy.title}</h1>
                <p className="mt-2 text-sm leading-relaxed text-navy-700">{copy.body}</p>
                <p className="mt-3 rounded-xl bg-white/70 px-4 py-3 text-xs text-navy-700">
                  Signed in as <strong>{result.customer.email}</strong> · Identity status:{" "}
                  <strong>{result.registration.status.replace("_", " ")}</strong>
                </p>
                <div className="mt-5 flex flex-wrap gap-3">
                  <Link
                    href="/properties"
                    className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 hover:bg-navy-800"
                  >
                    Explore Suites
                  </Link>
                  <Link
                    href="/bookings/lookup"
                    className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 bg-white px-5 py-2.5 text-xs font-semibold text-navy-800 hover:border-gold-400"
                  >
                    Open Booking Vault
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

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
                <UserPlus className="h-5 w-5" />
              </div>
              <div>
                <p className="font-serif text-2xl font-semibold tracking-wide">ROOMZA</p>
                <p className="text-[10px] uppercase tracking-[0.24em] text-gold-300">Customer registration</p>
              </div>
            </div>
            <h1 className="mt-6 font-serif text-3xl font-semibold">Create your ROOMZA account</h1>
            <p className="mt-2 max-w-xl text-sm leading-relaxed text-white/70">
              One account works across the website and WhatsApp. Identity verification is required once
              before your first booking.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-6 p-6 sm:p-8">
            <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-5 text-sm text-navy-700">
              <p className="flex items-start gap-2">
                <Lock className="mt-0.5 h-4 w-4 shrink-0 text-gold-600" />
                <span>
                  Your residential address is encrypted, your documents are stored privately and are
                  automatically deleted after 30 days. This page never asks for payment.
                </span>
              </p>
            </div>

            {error && (
              <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900">
                <p>{error}</p>
                {accountExists && (
                  <Link
                    href={loginHref}
                    className="mt-2 inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-rose-900 underline"
                  >
                    <LogIn className="h-3.5 w-3.5" />
                    Sign in to your existing account
                  </Link>
                )}
              </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="full_name" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                  Full legal name
                </label>
                <input
                  id="full_name"
                  type="text"
                  required
                  autoComplete="name"
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  placeholder="As shown on your national ID"
                  className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="email" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                  Email
                </label>
                <input
                  id="email"
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@example.sz"
                  className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="whatsapp" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                  WhatsApp number
                </label>
                <input
                  id="whatsapp"
                  type="tel"
                  required
                  autoComplete="tel"
                  value={whatsappNumber}
                  onChange={(event) => setWhatsappNumber(event.target.value)}
                  placeholder="+268 76XX XXXX"
                  className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="password" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                  Account password
                </label>
                <input
                  id="password"
                  type="password"
                  required
                  minLength={8}
                  autoComplete="new-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="At least 8 characters"
                  className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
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
                  onChange={(event) => setAddress(event.target.value)}
                  placeholder="House/street, area, town/city, Eswatini"
                  className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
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
                  onChange={(event) => setIdDocument(event.target.files?.[0] || null)}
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
                  onChange={(event) => setSelfie(event.target.files?.[0] || null)}
                />
              </label>
            </div>

            <label className="flex items-start gap-3 rounded-2xl border border-navy-900/10 bg-white p-4 text-sm text-navy-700">
              <input
                type="checkbox"
                checked={consent}
                onChange={(event) => setConsent(event.target.checked)}
                className="mt-1 h-4 w-4 rounded border-navy-300 text-navy-900 focus:ring-gold-400"
              />
              <span>
                I consent to ROOMZA processing my identity information and documents to verify my identity
                for accommodation bookings, in line with the ROOMZA privacy policy and the Eswatini Data
                Protection Act, 2022.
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
                  Creating your secure account...
                </>
              ) : (
                <>
                  <ShieldCheck className="h-4 w-4" />
                  Create account & submit verification
                </>
              )}
            </button>

            <p className="text-center text-sm text-navy-600">
              Already have a ROOMZA account?{" "}
              <Link href={loginHref} className="font-semibold text-gold-700 hover:text-gold-600">
                Sign in
              </Link>
            </p>
          </form>
        </div>
      </div>
    </div>
  );
}

export default function CustomerRegisterPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-alabaster-50 text-sm text-navy-600">
          <Loader2 className="mr-2 h-4 w-4 animate-spin text-gold-500" />
          Loading registration...
        </div>
      }
    >
      <RegisterForm />
    </Suspense>
  );
}
