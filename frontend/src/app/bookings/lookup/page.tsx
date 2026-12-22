"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  KeyRound,
  Loader2,
  LogIn,
  RefreshCw,
  Search,
  ShieldCheck,
  Smartphone,
  UserPlus,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { Suspense, useCallback, useEffect, useState } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { AccessPass3D } from "@/components/three/AccessPass3D";
import { ApiError, roomzaApi } from "@/lib/api";
import { useCustomerAuth } from "@/lib/customerAuth";
import { formatSZL } from "@/lib/format";
import type { BookingPublic, PaymentPublic, PaymentTransactionStatus } from "@/types/roomza";

const PAYMENT_PENDING_STATUSES: PaymentTransactionStatus[] = ["INITIATED", "PENDING"];

function LookupContent() {
  const sp = useSearchParams();
  const pathname = usePathname();
  const tokenParam = sp.get("token") || "";
  const nextPath = tokenParam
    ? `${pathname}?token=${encodeURIComponent(tokenParam)}`
    : pathname || "/bookings/lookup";
  const loginHref = `/login?next=${encodeURIComponent(nextPath)}`;
  const registerHref = `/register?next=${encodeURIComponent(nextPath)}`;

  const { customer, accessToken: customerToken, loading: authLoading } = useCustomerAuth();

  const [reference, setReference] = useState("");
  const [booking, setBooking] = useState<BookingPublic | null>(null);
  const [payment, setPayment] = useState<PaymentPublic | null>(null);
  const [noPaymentYet, setNoPaymentYet] = useState(false);
  const [paymentError, setPaymentError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchByToken = useCallback(
    async (token: string) => {
      if (!customerToken) return;
      setLoading(true);
      setError(null);
      try {
        const res = await roomzaApi.lookupBooking({ token }, customerToken);
        setBooking(res);
        setPayment(null);
        setNoPaymentYet(false);
        setPaymentError(null);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Booking not found.");
      } finally {
        setLoading(false);
      }
    },
    [customerToken]
  );

  useEffect(() => {
    if (!customer) {
      setBooking(null);
      setPayment(null);
      setError(null);
    }
  }, [customer]);

  useEffect(() => {
    if (authLoading || !customerToken) return;
    if (tokenParam) {
      fetchByToken(tokenParam);
    }
  }, [tokenParam, customerToken, authLoading, fetchByToken]);

  async function handleManualLookup(e: React.FormEvent) {
    e.preventDefault();
    if (!customerToken || !reference.trim()) return;
    setLoading(true);
    setError(null);
    setPayment(null);
    setNoPaymentYet(false);
    setPaymentError(null);
    try {
      const res = await roomzaApi.lookupBooking(
        { reference: reference.trim().toUpperCase() },
        customerToken
      );
      setBooking(res);
    } catch (err) {
      setBooking(null);
      setError(err instanceof ApiError ? err.message : "No matching reservation found.");
    } finally {
      setLoading(false);
    }
  }

  const bookingToken = booking?.access_token || "";

  const refreshPayment = useCallback(async () => {
    if (!bookingToken || !customerToken) return;
    try {
      const res = await roomzaApi.getPaymentStatus(
        { access_token: bookingToken },
        customerToken
      );
      setPayment(res.payment);
      setBooking(res.booking);
      setPaymentError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setNoPaymentYet(true);
      } else {
        setPaymentError(err instanceof ApiError ? err.message : "Could not check payment status.");
      }
    }
  }, [bookingToken, customerToken]);

  const paymentInFlight = Boolean(payment && PAYMENT_PENDING_STATUSES.includes(payment.status));
  const awaitingInitiation = Boolean(
    booking && booking.status === "HOLD" && booking.payment_status === "PENDING" && !payment
  );
  const shouldPoll =
    Boolean(bookingToken) && Boolean(customerToken) && !noPaymentYet && (paymentInFlight || awaitingInitiation);

  useEffect(() => {
    if (!shouldPoll) return;
    const id = window.setInterval(() => {
      refreshPayment();
    }, 4000);
    return () => window.clearInterval(id);
  }, [shouldPoll, refreshPayment]);

  async function handleRefresh() {
    if (!customerToken) return;
    if (tokenParam) {
      await fetchByToken(tokenParam);
      await refreshPayment();
      return;
    }
    if (!booking) return;
    try {
      const res = await roomzaApi.lookupBooking(
        { token: booking.access_token },
        customerToken
      );
      setBooking(res);
      await refreshPayment();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not refresh booking.");
    }
  }

  const bookingIsHold = booking?.status === "HOLD" || booking?.status === "PENDING";
  const bookingIsConfirmed = booking?.status === "CONFIRMED" || booking?.status === "COMPLETED";
  const paymentIsReview = payment?.status === "LATE_PAYMENT" || payment?.status === "REQUIRES_REVIEW";
  const paymentIsFailed =
    payment?.status === "FAILED" ||
    payment?.status === "EXPIRED" ||
    payment?.status === "CANCELLED" ||
    booking?.status === "EXPIRED";
  const paymentIsRefund = payment?.status === "REFUND_PENDING" || payment?.status === "REFUNDED";
  const propertyHref = booking ? `/properties/${booking.property.slug}` : "/properties";

  return (
    <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
      <div className="mx-auto max-w-4xl px-4 sm:px-6 lg:px-8 space-y-10">
        <div className="text-center max-w-2xl mx-auto">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-navy-900 text-gold-300 shadow-lg">
            <KeyRound className="h-6 w-6" />
          </div>
          <p className="text-xs font-semibold uppercase tracking-[0.28em] text-gold-600">
            ROOMZA Digital Key Vault
          </p>
          <h1 className="mt-2 font-serif text-4xl font-semibold text-navy-900 sm:text-5xl">
            Your Reservation & Access Pass
          </h1>
          <p className="mt-3 text-sm text-navy-700/75 sm:text-base">
            Sign in to your ROOMZA customer account to view your reservations and unlock your
            suite PIN once payment is confirmed.
          </p>
        </div>

        {authLoading ? (
          <div className="py-12 flex items-center justify-center gap-3 text-sm text-navy-700">
            <Loader2 className="h-5 w-5 animate-spin text-gold-500" />
            Checking your ROOMZA account...
          </div>
        ) : !customer ? (
          <div className="mx-auto max-w-xl rounded-3xl border border-gold-400/45 bg-white p-7 text-center shadow-luxury">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-navy-900 text-gold-300">
              <ShieldCheck className="h-6 w-6" />
            </div>
            <h2 className="mt-4 font-serif text-2xl font-semibold text-navy-900">
              Sign in to open your Booking Vault
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-navy-700">
              Reservations and smart-access PINs are private to the verified customer account that
              created them. Sign in to continue, or create an account using the same email or phone
              you used on WhatsApp.
            </p>
            <div className="mt-5 flex flex-wrap justify-center gap-3">
              <Link
                href={loginHref}
                className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 transition hover:bg-navy-800"
              >
                <LogIn className="h-4 w-4" />
                Sign In
              </Link>
              <Link
                href={registerHref}
                className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 bg-white px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-800 transition hover:border-gold-400"
              >
                <UserPlus className="h-4 w-4 text-gold-600" />
                Create Account
              </Link>
            </div>
          </div>
        ) : (
          <>
            {/* Lookup Form */}
            <form
              onSubmit={handleManualLookup}
              className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm grid gap-3 sm:grid-cols-12 items-center"
            >
              <input
                type="text"
                placeholder="Booking Reference (e.g. RMZ-DEMO01)"
                value={reference}
                onChange={(e) => setReference(e.target.value)}
                className="sm:col-span-9 rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm font-mono uppercase text-navy-900 focus:border-gold-400 focus:outline-none"
              />
              <button
                type="submit"
                disabled={loading}
                className="sm:col-span-3 flex items-center justify-center gap-2 rounded-2xl bg-navy-900 px-5 py-3.5 text-xs font-semibold uppercase tracking-wider text-gold-300 transition hover:bg-navy-800 disabled:opacity-50"
              >
                {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                Find Pass
              </button>
            </form>

            {error && (
              <div className="rounded-2xl border border-rose-200 bg-rose-50 p-4 text-center text-sm text-rose-700">
                {error}
              </div>
            )}

            {loading && !booking && (
              <div className="py-12 flex items-center justify-center gap-3 text-navy-700">
                <Loader2 className="h-5 w-5 animate-spin text-gold-500" />
                Retrieving your ROOMZA digital pass...
              </div>
            )}

            {booking && (
          <div className="space-y-4">
            {/* Payment status banner */}
            {(paymentInFlight || awaitingInitiation || (bookingIsHold && booking.payment_status === "UNPAID")) && (
              <div className="rounded-2xl border border-gold-400/50 bg-gradient-to-r from-gold-400/15 via-alabaster-50 to-white p-5 flex flex-col sm:flex-row sm:items-center gap-4">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-navy-900 text-gold-300">
                  {paymentInFlight || awaitingInitiation ? (
                    <Loader2 className="h-5 w-5 animate-spin" />
                  ) : (
                    <Smartphone className="h-5 w-5" />
                  )}
                </div>
                <div className="flex-1">
                  <p className="text-sm font-semibold text-navy-900">
                    {paymentInFlight || awaitingInitiation
                      ? "Waiting for MTN MoMo approval"
                      : "Payment required to confirm your reservation"}
                  </p>
                  <p className="mt-0.5 text-xs leading-relaxed text-navy-700">
                    {paymentInFlight || awaitingInitiation
                      ? "Payment request sent. Please check your MTN MoMo phone and approve the transaction."
                      : `Your suite is temporarily held${booking.hold_expires_at ? ` until ${new Date(booking.hold_expires_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : ""}. Complete payment of ${formatSZL(booking.total_price)} with MTN MoMo to confirm.`}
                  </p>
                </div>
                {!paymentInFlight && !awaitingInitiation && (
                  <Link
                    href={propertyHref}
                    className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 hover:bg-navy-800"
                  >
                    <Smartphone className="h-3.5 w-3.5" />
                    Complete Payment
                  </Link>
                )}
              </div>
            )}

            {payment && payment.status === "SUCCESSFUL" && bookingIsConfirmed && (
              <div className="rounded-2xl border border-emerald-300 bg-emerald-50 p-5 flex items-start gap-3">
                <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold text-emerald-900">
                    Payment successful! Your ROOMZA booking is confirmed.
                  </p>
                  <p className="mt-0.5 text-xs text-emerald-800">
                    {formatSZL(booking.total_price)} paid via MTN MoMo · Payment ref{" "}
                    <span className="font-mono">{payment.reference}</span>
                  </p>
                </div>
              </div>
            )}

            {paymentIsReview && (
              <div className="rounded-2xl border border-orange-300 bg-orange-50 p-5 flex items-start gap-3">
                <AlertTriangle className="h-5 w-5 text-orange-600 shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold text-orange-900">
                    Payment received after your reservation expired
                  </p>
                  <p className="mt-0.5 text-xs leading-relaxed text-orange-800">
                    {payment?.review_reason ||
                      "Your payment succeeded but the suite was no longer available. Our team has flagged this payment for review and will contact you about a refund or alternative suite."}
                  </p>
                  {payment?.reference && (
                    <p className="mt-1 font-mono text-[11px] text-orange-900">Payment ref: {payment.reference}</p>
                  )}
                </div>
              </div>
            )}

            {paymentIsFailed && !paymentIsRefund && paymentIsReview === false && (
              <div className="rounded-2xl border border-rose-300 bg-rose-50 p-5 flex flex-col sm:flex-row sm:items-center gap-4">
                <div className="flex items-start gap-3 flex-1">
                  <XCircle className="h-5 w-5 text-rose-600 shrink-0 mt-0.5" />
                  <div>
                    <p className="text-sm font-semibold text-rose-900">
                      {payment?.status === "EXPIRED" || booking.status === "EXPIRED"
                        ? "Payment request expired"
                        : payment?.status === "FAILED"
                        ? "Payment was not completed"
                        : "This reservation is no longer active"}
                    </p>
                    <p className="mt-0.5 text-xs leading-relaxed text-rose-800">
                      {payment?.failure_reason ||
                        "MTN MoMo did not complete the payment before the reservation hold expired. The suite has been released."}
                    </p>
                  </div>
                </div>
                <Link
                  href={propertyHref}
                  className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 hover:bg-navy-800"
                >
                  Try Again
                </Link>
              </div>
            )}

            {paymentIsRefund && (
              <div className="rounded-2xl border border-navy-900/15 bg-white p-5 flex items-start gap-3">
                <Clock className="h-5 w-5 text-gold-600 shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold text-navy-900">
                    {payment?.status === "REFUNDED" ? "Payment refunded" : "Refund is being processed"}
                  </p>
                  <p className="mt-0.5 text-xs text-navy-700">
                    Your MTN MoMo payment of {payment ? formatSZL(payment.amount) : ""} is being returned to your
                    wallet. {payment?.refund_reason || ""}
                  </p>
                </div>
              </div>
            )}

            {paymentError && (
              <div className="rounded-2xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-800 flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0" />
                {paymentError}
              </div>
            )}

            <AccessPass3D booking={booking} />
            <div className="flex justify-center">
              <button
                type="button"
                onClick={handleRefresh}
                className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 bg-white px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-800 hover:border-gold-400"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Refresh Confirmation Status
              </button>
            </div>
          </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export default function BookingLookupPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-alabaster-50 pt-36 text-center text-sm text-navy-600">
          Loading booking vault...
        </div>
      }
    >
      <LookupContent />
    </Suspense>
  );
}
