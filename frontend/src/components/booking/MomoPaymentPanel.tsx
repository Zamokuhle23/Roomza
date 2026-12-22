"use client";

import {
  AlertCircle,
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Clock,
  KeyRound,
  Loader2,
  Phone,
  RefreshCw,
  ShieldCheck,
  Smartphone,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { roomzaApi } from "@/lib/api";
import { formatDateTime, formatDateTimeRange, formatSZL } from "@/lib/format";
import type { BookingPublic, PaymentPublic, PaymentTransactionStatus } from "@/types/roomza";

const PENDING_STATUSES: PaymentTransactionStatus[] = ["INITIATED", "PENDING"];
const FAILED_STATUSES: PaymentTransactionStatus[] = ["FAILED", "EXPIRED", "CANCELLED", "REFUNDED", "REFUND_FAILED"];
const REVIEW_STATUSES: PaymentTransactionStatus[] = ["LATE_PAYMENT", "REQUIRES_REVIEW"];

function badgeClasses(status: PaymentTransactionStatus): string {
  if (status === "SUCCESSFUL") return "bg-emerald-100 text-emerald-800 border-emerald-300";
  if (PENDING_STATUSES.includes(status)) return "bg-amber-100 text-amber-800 border-amber-300";
  if (REVIEW_STATUSES.includes(status) || status === "REFUND_PENDING") {
    return "bg-orange-100 text-orange-800 border-orange-300";
  }
  return "bg-rose-100 text-rose-800 border-rose-300";
}

function statusLabel(status: PaymentTransactionStatus): string {
  switch (status) {
    case "INITIATED":
      return "Initiating payment";
    case "PENDING":
      return "Awaiting MoMo approval";
    case "SUCCESSFUL":
      return "Payment successful";
    case "FAILED":
      return "Payment failed";
    case "EXPIRED":
      return "Payment expired";
    case "LATE_PAYMENT":
      return "Late payment - review";
    case "REQUIRES_REVIEW":
      return "Requires review";
    case "CANCELLED":
      return "Cancelled";
    case "REFUND_PENDING":
      return "Refund pending";
    case "REFUNDED":
      return "Refunded";
    case "REFUND_FAILED":
      return "Refund failed";
    default:
      return status;
  }
}

function formatRemaining(expiresAt: string | null | undefined, nowMs: number): string | null {
  if (!expiresAt) return null;
  const target = new Date(expiresAt).getTime();
  if (Number.isNaN(target)) return null;
  const diff = Math.max(0, target - nowMs);
  const totalSeconds = Math.floor(diff / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

export function MomoPaymentPanel({
  booking,
  payment,
  accessToken,
  onRetry,
}: {
  booking: BookingPublic;
  payment: PaymentPublic;
  accessToken: string;
  onRetry: () => void;
}) {
  const [currentPayment, setCurrentPayment] = useState<PaymentPublic>(payment);
  const [currentBooking, setCurrentBooking] = useState<BookingPublic>(booking);
  const [checking, setChecking] = useState(false);
  const [pollError, setPollError] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const isPending = PENDING_STATUSES.includes(currentPayment.status);
  const isSuccess =
    currentPayment.status === "SUCCESSFUL" &&
    (currentBooking.status === "CONFIRMED" || currentBooking.status === "COMPLETED");
  const isReview =
    REVIEW_STATUSES.includes(currentPayment.status) ||
    (currentPayment.status === "SUCCESSFUL" && !isSuccess);
  const isFailed =
    !isPending &&
    !isSuccess &&
    !isReview &&
    (FAILED_STATUSES.includes(currentPayment.status) ||
      ["CANCELLED", "EXPIRED"].includes(currentBooking.status));
  const isRefundState = currentPayment.status === "REFUND_PENDING" || currentPayment.status === "REFUNDED" || currentPayment.status === "REFUND_FAILED";

  const refreshStatus = useCallback(async () => {
    setChecking(true);
    try {
      const res = await roomzaApi.getPaymentStatus(
        { access_token: booking.access_token },
        accessToken
      );
      setCurrentPayment(res.payment);
      setCurrentBooking(res.booking);
      setPollError(null);
    } catch (err) {
      setPollError(err instanceof Error ? err.message : "Could not check payment status.");
    } finally {
      setChecking(false);
    }
  }, [booking.access_token, accessToken]);

  useEffect(() => {
    if (!isPending) return;
    const id = window.setInterval(() => {
      refreshStatus();
    }, 4000);
    return () => window.clearInterval(id);
  }, [isPending, refreshStatus]);

  useEffect(() => {
    if (!isPending) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [isPending]);

  const remaining = useMemo(
    () => formatRemaining(currentPayment.expires_at || currentBooking.hold_expires_at, nowMs),
    [currentPayment.expires_at, currentBooking.hold_expires_at, nowMs]
  );

  const durationLabel =
    currentBooking.booking_type === "HOURLY"
      ? `${currentBooking.duration_hours} hour${currentBooking.duration_hours === 1 ? "" : "s"}`
      : `${currentBooking.nights} night${currentBooking.nights === 1 ? "" : "s"}`;

  return (
    <div className="rounded-3xl border border-navy-900/12 bg-white p-6 sm:p-8 shadow-luxury space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-navy-900/10 pb-5">
        <div>
          <p className="inline-flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.24em] text-gold-600">
            <Smartphone className="h-4 w-4" />
            MTN MoMo Checkout
          </p>
          <h2 className="mt-1 font-serif text-2xl sm:text-3xl font-semibold text-navy-900">
            {isSuccess ? "Booking Confirmed" : isPending ? "Awaiting Payment Approval" : "Payment Update"}
          </h2>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-bold uppercase tracking-wider ${badgeClasses(
            currentPayment.status
          )}`}
        >
          {PENDING_STATUSES.includes(currentPayment.status) && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {isSuccess && <CheckCircle2 className="h-3.5 w-3.5" />}
          {isFailed && <XCircle className="h-3.5 w-3.5" />}
          {isReview && <AlertTriangle className="h-3.5 w-3.5" />}
          {statusLabel(currentPayment.status)}
        </span>
      </div>

      {/* Booking Summary */}
      <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-5 space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-gold-600">Your Suite</p>
            <h3 className="mt-1 font-serif text-xl font-semibold text-navy-900">{currentBooking.property.title}</h3>
            <p className="text-xs text-navy-600">
              {currentBooking.property.location.name} · {currentBooking.property.location.region}
            </p>
          </div>
          <div className="text-right shrink-0">
            <p className="text-[11px] uppercase tracking-wider text-navy-500">Total in SZL</p>
            <p className="font-serif text-3xl font-bold text-navy-900">{formatSZL(currentBooking.total_price)}</p>
            <p className="text-[11px] text-navy-500">
              {currentPayment.currency} {currentPayment.amount}
            </p>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 border-t border-navy-900/10 pt-4 text-xs text-navy-700">
          <div className="flex items-start gap-2">
            <Calendar className="h-4 w-4 text-gold-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold text-navy-900">Date & Time</p>
              <p>{formatDateTimeRange(currentBooking.start_datetime, currentBooking.end_datetime)}</p>
            </div>
          </div>
          <div className="flex items-start gap-2">
            <Clock className="h-4 w-4 text-gold-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold text-navy-900">Duration</p>
              <p>
                {durationLabel} · {currentBooking.guests_count} guest
                {currentBooking.guests_count === 1 ? "" : "s"}
              </p>
            </div>
          </div>
          <div className="flex items-start gap-2">
            <Phone className="h-4 w-4 text-gold-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold text-navy-900">MTN MoMo Number</p>
              <p className="font-mono">{currentPayment.phone}</p>
            </div>
          </div>
          <div className="flex items-start gap-2">
            <ShieldCheck className="h-4 w-4 text-gold-600 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold text-navy-900">Booking Reference</p>
              <p className="font-mono">{currentBooking.reference}</p>
            </div>
          </div>
        </div>
      </div>

      {/* Pending */}
      {isPending && (
        <div className="rounded-2xl border border-gold-400/40 bg-gradient-to-br from-gold-400/15 via-alabaster-50 to-white p-6 text-center space-y-4">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-full bg-navy-900 text-gold-300">
            <Loader2 className="h-7 w-7 animate-spin" />
          </div>
          <div>
            <h3 className="font-serif text-2xl font-semibold text-navy-900">Approve on your phone</h3>
            <p className="mt-2 text-sm text-navy-700">
              Payment request sent. Please check your MTN MoMo phone and approve the transaction.
            </p>
            <p className="mt-1 text-xs text-navy-600">
              We are securely checking your payment status automatically. Do not close this page.
            </p>
          </div>
          {remaining && (
            <p className="inline-flex items-center gap-2 rounded-full border border-navy-900/10 bg-white px-4 py-1.5 text-xs font-semibold text-navy-800">
              <Clock className="h-3.5 w-3.5 text-gold-600" />
              Reservation held for{" "}
              <span className="font-mono">{remaining === "0:00" ? "expiring now" : remaining}</span>
            </p>
          )}
          {currentPayment.expires_at && (
            <p className="text-[11px] text-navy-500">Approve before {formatDateTime(currentPayment.expires_at)}</p>
          )}
          <div className="flex flex-wrap justify-center gap-2 pt-1">
            <button
              type="button"
              onClick={refreshStatus}
              disabled={checking}
              className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 bg-white px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-800 hover:border-gold-400 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${checking ? "animate-spin" : ""}`} />
              Check Status Now
            </button>
          </div>
          {pollError && <p className="text-[11px] text-amber-700">{pollError}</p>}
        </div>
      )}

      {/* Success */}
      {isSuccess && (
        <div className="rounded-2xl border border-emerald-300 bg-emerald-50 p-6 space-y-5">
          <div className="flex items-start gap-3">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-emerald-600 text-white">
              <CheckCircle2 className="h-6 w-6" />
            </div>
            <div>
              <h3 className="font-serif text-2xl font-semibold text-emerald-900">
                Payment successful! Your ROOMZA booking is confirmed.
              </h3>
              <p className="mt-1 text-xs text-emerald-800">
                MTN MoMo verified your payment and your suite is now secured.
              </p>
            </div>
          </div>

          <div className="rounded-2xl border border-emerald-300/70 bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-[11px] uppercase tracking-wider text-navy-500">Booking Reference</p>
                <p className="font-mono text-2xl font-bold text-navy-900">{currentBooking.reference}</p>
              </div>
              <div className="text-right">
                <p className="text-[11px] uppercase tracking-wider text-navy-500">Amount Paid</p>
                <p className="font-serif text-2xl font-bold text-navy-900">{formatSZL(currentBooking.total_price)}</p>
              </div>
            </div>

            {currentBooking.access_password ? (
              <div className="rounded-2xl border border-gold-400/45 bg-gradient-to-r from-gold-400/15 via-gold-300/10 to-transparent p-5">
                <div className="flex items-center gap-2 text-gold-700">
                  <KeyRound className="h-5 w-5" />
                  <span className="text-[11px] font-semibold uppercase tracking-[0.22em]">
                    Verified Smart Access PIN
                  </span>
                </div>
                <p className="mt-2 font-mono text-3xl sm:text-4xl font-bold tracking-[0.3em] text-navy-900">
                  {currentBooking.access_password}
                </p>
                {(currentBooking.access_instructions || currentBooking.property.default_access_instructions) && (
                  <p className="mt-3 text-xs leading-relaxed text-navy-800">
                    {currentBooking.access_instructions ||
                      "Proceed to the main smart keypad beside the suite entrance and enter your PIN followed by #."}
                  </p>
                )}
              </div>
            ) : (
              <p className="text-xs text-navy-600">
                Your smart access PIN and entry instructions are ready — open the Booking Vault to view them.
              </p>
            )}

            <div className="flex flex-wrap gap-3">
              <Link
                href={`/bookings/lookup?token=${encodeURIComponent(currentBooking.access_token)}`}
                className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-5 py-3 text-xs font-semibold uppercase tracking-wider text-gold-300 hover:bg-navy-800"
              >
                <KeyRound className="h-4 w-4" />
                Open Booking Vault
              </Link>
              <button
                type="button"
                onClick={onRetry}
                className="inline-flex items-center gap-2 rounded-xl border border-navy-900/15 bg-white px-5 py-3 text-xs font-semibold uppercase tracking-wider text-navy-800 hover:border-gold-400"
              >
                Book Another Suite
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Late / Review */}
      {isReview && (
        <div className="rounded-2xl border border-orange-300 bg-orange-50 p-5 flex items-start gap-3">
          <AlertTriangle className="h-5 w-5 text-orange-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h3 className="font-semibold text-orange-900">
              {currentPayment.status === "SUCCESSFUL"
                ? "Payment received - administrator review required"
                : "Payment received after your reservation expired"}
            </h3>
            <p className="text-xs leading-relaxed text-orange-800">
              {currentPayment.review_reason ||
                "Your payment succeeded after the temporary hold expired. Our team has been notified and will contact you shortly regarding your booking or refund."}
            </p>
            <p className="font-mono text-[11px] text-orange-900">Payment reference: {currentPayment.reference}</p>
            <button
              type="button"
              onClick={onRetry}
              className="mt-2 inline-flex items-center gap-2 rounded-xl border border-orange-400/60 bg-white px-4 py-2 text-xs font-semibold text-orange-900 hover:bg-orange-100"
            >
              Start a New Booking
            </button>
          </div>
        </div>
      )}

      {/* Failed / Expired / Refunded */}
      {isFailed && (
        <div className="rounded-2xl border border-rose-300 bg-rose-50 p-5 flex items-start gap-3">
          <XCircle className="h-5 w-5 text-rose-600 shrink-0 mt-0.5" />
          <div className="space-y-1.5">
            <h3 className="font-semibold text-rose-900">
              {currentPayment.status === "EXPIRED"
                ? "Payment request expired"
                : currentPayment.status === "REFUNDED"
                ? "Payment refunded"
                : currentPayment.status === "REFUND_PENDING"
                ? "Refund is being processed"
                : "Payment was not completed"}
            </h3>
            <p className="text-xs leading-relaxed text-rose-800">
              {currentPayment.status === "EXPIRED"
                ? "The payment window closed before the transaction was approved. Your temporary reservation has been released."
                : currentPayment.status === "REFUNDED" || currentPayment.status === "REFUND_PENDING"
                ? "Your payment has been or is being refunded to your MTN MoMo wallet."
                : currentPayment.failure_reason ||
                  "MTN MoMo rejected or failed to complete the payment. Your temporary reservation has been released."}
            </p>
            <p className="font-mono text-[11px] text-rose-900">Payment reference: {currentPayment.reference}</p>
            {!isRefundState && (
              <button
                type="button"
                onClick={onRetry}
                className="mt-2 inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 hover:bg-navy-800"
              >
                Try Again
              </button>
            )}
          </div>
        </div>
      )}

      {isRefundState && !isFailed && (
        <div className="rounded-2xl border border-navy-900/15 bg-alabaster-50 p-5 text-xs text-navy-800">
          Refund status: <strong>{currentPayment.refund_status || statusLabel(currentPayment.status)}</strong>
          {currentPayment.refund_reason ? ` — ${currentPayment.refund_reason}` : ""}
        </div>
      )}

      {pollError && !isPending && (
        <div className="rounded-2xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-800 flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          {pollError}
        </div>
      )}

      <div className="flex items-start gap-2.5 rounded-2xl bg-alabaster-100 p-3.5 text-[11px] leading-relaxed text-navy-700">
        <ShieldCheck className="h-4 w-4 shrink-0 text-gold-600 mt-0.5" />
        <span>
          ROOMZA never asks for your MoMo PIN. Your booking is confirmed only after MTN independently verifies the
          payment amount, currency and reference.
        </span>
      </div>
    </div>
  );
}
