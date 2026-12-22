"use client";

import { AlertTriangle, CheckCircle2, Loader2, RefreshCw, Smartphone } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { formatDateTime, formatSZL } from "@/lib/format";
import type { RentalTransaction } from "@/types/roomza";

const PENDING_STATUSES = ["INITIATED", "PENDING"];
const FAILED_STATUSES = ["FAILED", "EXPIRED", "CANCELLED"];

function amountLabel(amount: string, currency: string): string {
  if (currency.toUpperCase() === "SZL") return formatSZL(amount);
  return `${currency} ${amount}`;
}

export function RentalPaymentBox({
  token,
  feeId,
  amount,
  currency,
  description,
  defaultPhone = "",
  onPaid,
  compact = false,
}: {
  token: string;
  feeId: number;
  amount: string;
  currency: string;
  description?: string;
  defaultPhone?: string;
  onPaid?: () => void;
  compact?: boolean;
}) {
  const [phone, setPhone] = useState(defaultPhone);
  const [payment, setPayment] = useState<RentalTransaction | null>(null);
  const [loadingInitial, setLoadingInitial] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const notifiedPaidRef = useRef(false);

  useEffect(() => {
    if (!phone && defaultPhone) setPhone(defaultPhone);
  }, [defaultPhone, phone]);

  const applyPayment = useCallback((tx: RentalTransaction) => {
    setPayment(tx);
    if (tx.status === "SUCCESSFUL" && !notifiedPaidRef.current) {
      notifiedPaidRef.current = true;
      onPaid?.();
    }
  }, [onPaid]);

  const refreshStatus = useCallback(async (idempotent = false) => {
    if (!token) return;
    if (!idempotent) setChecking(true);
    try {
      const res = await roomzaApi.getRentalPaymentStatus({ fee_id: feeId }, token);
      applyPayment(res.payment);
      setError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        return;
      }
      if (!idempotent) {
        setError(err instanceof ApiError ? err.message : "Could not check rental payment status.");
      }
    } finally {
      if (!idempotent) setChecking(false);
    }
  }, [applyPayment, feeId, token]);

  useEffect(() => {
    let active = true;
    setLoadingInitial(true);
    refreshStatus(true).finally(() => {
      if (active) setLoadingInitial(false);
    });
    return () => {
      active = false;
    };
  }, [refreshStatus]);

  const isPending = Boolean(payment && PENDING_STATUSES.includes(payment.status));

  useEffect(() => {
    if (!isPending) return;
    const id = window.setInterval(() => {
      void refreshStatus(true);
    }, 4000);
    return () => window.clearInterval(id);
  }, [isPending, refreshStatus]);

  async function initiate() {
    setError(null);
    if (phone.replace(/\D/g, "").length < 8) {
      setError("Enter a valid MTN MoMo phone number (for example +268 76XX XXXX).");
      return;
    }
    setSubmitting(true);
    try {
      const res = await roomzaApi.initiateRentalMomoPayment(
        { fee_id: feeId, phone: phone.trim() },
        token
      );
      applyPayment(res.payment);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not initiate the rental payment.");
    } finally {
      setSubmitting(false);
    }
  }

  if (loadingInitial) {
    return (
      <div className={`${compact ? "rounded-2xl p-4" : "rounded-3xl p-5"} flex items-center gap-2 border border-navy-900/10 bg-white text-xs text-navy-600`}>
        <Loader2 className="h-3.5 w-3.5 animate-spin text-gold-500" />
        Checking rental fee status...
      </div>
    );
  }

  if (payment?.status === "SUCCESSFUL") {
    return (
      <div className={`${compact ? "rounded-2xl p-4" : "rounded-3xl p-5"} border border-emerald-300 bg-emerald-50 text-emerald-950`}>
        <div className="flex items-start gap-2.5">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
          <div>
            <p className="text-sm font-semibold">Payment verified</p>
            <p className="mt-1 text-xs text-emerald-800">
              {amountLabel(payment.amount, payment.currency)} paid via MTN MoMo · Reference{" "}
              <span className="font-mono">{payment.reference}</span>
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (payment?.status === "REQUIRES_REVIEW") {
    return (
      <div className={`${compact ? "rounded-2xl p-4" : "rounded-3xl p-5"} border border-orange-300 bg-orange-50 text-orange-950`}>
        <div className="flex items-start gap-2.5">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-orange-600" />
          <div>
            <p className="text-sm font-semibold">Payment requires ROOMZA review</p>
            <p className="mt-1 text-xs leading-relaxed text-orange-900">
              {payment.review_reason || "This payment needs a quick administrator check before it is treated as complete."}
            </p>
            <p className="mt-1 font-mono text-[11px]">Reference: {payment.reference}</p>
          </div>
        </div>
      </div>
    );
  }

  if (payment && isPending) {
    return (
      <div className={`${compact ? "rounded-2xl p-4" : "rounded-3xl p-5"} border border-gold-400/50 bg-gradient-to-br from-gold-400/15 via-white to-white space-y-3`}>
        <div className="flex items-start gap-2.5">
          <Loader2 className="mt-0.5 h-5 w-5 shrink-0 animate-spin text-gold-600" />
          <div>
            <p className="text-sm font-semibold text-navy-900">Approve on your MTN MoMo phone</p>
            <p className="mt-1 text-xs leading-relaxed text-navy-700">
              A payment request for {amountLabel(payment.amount, payment.currency)} was sent to{" "}
              <span className="font-mono">{payment.phone}</span>. This fee is NOT marked paid until MTN verification completes.
            </p>
            <p className="mt-1.5 font-mono text-[11px] text-navy-600">Payment ref: {payment.reference}</p>
            {payment.expires_at && (
              <p className="mt-0.5 text-[11px] text-navy-500">Payment request valid until {formatDateTime(payment.expires_at)}</p>
            )}
          </div>
        </div>
        <button
          type="button"
          onClick={() => void refreshStatus()}
          disabled={checking}
          className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 bg-white px-4 py-2 text-xs font-semibold uppercase tracking-wider text-navy-800 hover:border-gold-400 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${checking ? "animate-spin" : ""}`} />
          Check Status Now
        </button>
        {error && <p className="text-[11px] text-rose-700">{error}</p>}
      </div>
    );
  }

  const failed = Boolean(payment && FAILED_STATUSES.includes(payment.status));

  return (
    <div className={`${compact ? "rounded-2xl p-4" : "rounded-3xl p-5"} border border-navy-900/10 bg-white space-y-3`}>
      <div>
        <p className="text-sm font-semibold text-navy-900">
          Pay {amountLabel(amount, currency)} securely
        </p>
        {description && <p className="mt-1 text-xs leading-relaxed text-navy-600">{description}</p>}
        {failed && payment && (
          <p className="mt-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
            Previous payment request was not completed{payment.failure_reason ? `: ${payment.failure_reason}` : "."} You can try again below.
          </p>
        )}
      </div>
      <div className="flex flex-col gap-2.5 sm:flex-row sm:items-end">
        <div className="flex-1">
          <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">
            MTN MoMo phone number
          </label>
          <input
            type="tel"
            value={phone}
            onChange={(event) => setPhone(event.target.value)}
            placeholder="+268 76XX XXXX"
            className="mt-1 w-full rounded-xl border border-navy-900/15 bg-alabaster-50 px-3.5 py-2.5 font-mono text-sm text-navy-900 focus:border-gold-400 focus:outline-none"
          />
        </div>
        <button
          type="button"
          onClick={() => void initiate()}
          disabled={submitting}
          className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 transition hover:bg-navy-800 disabled:opacity-50"
        >
          {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Smartphone className="h-3.5 w-3.5" />}
          {failed || payment ? "Retry MTN MoMo" : "Pay with MTN MoMo"}
        </button>
      </div>
      {error && (
        <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          {error}
        </div>
      )}
      <p className="text-[11px] leading-relaxed text-navy-500">
        ROOMZA never asks for your MoMo PIN. Only an independently verified MTN transaction confirms payment.
      </p>
    </div>
  );
}
