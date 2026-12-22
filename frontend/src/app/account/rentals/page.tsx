"use client";

import {
  AlertTriangle,
  Building2,
  CalendarDays,
  CheckCircle2,
  Clock,
  FileText,
  KeyRound,
  Loader2,
  LogIn,
  RefreshCw,
  Smartphone,
  UserPlus,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { useCustomerAuth } from "@/lib/customerAuth";
import { formatDateTime, formatSZL } from "@/lib/format";
import { RentalPaymentBox } from "@/components/rentals/RentalPaymentBox";
import type {
  RentalApplication,
  RentalDispute,
  RentalRefund,
  RentalViewingRequest,
} from "@/types/roomza";

type AccountTab = "viewings" | "applications" | "refunds";

const STATUS_TONES: Record<string, string> = {
  AWAITING_LANDLORD_CONFIRMATION: "border-amber-300 bg-amber-50 text-amber-950",
  LANDLORD_CONFIRMED_AWAITING_PAYMENT: "border-gold-400/60 bg-gold-400/15 text-navy-950",
  LANDLORD_DECLINED: "border-rose-300 bg-rose-50 text-rose-950",
  LANDLORD_CONTACT_REQUESTED: "border-amber-300 bg-amber-50 text-amber-950",
  EXPIRED_NO_RESPONSE: "border-rose-300 bg-rose-50 text-rose-950",
  VIEWING_RESERVED: "border-emerald-300 bg-emerald-50 text-emerald-950",
  VIEWING_COMPLETED: "border-emerald-300 bg-emerald-50 text-emerald-950",
  TENANT_INTERESTED: "border-emerald-300 bg-emerald-50 text-emerald-950",
  TENANT_NOT_INTERESTED: "border-slate-300 bg-slate-50 text-slate-800",
  RENTAL_APPLICATION_SUBMITTED: "border-sky-300 bg-sky-50 text-sky-950",
  RENTAL_AGREEMENT_PENDING: "border-sky-300 bg-sky-50 text-sky-950",
  RENTAL_SUCCESSFUL: "border-emerald-300 bg-emerald-50 text-emerald-950",
  CANCELLED: "border-slate-300 bg-slate-50 text-slate-800",
  RENTAL_CANCELLED: "border-slate-300 bg-slate-50 text-slate-800",
  DISPUTED: "border-orange-300 bg-orange-50 text-orange-950",
};

function statusTone(status: string): string {
  return STATUS_TONES[status] || "border-navy-900/10 bg-alabaster-50 text-navy-900";
}

function money(amount: string, currency: string): string {
  return currency.toUpperCase() === "SZL" ? formatSZL(amount) : `${currency} ${amount}`;
}

export default function MyRentalsPage() {
  const { customer, accessToken, loading: authLoading } = useCustomerAuth();
  const [tab, setTab] = useState<AccountTab>("viewings");
  const [viewings, setViewings] = useState<RentalViewingRequest[]>([]);
  const [applications, setApplications] = useState<RentalApplication[]>([]);
  const [refunds, setRefunds] = useState<RentalRefund[]>([]);
  const [disputes, setDisputes] = useState<RentalDispute[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [refundFeeId, setRefundFeeId] = useState<number | null>(null);
  const [refundReason, setRefundReason] = useState("");
  const [applyReference, setApplyReference] = useState<string | null>(null);
  const [applyMessage, setApplyMessage] = useState("");
  const [applyMoveIn, setApplyMoveIn] = useState("");

  const loadData = useCallback(async () => {
    if (!accessToken) return;
    setLoading(true);
    setError(null);
    try {
      const [viewingRows, applicationRows, refundRows, disputeRows] = await Promise.all([
        roomzaApi.getMyRentalViewings(accessToken),
        roomzaApi.getMyRentalApplications(accessToken),
        roomzaApi.getMyRentalRefunds(accessToken),
        roomzaApi.getMyRentalDisputes(accessToken),
      ]);
      setViewings(viewingRows);
      setApplications(applicationRows);
      setRefunds(refundRows);
      setDisputes(disputeRows);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load your rental activity.");
    } finally {
      setLoading(false);
    }
  }, [accessToken]);

  useEffect(() => {
    if (authLoading) return;
    if (!accessToken) {
      setLoading(false);
      return;
    }
    void loadData();
  }, [authLoading, accessToken, loadData]);

  const onPaymentRefresh = useCallback(() => {
    void loadData();
  }, [loadData]);

  async function runAction(key: string, action: () => Promise<unknown>) {
    setBusyKey(key);
    setActionError(null);
    try {
      await action();
      await loadData();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "That action could not be completed.");
    } finally {
      setBusyKey(null);
    }
  }

  async function sendFeedback(viewing: RentalViewingRequest, feedback: "INTERESTED" | "NOT_INTERESTED" | "MORE_INFO") {
    if (!accessToken) return;
    await runAction(`feedback-${viewing.reference}-${feedback}`, () =>
      roomzaApi.submitRentalFeedback(viewing.reference, accessToken, feedback, "")
    );
  }

  async function submitApplication(viewing: RentalViewingRequest) {
    if (!accessToken) return;
    await runAction(`apply-${viewing.reference}`, async () => {
      await roomzaApi.createRentalApplication(
        {
          viewing_reference: viewing.reference,
          message: applyMessage.trim(),
          move_in_date: applyMoveIn || null,
        },
        accessToken
      );
      setApplyReference(null);
      setApplyMessage("");
      setApplyMoveIn("");
      setTab("applications");
    });
  }

  async function requestRefund(feeId: number) {
    if (!accessToken) return;
    if (refundReason.trim().length < 5) {
      setActionError("Please describe why you are requesting the refund.");
      return;
    }
    await runAction(`refund-${feeId}`, async () => {
      await roomzaApi.createRentalRefundRequest({ fee_id: feeId, reason: refundReason.trim() }, accessToken);
      setRefundFeeId(null);
      setRefundReason("");
      setTab("refunds");
    });
  }

  async function reportViewingIssue(viewing: RentalViewingRequest) {
    if (!accessToken) return;
    const description = window.prompt("Describe the property availability or viewing issue for ROOMZA review.");
    if (!description || description.trim().length < 10) return;
    await runAction(`dispute-viewing-${viewing.id}`, () =>
      roomzaApi.createRentalDispute(
        {
          viewing_request_id: viewing.id,
          category: "PROPERTY_UNAVAILABLE",
          description: description.trim(),
        },
        accessToken
      )
    );
  }

  async function reportApplicationIssue(application: RentalApplication) {
    if (!accessToken) return;
    const description = window.prompt("Describe the rental or finder's fee issue for ROOMZA dispute review.");
    if (!description || description.trim().length < 10) return;
    await runAction(`dispute-application-${application.id}`, () =>
      roomzaApi.createRentalDispute(
        {
          rental_application_id: application.id,
          category: "FINDER_FEE",
          description: description.trim(),
        },
        accessToken
      )
    );
  }

  async function cancelViewing(viewing: RentalViewingRequest) {
    if (!accessToken) return;
    const reason = window.prompt("Tell ROOMZA why you are cancelling this viewing request.", "Plans changed");
    if (reason === null) return;
    await runAction(`cancel-viewing-${viewing.reference}`, () =>
      roomzaApi.cancelRentalViewing(viewing.reference, accessToken, reason)
    );
  }

  if (authLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-alabaster-50 text-sm text-navy-700">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-gold-500" />
        Checking your ROOMZA account...
      </div>
    );
  }

  if (!customer) {
    return (
      <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
        <div className="mx-auto max-w-xl px-4">
          <div className="rounded-3xl border border-gold-400/45 bg-white p-8 text-center shadow-luxury">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-navy-900 text-gold-300">
              <KeyRound className="h-6 w-6" />
            </div>
            <h1 className="mt-4 font-serif text-3xl font-semibold text-navy-900">Sign in to view your rentals</h1>
            <p className="mt-2 text-sm leading-relaxed text-navy-700">
              Your viewing requests, rental applications, payments, refunds and disputes are private to your shared
              ROOMZA customer account.
            </p>
            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <Link
                href="/login?next=%2Faccount%2Frentals"
                className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
              >
                <LogIn className="h-4 w-4" />
                Sign In
              </Link>
              <Link
                href="/register?next=%2Faccount%2Frentals"
                className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-800"
              >
                <UserPlus className="h-4 w-4 text-gold-600" />
                Create Account
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8 space-y-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.26em] text-gold-600">ROOMZA Rentals</p>
            <h1 className="mt-2 font-serif text-4xl font-semibold text-navy-900">My Rentals</h1>
            <p className="mt-2 text-sm text-navy-700/75">
              Viewing requests, rental applications, payments, refunds and disputes for {customer.full_name}.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link href="/rentals" className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold text-navy-800 hover:border-gold-400">
              <Building2 className="h-3.5 w-3.5 text-gold-600" />
              Browse Rentals
            </Link>
            <Link href="/landlord" className="rounded-full border border-gold-400/50 bg-gold-400/10 px-4 py-2.5 text-xs font-semibold text-gold-800 hover:border-gold-500">
              Landlord Dashboard
            </Link>
            <button
              type="button"
              onClick={() => void loadData()}
              className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        <div className="grid grid-cols-3 gap-1.5 rounded-2xl border border-navy-900/10 bg-white p-1.5 shadow-sm">
          {([
            { id: "viewings" as const, label: `Viewing Requests (${viewings.length})`, icon: CalendarDays },
            { id: "applications" as const, label: `Applications (${applications.length})`, icon: FileText },
            { id: "refunds" as const, label: `Refunds & Disputes (${refunds.length + disputes.length})`, icon: RefreshCw },
          ]).map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-xs font-semibold transition ${
                  tab === item.id ? "bg-navy-900 text-gold-300 shadow" : "text-navy-700 hover:bg-alabaster-100"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </div>

        {error && (
          <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            {error}
          </div>
        )}
        {actionError && (
          <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            {actionError}
          </div>
        )}

        {loading && viewings.length === 0 && applications.length === 0 && !error && (
          <div className="flex items-center justify-center gap-2 py-16 text-sm text-navy-700">
            <Loader2 className="h-5 w-5 animate-spin text-gold-500" />
            Loading your rental activity...
          </div>
        )}

        {tab === "viewings" && (
          <div className="space-y-5">
            {viewings.length === 0 ? (
              <div className="rounded-3xl border border-navy-900/10 bg-white p-10 text-center">
                <CalendarDays className="mx-auto h-8 w-8 text-gold-600" />
                <h2 className="mt-3 font-serif text-2xl font-semibold text-navy-900">No viewing requests yet</h2>
                <p className="mt-2 text-sm text-navy-700">Browse a rental property you like and choose “Request a Viewing”.</p>
                <Link href="/rentals" className="mt-5 inline-flex rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300">
                  Browse Rentals
                </Link>
              </div>
            ) : (
              viewings.map((viewing) => {
                const canFeedback = ["VIEWING_RESERVED", "VIEWING_COMPLETED", "TENANT_INTERESTED"].includes(viewing.status);
                const canApply =
                  !viewing.application_reference &&
                  (viewing.status === "TENANT_INTERESTED" ||
                    (viewing.status === "VIEWING_COMPLETED" && viewing.tenant_feedback === "INTERESTED"));
                const canCancel = ["AWAITING_LANDLORD_CONFIRMATION", "LANDLORD_CONFIRMED_AWAITING_PAYMENT", "VIEWING_RESERVED"].includes(viewing.status);
                const reservationPaid = Boolean(viewing.reservation_fee_id && viewing.reservation_fee_status === "PAID");
                const finderPaid = Boolean(viewing.finder_fee_id && viewing.finder_fee_status === "PAID");
                const payableFeeId = viewing.reservation_fee_id || viewing.finder_fee_id || null;
                const paymentDue = Number(viewing.tenant_payment_due_amount || 0);
                const refundingThis =
                  refundFeeId !== null &&
                  (refundFeeId === viewing.reservation_fee_id || refundFeeId === viewing.finder_fee_id);
                return (
                  <div key={viewing.id} className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm space-y-4">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-gold-600">Viewing request</p>
                        <div className="mt-1 flex flex-wrap items-center gap-2">
                          <Link href={`/rentals/${viewing.property.slug}`} className="font-serif text-2xl font-semibold text-navy-900 hover:text-gold-700">
                            {viewing.property.title}
                          </Link>
                          <span className="rounded-full bg-alabaster-100 px-2.5 py-1 font-mono text-[11px] text-navy-700">
                            {viewing.reference}
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-navy-600">
                          {viewing.property.location.name} · Preferred {formatDateTime(viewing.preferred_datetime)}
                        </p>
                      </div>
                      <span className={`rounded-full border px-3 py-1 text-[10px] font-bold uppercase tracking-wider ${statusTone(viewing.status)}`}>
                        {viewing.status_display}
                      </span>
                    </div>

                    {viewing.status === "AWAITING_LANDLORD_CONFIRMATION" && (
                      <div className="rounded-2xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950 flex items-start gap-2">
                        <Clock className="mt-0.5 h-4 w-4 shrink-0" />
                        <span>
                          Waiting for the landlord to reply within 5 minutes by {formatDateTime(viewing.landlord_response_deadline)}.
                          We will update this page and WhatsApp when they respond.
                        </span>
                      </div>
                    )}
                    {viewing.status === "LANDLORD_CONFIRMED_AWAITING_PAYMENT" && (
                      <div className="space-y-3">
                        <div className="rounded-2xl border border-gold-400/50 bg-gold-400/10 p-3.5 text-xs text-navy-900">
                          <p className="font-semibold">Landlord confirmed availability.</p>
                          <p className="mt-1">
                            Reservation fee: <strong>{money(viewing.reservation_fee_amount, viewing.reservation_fee_currency)}</strong> ·{" "}
                            {viewing.reservation_fee_status}
                          </p>
                          <p className="mt-1">
                            Finder&apos;s fee: <strong>{money(viewing.finder_fee_amount, viewing.finder_fee_currency)}</strong> ·{" "}
                            {viewing.finder_fee_status || "QUOTED"}
                          </p>
                          <p className="mt-1.5">
                            Total due now:{" "}
                            <strong>{money(viewing.tenant_payment_due_amount, viewing.reservation_fee_currency)}</strong>.
                            A verified successful payment unlocks the landlord&apos;s direct contact details and confirms the viewing.
                          </p>
                          {viewing.finder_fee_refund_policy && (
                            <p className="mt-1 text-[11px] text-navy-600">
                              Finder&apos;s fee terms: {viewing.finder_fee_refund_policy}
                            </p>
                          )}
                        </div>
                        {payableFeeId && accessToken && paymentDue > 0 && (
                          <RentalPaymentBox
                            token={accessToken}
                            feeId={payableFeeId}
                            amount={viewing.tenant_payment_due_amount}
                            currency={viewing.reservation_fee_currency}
                            description={`Reservation fee + finder's fee (${money(viewing.tenant_payment_due_amount, viewing.reservation_fee_currency)} total). Finder's fee is earned only on confirmed successful rental.`}
                            defaultPhone={customer.whatsapp_number || customer.phone || ""}
                            onPaid={onPaymentRefresh}
                          />
                        )}
                        <Link href={`/rentals/${viewing.property.slug}?viewing=${encodeURIComponent(viewing.reference)}`} className="inline-flex text-xs font-semibold text-gold-800 underline">
                          Open viewing request page
                        </Link>
                      </div>
                    )}
                    {viewing.appointment && (
                      <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-3.5 text-xs text-emerald-950 flex items-start gap-2">
                        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                        <span>
                          Appointment: <strong>{formatDateTime(viewing.appointment.scheduled_for)}</strong> · {viewing.appointment.status_display}
                        </span>
                      </div>
                    )}
                    {viewing.contact_unlocked && viewing.landlord_contact ? (
                      <div className="rounded-2xl border border-emerald-300 bg-emerald-50 p-4 text-xs text-emerald-950 space-y-1.5">
                        <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-emerald-700">
                          Landlord contact unlocked after verified payment
                        </p>
                        <p className="text-sm font-semibold">{viewing.landlord_contact.name || "Landlord"}</p>
                        {viewing.landlord_contact.phone && (
                          <p>
                            Phone:{" "}
                            <a href={`tel:${viewing.landlord_contact.phone}`} className="font-semibold underline">
                              {viewing.landlord_contact.phone}
                            </a>
                          </p>
                        )}
                        {viewing.landlord_contact.whatsapp_url && (
                          <p>
                            WhatsApp:{" "}
                            <a
                              href={viewing.landlord_contact.whatsapp_url}
                              target="_blank"
                              rel="noreferrer"
                              className="font-semibold underline"
                            >
                              Message {viewing.landlord_contact.whatsapp_number}
                            </a>
                          </p>
                        )}
                        <p className="text-[11px] text-emerald-800">
                          Contact the landlord directly to arrange and attend the viewing. Confirm the rental outcome here
                          after viewing.
                        </p>
                      </div>
                    ) : (
                      (viewing.tenant_payment_paid_amount && Number(viewing.tenant_payment_paid_amount) > 0) && (
                        <p className="text-[11px] text-amber-800">
                          Landlord contact details are hidden while payment is pending, failed, under review, reversed or refunded.
                        </p>
                      )
                    )}
                    {viewing.status === "EXPIRED_NO_RESPONSE" && (
                      <p className="text-xs text-rose-800">The landlord did not respond in 5 minutes and the request expired. A missed response was recorded.</p>
                    )}
                    {viewing.status === "LANDLORD_DECLINED" && (
                      <p className="text-xs text-rose-800">The landlord indicated the property is no longer available.</p>
                    )}
                    {viewing.status === "LANDLORD_CONTACT_REQUESTED" && (
                      <p className="text-xs text-amber-800">The landlord requested contact from ROOMZA. The viewing is not yet confirmed.</p>
                    )}
                    {viewing.cancel_reason && viewing.status === "CANCELLED" && (
                      <p className="text-xs text-navy-600">Cancellation reason: {viewing.cancel_reason}</p>
                    )}

                    <div className="flex flex-wrap gap-2 border-t border-navy-900/10 pt-4">
                      {canFeedback && (
                        <>
                          <button
                            type="button"
                            onClick={() => void sendFeedback(viewing, "INTERESTED")}
                            disabled={busyKey !== null}
                            className="rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                          >
                            Interested in renting
                          </button>
                          <button
                            type="button"
                            onClick={() => void sendFeedback(viewing, "NOT_INTERESTED")}
                            disabled={busyKey !== null}
                            className="rounded-xl border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold text-navy-800 hover:border-rose-300 disabled:opacity-50"
                          >
                            Not interested
                          </button>
                          <button
                            type="button"
                            onClick={() => void sendFeedback(viewing, "MORE_INFO")}
                            disabled={busyKey !== null}
                            className="rounded-xl border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold text-navy-800 hover:border-gold-400 disabled:opacity-50"
                          >
                            Request more information
                          </button>
                        </>
                      )}
                      {canApply && (
                        <button
                          type="button"
                          onClick={() => setApplyReference(applyReference === viewing.reference ? null : viewing.reference)}
                          className="rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold text-gold-300 hover:bg-navy-800"
                        >
                          Apply to rent
                        </button>
                      )}
                      {reservationPaid && viewing.reservation_fee_id && (
                        <button
                          type="button"
                          onClick={() => {
                            setRefundFeeId(refundFeeId === viewing.reservation_fee_id ? null : viewing.reservation_fee_id);
                            setRefundReason("");
                          }}
                          className="rounded-xl border border-orange-300 bg-orange-50 px-4 py-2.5 text-xs font-semibold text-orange-900 hover:border-orange-400"
                        >
                          Request reservation refund
                        </button>
                      )}
                      {finderPaid && viewing.finder_fee_id && (
                        <button
                          type="button"
                          onClick={() => {
                            setRefundFeeId(refundFeeId === viewing.finder_fee_id ? null : viewing.finder_fee_id);
                            setRefundReason("");
                          }}
                          className="rounded-xl border border-orange-300 bg-orange-50 px-4 py-2.5 text-xs font-semibold text-orange-900 hover:border-orange-400"
                        >
                          Request finder&apos;s fee refund
                        </button>
                      )}
                      {!["CANCELLED", "RENTAL_CANCELLED", "RENTAL_SUCCESSFUL"].includes(viewing.status) && (
                        <button
                          type="button"
                          onClick={() => void reportViewingIssue(viewing)}
                          disabled={busyKey !== null}
                          className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-semibold text-rose-800 hover:border-rose-400 disabled:opacity-50"
                        >
                          Report availability issue
                        </button>
                      )}
                      {canCancel && (
                        <button
                          type="button"
                          onClick={() => void cancelViewing(viewing)}
                          disabled={busyKey !== null}
                          className="rounded-xl border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold text-navy-700 hover:border-rose-300 disabled:opacity-50"
                        >
                          Cancel viewing
                        </button>
                      )}
                    </div>

                    {applyReference === viewing.reference && (
                      <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4 space-y-3">
                        <p className="text-sm font-semibold text-navy-900">Submit rental application</p>
                        <textarea
                          rows={2}
                          value={applyMessage}
                          onChange={(event) => setApplyMessage(event.target.value)}
                          placeholder="Tell the landlord about your intended stay..."
                          className="w-full rounded-xl border border-navy-900/15 bg-white px-3.5 py-2.5 text-sm focus:border-gold-400 focus:outline-none"
                        />
                        <div className="flex flex-wrap items-end gap-3">
                          <div>
                            <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Preferred move-in date</label>
                            <input
                              type="date"
                              value={applyMoveIn}
                              onChange={(event) => setApplyMoveIn(event.target.value)}
                              className="mt-1 block rounded-xl border border-navy-900/15 bg-white px-3 py-2 text-sm focus:border-gold-400 focus:outline-none"
                            />
                          </div>
                          <button
                            type="button"
                            onClick={() => void submitApplication(viewing)}
                            disabled={busyKey !== null}
                            className="rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 disabled:opacity-50"
                          >
                            {busyKey === `apply-${viewing.reference}` ? "Submitting..." : "Submit application"}
                          </button>
                        </div>
                      </div>
                    )}

                    {refundingThis && refundFeeId && (
                      <div className="rounded-2xl border border-orange-200 bg-orange-50 p-4 space-y-3">
                        <p className="text-sm font-semibold text-orange-950">
                          Request a refund for {refundFeeId === viewing.finder_fee_id ? "finder's fee" : "reservation fee"}
                        </p>
                        <p className="text-xs text-orange-900">
                          ROOMZA reviews refund requests under the disclosed fee policy. Submitting a request does not
                          approve it or guarantee payment. Eligible amount is calculated by the backend; the finder&apos;s
                          fee is not treated as earned merely because a viewing occurred.
                        </p>
                        <textarea
                          rows={2}
                          value={refundReason}
                          onChange={(event) => setRefundReason(event.target.value)}
                          placeholder="Explain why you are requesting a refund..."
                          className="w-full rounded-xl border border-orange-200 bg-white px-3.5 py-2.5 text-sm focus:border-orange-400 focus:outline-none"
                        />
                        <button
                          type="button"
                          onClick={() => void requestRefund(refundFeeId)}
                          disabled={busyKey !== null}
                          className="rounded-xl bg-orange-700 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-white disabled:opacity-50"
                        >
                          {busyKey === `refund-${refundFeeId}` ? "Submitting..." : "Submit refund request"}
                        </button>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        )}

        {tab === "applications" && (
          <div className="space-y-5">
            {applications.length === 0 ? (
              <div className="rounded-3xl border border-navy-900/10 bg-white p-10 text-center">
                <FileText className="mx-auto h-8 w-8 text-gold-600" />
                <h2 className="mt-3 font-serif text-2xl font-semibold text-navy-900">No rental applications yet</h2>
                <p className="mt-2 text-sm text-navy-700">After a viewing, mark that you are interested in renting and submit an application.</p>
              </div>
            ) : (
              applications.map((application) => {
                const payableFees = application.fees.filter((fee) => fee.status === "PAYABLE" && fee.payable_by !== "LANDLORD" && (fee.id || fee.fee_id));
                const canConfirm =
                  ["APPLICATION_SUBMITTED", "AGREEMENT_PENDING"].includes(application.status) &&
                  !application.tenant_completion_confirmed_at &&
                  Boolean(application.contact_unlocked);
                const canCancel = ["APPLICATION_SUBMITTED", "AGREEMENT_PENDING"].includes(application.status);
                return (
                  <div key={application.id} className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm space-y-4">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-gold-600">Rental application</p>
                        <Link href={`/rentals/${application.property_slug}`} className="mt-1 block font-serif text-2xl font-semibold text-navy-900 hover:text-gold-700">
                          {application.property_title}
                        </Link>
                        <p className="mt-1 text-xs text-navy-600">
                          Application {application.reference} · Viewing {application.viewing_reference}
                        </p>
                      </div>
                      <span className={`rounded-full border px-3 py-1 text-[10px] font-bold uppercase tracking-wider ${statusTone(application.status)}`}>
                        {application.status_display}
                      </span>
                    </div>

                    {application.message && <p className="rounded-2xl bg-alabaster-50 p-3.5 text-xs text-navy-700">{application.message}</p>}
                    <div className="grid gap-2 text-xs sm:grid-cols-2">
                      <div className="rounded-xl border border-navy-900/10 p-3">
                        <p className="font-semibold text-navy-900">Your completion confirmation</p>
                        <p className="mt-1 text-navy-600">
                          {application.tenant_completion_confirmed_at
                            ? `Confirmed ${formatDateTime(application.tenant_completion_confirmed_at)}`
                            : "Not yet confirmed"}
                        </p>
                      </div>
                      <div className="rounded-xl border border-navy-900/10 p-3">
                        <p className="font-semibold text-navy-900">Landlord completion confirmation</p>
                        <p className="mt-1 text-navy-600">
                          {application.landlord_completion_confirmed_at
                            ? `Confirmed ${formatDateTime(application.landlord_completion_confirmed_at)}`
                            : "Not yet confirmed"}
                        </p>
                      </div>
                    </div>

                    {application.contact_unlocked && application.landlord_contact && (
                      <div className="rounded-2xl border border-emerald-300 bg-emerald-50 p-3.5 text-xs text-emerald-950 space-y-1">
                        <p className="text-[10px] font-bold uppercase tracking-wider text-emerald-700">Landlord contact</p>
                        <p className="font-semibold">{application.landlord_contact.name || "Landlord"}</p>
                        {application.landlord_contact.phone && (
                          <p>
                            Phone:{" "}
                            <a href={`tel:${application.landlord_contact.phone}`} className="font-semibold underline">
                              {application.landlord_contact.phone}
                            </a>
                          </p>
                        )}
                        {application.landlord_contact.whatsapp_url && (
                          <p>
                            WhatsApp:{" "}
                            <a href={application.landlord_contact.whatsapp_url} target="_blank" rel="noreferrer" className="font-semibold underline">
                              {application.landlord_contact.whatsapp_number}
                            </a>
                          </p>
                        )}
                      </div>
                    )}
                    {application.status === "RENTAL_SUCCESSFUL" && (
                      <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-3.5 text-xs text-emerald-900">
                        Your tenant confirmation recorded this rental as successful
                        {application.completed_at ? ` on ${formatDateTime(application.completed_at)}` : ""}. ROOMZA has
                        calculated the settlement ledger. This does not transfer property ownership and no automatic
                        landlord payout occurs; an administrator settles the eligible landlord payable manually.
                      </div>
                    )}
                    {application.settlement && (
                      <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="font-semibold text-navy-900">Rental transaction status</p>
                          <span className="rounded-full border border-navy-900/10 bg-white px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-800">
                            {application.settlement.status_display}
                          </span>
                        </div>
                        <div className="grid gap-1.5 text-navy-700 sm:grid-cols-2">
                          <p>Gross tenant payment: <strong>{money(application.settlement.gross_tenant_payment, application.settlement.currency)}</strong></p>
                          <p>Roomza finder&apos;s fee: <strong>{money(application.settlement.roomza_finder_fee, application.settlement.currency)}</strong></p>
                          <p>Roomza listing fee deducted: <strong>{money(application.settlement.roomza_listing_fee, application.settlement.currency)}</strong></p>
                          <p>Landlord payable: <strong>{money(application.settlement.landlord_payable, application.settlement.currency)}</strong></p>
                          <p>Available for manual settlement: <strong>{money(application.settlement.available_balance, application.settlement.currency)}</strong></p>
                          {application.settlement.adjustment_decreases && (
                            <p>Adjustments/refunds: <strong>{money(application.settlement.adjustment_decreases, application.settlement.currency)}</strong></p>
                          )}
                        </div>
                        {application.settlement.status === "ON_HOLD" && (
                          <p className="text-amber-800">
                            Settlement is on hold while a dispute or refund review is pending.
                          </p>
                        )}
                      </div>
                    )}
                    {["APPLICATION_SUBMITTED", "AGREEMENT_PENDING"].includes(application.status) &&
                      !application.tenant_completion_confirmed_at &&
                      !application.contact_unlocked && (
                        <p className="rounded-2xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950">
                          Successful-rental confirmation is locked until both tenant viewing fees are verified paid (or
                          waived) and no refund review is open. Landlord contact remains hidden while payment is pending,
                          failed, under review, refunded or reversed.
                        </p>
                      )}
                    {application.status === "DISPUTED" && (
                      <div className="rounded-2xl border border-orange-300 bg-orange-50 p-3.5 text-xs text-orange-900">
                        This rental application is under dispute review. ROOMZA will record the admin decision.
                      </div>
                    )}

                    {payableFees.map((fee) => {
                      const feeId = (fee.id || fee.fee_id) as number;
                      return (
                        <RentalPaymentBox
                          key={feeId}
                          token={accessToken || ""}
                          feeId={feeId}
                          amount={fee.amount}
                          currency={fee.currency}
                          description={fee.description}
                          defaultPhone={customer.whatsapp_number || customer.phone || ""}
                          onPaid={onPaymentRefresh}
                        />
                      );
                    })}

                    {application.fees.length > 0 && (
                      <p className="text-xs text-navy-600">
                        Paid tenant fees:{" "}
                        {application.fees
                          .map((fee) => `${fee.fee_type_display || fee.fee_type} ${money(fee.amount, fee.currency)} (${fee.status_display || fee.status})`)
                          .join(" · ")}
                      </p>
                    )}

                    <div className="flex flex-wrap gap-2 border-t border-navy-900/10 pt-4">
                      {canConfirm && (
                        <button
                          type="button"
                          onClick={() => {
                            if (
                              !window.confirm(
                                "Confirm that you have successfully taken this property? This records a successful rental, calculates Roomza fees and makes the landlord payable eligible for manual settlement."
                              )
                            )
                              return;
                            void runAction(`confirm-app-${application.id}`, () =>
                              roomzaApi.confirmRentalApplicationCompletion(
                                application.id,
                                accessToken || "",
                                "Tenant confirmed successful rental and took the property"
                              )
                            );
                          }}
                          disabled={busyKey !== null}
                          className="rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          Confirm I have taken the property (successful rental)
                        </button>
                      )}
                      {canCancel && (
                        <button
                          type="button"
                          onClick={() => {
                            const reason = window.prompt("Tell ROOMZA why you are cancelling this rental application.", "No longer proceeding");
                            if (reason === null) return;
                            void runAction(`cancel-app-${application.id}`, () =>
                              roomzaApi.cancelRentalApplication(application.id, accessToken || "", reason)
                            );
                          }}
                          disabled={busyKey !== null}
                          className="rounded-xl border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold text-navy-700 hover:border-rose-300 disabled:opacity-50"
                        >
                          Cancel application
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void reportApplicationIssue(application)}
                        disabled={busyKey !== null}
                        className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-semibold text-rose-800 hover:border-rose-400 disabled:opacity-50"
                      >
                        Raise a dispute
                      </button>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}

        {tab === "refunds" && (
          <div className="space-y-6">
            <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm">
              <h2 className="font-serif text-2xl font-semibold text-navy-900">Refund requests</h2>
              {refunds.length === 0 ? (
                <p className="mt-3 text-sm text-navy-600">You have no rental refund requests yet.</p>
              ) : (
                <div className="mt-4 space-y-3">
                  {refunds.map((refund) => (
                    <div key={refund.id} className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <p className="text-sm font-semibold text-navy-900">
                            {refund.fee_type_display} · {refund.property_title}
                          </p>
                          <p className="mt-1 font-mono text-[11px] text-navy-600">{refund.reference}</p>
                        </div>
                        <span className="rounded-full bg-white px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-800 border border-navy-900/10">
                          {refund.status_display}
                        </span>
                      </div>
                      <div className="mt-3 grid gap-2 text-xs text-navy-700 sm:grid-cols-3">
                        <p>Requested: <strong>{money(refund.requested_amount, refund.currency)}</strong></p>
                        <p>Eligible (calculated): <strong>{money(refund.eligible_amount, refund.currency)}</strong></p>
                        <p>Approved: <strong>{money(refund.approved_amount, refund.currency)}</strong></p>
                      </div>
                      <p className="mt-2 text-xs text-navy-700">Reason: {refund.reason}</p>
                      {refund.policy_note && <p className="mt-1 text-[11px] text-navy-500">{refund.policy_note}</p>}
                      {refund.decision_note && <p className="mt-1 text-[11px] text-navy-600">Admin note: {refund.decision_note}</p>}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm">
              <h2 className="font-serif text-2xl font-semibold text-navy-900">Disputes &amp; reports</h2>
              {disputes.length === 0 ? (
                <p className="mt-3 text-sm text-navy-600">You have no rental disputes open.</p>
              ) : (
                <div className="mt-4 space-y-3">
                  {disputes.map((dispute) => (
                    <div key={dispute.id} className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <p className="text-sm font-semibold text-navy-900">{dispute.category_display} · {dispute.property_title}</p>
                          <p className="mt-1 font-mono text-[11px] text-navy-600">{dispute.reference}</p>
                        </div>
                        <span className="rounded-full bg-white px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-800 border border-navy-900/10">
                          {dispute.status_display}
                        </span>
                      </div>
                      <p className="mt-2 text-xs text-navy-700">{dispute.description}</p>
                      {dispute.resolution_note && <p className="mt-2 text-xs text-navy-600">Resolution: {dispute.resolution_note}</p>}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
