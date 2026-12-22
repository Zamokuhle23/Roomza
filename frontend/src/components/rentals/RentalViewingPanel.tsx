"use client";

import {
  AlertTriangle,
  CalendarDays,
  CheckCircle2,
  Clock,
  KeyRound,
  Loader2,
  LogIn,
  MessageCircle,
  ShieldCheck,
  UserPlus,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { useCustomerAuth } from "@/lib/customerAuth";
import { formatDateTime, formatSZL, todayISO } from "@/lib/format";
import { RentalPaymentBox } from "@/components/rentals/RentalPaymentBox";
import type { RentalFeeQuote, RentalPropertyPublic, RentalViewingRequest } from "@/types/roomza";

const ACTIVE_POLL_STATUSES = ["AWAITING_LANDLORD_CONFIRMATION", "LANDLORD_CONFIRMED_AWAITING_PAYMENT"];
const CANCELLABLE_STATUSES = ["AWAITING_LANDLORD_CONFIRMATION", "LANDLORD_CONFIRMED_AWAITING_PAYMENT", "VIEWING_RESERVED"];

function money(amount: string, currency: string): string {
  if (currency.toUpperCase() === "SZL") return formatSZL(amount);
  return `${currency} ${amount}`;
}

function defaultViewingDate(): string {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

export function RentalViewingPanel({
  property,
  initialFees,
  initialViewingReference = "",
  resumeRequested = false,
}: {
  property: RentalPropertyPublic;
  initialFees: RentalFeeQuote[];
  initialViewingReference?: string;
  resumeRequested?: boolean;
}) {
  const router = useRouter();
  const { customer, accessToken, loading: authLoading } = useCustomerAuth();
  const draftKey = `roomza_rental_viewing_draft:${property.slug}`;
  const autoSubmittedRef = useRef(false);

  const [preferredDate, setPreferredDate] = useState(defaultViewingDate());
  const [preferredTime, setPreferredTime] = useState("10:00");
  const [note, setNote] = useState("");
  const [draftRestored, setDraftRestored] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [loadingViewing, setLoadingViewing] = useState(Boolean(initialViewingReference));
  const [viewingReference, setViewingReference] = useState(initialViewingReference);
  const [viewing, setViewing] = useState<RentalViewingRequest | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const reservationQuote = useMemo(
    () => initialFees.find((fee) => fee.fee_type === "VIEWING_RESERVATION") || initialFees[0] || null,
    [initialFees]
  );

  useEffect(() => {
    try {
      const raw = window.sessionStorage.getItem(draftKey);
      if (raw) {
        const draft = JSON.parse(raw) as { preferredDate?: string; preferredTime?: string; note?: string };
        if (draft.preferredDate) setPreferredDate(draft.preferredDate);
        if (draft.preferredTime) setPreferredTime(draft.preferredTime);
        if (typeof draft.note === "string") setNote(draft.note);
        window.sessionStorage.removeItem(draftKey);
      }
    } catch {
      try {
        window.sessionStorage.removeItem(draftKey);
      } catch {
        // Ignore storage restriction.
      }
    }
    setDraftRestored(true);
  }, [draftKey]);

  const loadViewing = useCallback(
    async (reference: string) => {
      if (!accessToken || !reference) return;
      setLoadingViewing(true);
      try {
        const res = await roomzaApi.getRentalViewing(reference, accessToken);
        setViewing(res);
        setViewingReference(res.reference);
        setError(null);
      } catch (err) {
        if (!(err instanceof ApiError && err.status === 404)) {
          setError(err instanceof ApiError ? err.message : "Could not load the viewing request.");
        } else {
          setViewing(null);
        }
      } finally {
        setLoadingViewing(false);
      }
    },
    [accessToken]
  );

  useEffect(() => {
    if (authLoading) return;
    if (!customer) {
      setViewing(null);
      return;
    }
    if (initialViewingReference && accessToken) {
      void loadViewing(initialViewingReference);
    }
  }, [authLoading, customer, initialViewingReference, accessToken, loadViewing]);

  const activeStatus = viewing?.status || "";
  const activeReference = viewing?.reference || "";
  useEffect(() => {
    if (!activeReference || !accessToken || !ACTIVE_POLL_STATUSES.includes(activeStatus)) return;
    const id = window.setInterval(() => {
      void loadViewing(activeReference);
    }, 4000);
    return () => window.clearInterval(id);
  }, [activeStatus, activeReference, accessToken, loadViewing]);

  useEffect(() => {
    if (!viewing || !["AWAITING_LANDLORD_CONFIRMATION", "LANDLORD_CONFIRMED_AWAITING_PAYMENT"].includes(viewing.status)) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [viewing]);

  function saveDraft() {
    try {
      window.sessionStorage.setItem(
        draftKey,
        JSON.stringify({ preferredDate, preferredTime, note })
      );
    } catch {
      // Sign in still works without draft restoration.
    }
  }

  function redirectToAuth(path: "/login" | "/register") {
    saveDraft();
    const next = initialViewingReference || viewingReference
      ? `/rentals/${property.slug}?viewing=${encodeURIComponent(initialViewingReference || viewingReference)}`
      : `/rentals/${property.slug}?resume=1`;
    router.push(`${path}?next=${encodeURIComponent(next)}`);
  }

  async function requestViewing() {
    setError(null);
    if (!customer) {
      redirectToAuth("/login");
      return;
    }
    if (!customer.can_book) {
      setError("Complete ROOMZA registration and identity verification before requesting a viewing.");
      return;
    }
    if (!preferredDate || !preferredTime) {
      setError("Choose your preferred viewing date and time.");
      return;
    }
    const scheduled = new Date(`${preferredDate}T${preferredTime}:00`);
    if (Number.isNaN(scheduled.getTime())) {
      setError("Choose a valid viewing date and time.");
      return;
    }
    setSubmitting(true);
    try {
      const created = await roomzaApi.createRentalViewingRequest(
        property.slug,
        { preferred_datetime: scheduled.toISOString(), note: note.trim() },
        accessToken
      );
      setViewing(created);
      setViewingReference(created.reference);
      try {
        window.sessionStorage.removeItem(draftKey);
      } catch {
        // Ignore.
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not request this viewing right now.");
    } finally {
      setSubmitting(false);
    }
  }

  useEffect(() => {
    if (!resumeRequested || !draftRestored || autoSubmittedRef.current) return;
    if (authLoading) return;
    if (initialViewingReference || viewing) {
      autoSubmittedRef.current = true;
      return;
    }
    if (!customer) return;
    if (!customer.can_book) {
      autoSubmittedRef.current = true;
      return;
    }
    autoSubmittedRef.current = true;
    void requestViewing();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resumeRequested, draftRestored, authLoading, customer, initialViewingReference, viewing]);

  const refreshCurrentViewing = useCallback(() => {
    if (viewingReference) void loadViewing(viewingReference);
  }, [loadViewing, viewingReference]);

  async function cancelViewing() {
    if (!viewing || !accessToken) return;
    const reason = window.prompt("Tell ROOMZA why you are cancelling this viewing request.", "Plans changed");
    if (reason === null) return;
    setCancelling(true);
    setError(null);
    try {
      const updated = await roomzaApi.cancelRentalViewing(viewing.reference, accessToken, reason);
      setViewing(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not cancel this viewing request.");
    } finally {
      setCancelling(false);
    }
  }

  function resetForNewRequest() {
    setViewing(null);
    setViewingReference("");
    setError(null);
    setPreferredDate(defaultViewingDate());
    setPreferredTime("10:00");
    setNote("");
    autoSubmittedRef.current = false;
  }

  const deadlineRemaining = useMemo(() => {
    if (!viewing) return null;
    const remaining = Math.max(0, Math.floor((new Date(viewing.landlord_response_deadline).getTime() - nowMs) / 1000));
    const minutes = Math.floor(remaining / 60);
    const seconds = remaining % 60;
    return `${minutes}:${String(seconds).padStart(2, "0")}`;
  }, [viewing, nowMs]);

  const viewingDue = viewing ? Number(viewing.tenant_payment_due_amount || 0) : 0;
  const paymentFeeId = viewing?.reservation_fee_id || viewing?.finder_fee_id || null;
  const statusLabel = viewing?.status_display || "";
  const isConfirmed = viewing
    ? ["VIEWING_RESERVED", "VIEWING_COMPLETED", "TENANT_INTERESTED", "RENTAL_APPLICATION_SUBMITTED", "RENTAL_AGREEMENT_PENDING", "RENTAL_SUCCESSFUL"].includes(viewing.status)
    : false;
  const isTerminalFailure = viewing
    ? ["EXPIRED_NO_RESPONSE", "LANDLORD_DECLINED", "CANCELLED", "RENTAL_CANCELLED"].includes(viewing.status)
    : false;

  function statusTone(status: string): string {
    if (["VIEWING_RESERVED", "VIEWING_COMPLETED", "TENANT_INTERESTED", "RENTAL_APPLICATION_SUBMITTED", "RENTAL_AGREEMENT_PENDING", "RENTAL_SUCCESSFUL"].includes(status)) {
      return "border-emerald-200 bg-emerald-50 text-emerald-950";
    }
    if (["EXPIRED_NO_RESPONSE", "LANDLORD_DECLINED", "CANCELLED", "RENTAL_CANCELLED", "TENANT_NOT_INTERESTED"].includes(status)) {
      return "border-rose-200 bg-rose-50 text-rose-950";
    }
    if (status === "DISPUTED") return "border-orange-200 bg-orange-50 text-orange-950";
    return "border-gold-400/45 bg-gold-400/10 text-navy-950";
  }

  return (
    <div className="space-y-5">
      <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-luxury sm:p-7">
        <div className="flex items-start justify-between gap-3 border-b border-navy-900/10 pb-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.24em] text-gold-600">
              Tenant Viewing Request
            </p>
            <h2 className="mt-1 font-serif text-2xl font-semibold text-navy-900">Request a viewing</h2>
          </div>
          <span className="rounded-full border border-navy-900/10 bg-alabaster-50 px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-700">
            Separate from short-stay bookings
          </span>
        </div>

        {loadingViewing && !viewing ? (
          <div className="flex items-center justify-center gap-2 py-10 text-sm text-navy-700">
            <Loader2 className="h-4 w-4 animate-spin text-gold-500" />
            Loading your viewing request...
          </div>
        ) : viewing ? (
          <div className="mt-5 space-y-4">
            <div className={`rounded-2xl border p-4 ${statusTone(viewing.status)}`}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-[0.22em] opacity-70">Viewing request</p>
                  <p className="mt-0.5 font-mono text-lg font-bold">{viewing.reference}</p>
                </div>
                <span className="rounded-full border border-current/20 bg-white/60 px-3 py-1 text-[10px] font-bold uppercase tracking-wider">
                  {statusLabel}
                </span>
              </div>
              <p className="mt-3 text-xs">
                <strong>Preferred viewing:</strong> {formatDateTime(viewing.preferred_datetime)}
              </p>

              {viewing.status === "AWAITING_LANDLORD_CONFIRMATION" && (
                <div className="mt-3 rounded-xl border border-navy-900/10 bg-white/70 p-3.5 text-xs leading-relaxed text-navy-800">
                  <p className="flex items-center gap-2 font-semibold text-navy-900">
                    <Clock className="h-4 w-4 text-gold-600" />
                    Waiting for landlord confirmation
                    {deadlineRemaining && <span className="ml-auto rounded-full bg-navy-900 px-2.5 py-1 font-mono text-[11px] text-gold-300">{deadlineRemaining}</span>}
                  </p>
                  <p className="mt-1.5">
                    The landlord has five minutes to confirm availability via WhatsApp. If they do not respond, the
                    request expires automatically and is recorded as a missed response.
                  </p>
                </div>
              )}

              {viewing.status === "LANDLORD_CONFIRMED_AWAITING_PAYMENT" && (
                <div className="mt-3 space-y-2 text-xs leading-relaxed text-navy-800">
                  <p className="font-semibold text-emerald-900">The landlord confirmed the property is available.</p>
                  <p>
                    Pay the disclosed reservation fee and finder&apos;s fee together to confirm your viewing and unlock
                    the landlord&apos;s direct contact details. Payment is not complete until MTN MoMo is independently
                    verified.
                  </p>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <div className="rounded-xl bg-white/75 p-3 text-[11px] text-navy-700">
                      <strong>Reservation fee:</strong>{" "}
                      {money(viewing.reservation_fee_amount, viewing.reservation_fee_currency)} · {viewing.reservation_fee_status}
                      {viewing.fee_refund_policy && <span className="mt-1 block text-navy-500">{viewing.fee_refund_policy}</span>}
                    </div>
                    <div className="rounded-xl bg-white/75 p-3 text-[11px] text-navy-700">
                      <strong>Finder&apos;s fee:</strong>{" "}
                      {money(viewing.finder_fee_amount, viewing.finder_fee_currency)} · {viewing.finder_fee_status || "QUOTED"}
                      {viewing.finder_fee_refund_policy && <span className="mt-1 block text-navy-500">{viewing.finder_fee_refund_policy}</span>}
                    </div>
                  </div>
                  <p className="rounded-xl bg-white/75 p-3 text-[11px] text-navy-700">
                    Total due now: <strong>{money(viewing.tenant_payment_due_amount, viewing.reservation_fee_currency)}</strong>.
                    No upfront listing fee is paid by the landlord; Roomza&apos;s listing fee is deducted only when a
                    successful rental is confirmed.
                  </p>
                </div>
              )}

              {viewing.status === "EXPIRED_NO_RESPONSE" && (
                <p className="mt-3 text-xs leading-relaxed">
                  The landlord did not respond within five minutes. The request expired and the missed response was recorded.
                  You may request another viewing if the property is still listed as available.
                </p>
              )}
              {viewing.status === "LANDLORD_DECLINED" && (
                <p className="mt-3 text-xs leading-relaxed">
                  The landlord indicated this property is no longer available. This viewing request was closed.
                </p>
              )}
              {viewing.status === "LANDLORD_CONTACT_REQUESTED" && (
                <p className="mt-3 text-xs leading-relaxed">
                  The landlord asked ROOMZA to contact them. The viewing is not yet confirmed; our team will follow up.
                </p>
              )}
              {isConfirmed && (
                <div className="mt-3 space-y-1.5 text-xs leading-relaxed">
                  <p className="font-semibold">Your viewing reservation is confirmed.</p>
                  {viewing.appointment && (
                    <p>
                      <strong>Appointment:</strong> {formatDateTime(viewing.appointment.scheduled_for)} ({viewing.appointment.status_display})
                    </p>
                  )}
                  <p>A successful viewing does not mean the property is rented or that a rental agreement exists.</p>
                  {viewing.contact_unlocked && viewing.landlord_contact ? (
                    <div className="mt-3 rounded-xl border border-emerald-300 bg-white/80 p-3.5">
                      <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-emerald-700">
                        Landlord contact unlocked after verified payment
                      </p>
                      <p className="mt-1 text-sm font-semibold text-navy-900">
                        {viewing.landlord_contact.name || "Landlord"}
                      </p>
                      {viewing.landlord_contact.phone && (
                        <p className="mt-1 text-xs text-navy-700">
                          Phone:{" "}
                          <a href={`tel:${viewing.landlord_contact.phone}`} className="font-semibold text-navy-900 underline">
                            {viewing.landlord_contact.phone}
                          </a>
                        </p>
                      )}
                      {viewing.landlord_contact.whatsapp_url && (
                        <p className="mt-1 text-xs text-navy-700">
                          WhatsApp:{" "}
                          <a
                            href={viewing.landlord_contact.whatsapp_url}
                            target="_blank"
                            rel="noreferrer"
                            className="font-semibold text-emerald-700 underline"
                          >
                            Message landlord on WhatsApp ({viewing.landlord_contact.whatsapp_number})
                          </a>
                        </p>
                      )}
                      <p className="mt-1 text-[11px] text-navy-500">
                        Contact the landlord directly to arrange and attend the viewing. After viewing, confirm whether you
                        took the property in My Rentals.
                      </p>
                    </div>
                  ) : (
                    <p className="mt-2 rounded-xl bg-white/75 p-3 text-[11px] text-amber-900">
                      Landlord phone and WhatsApp contact remain hidden while payment is pending, failed, under review,
                      reversed, or refunded.
                    </p>
                  )}
                  <Link
                    href="/account/rentals"
                    className="mt-2 inline-flex items-center gap-2 rounded-full bg-navy-900 px-4 py-2 text-[11px] font-semibold uppercase tracking-wider text-gold-300"
                  >
                    Manage feedback, application &amp; refunds
                  </Link>
                </div>
              )}
            </div>

            {viewing.status === "LANDLORD_CONFIRMED_AWAITING_PAYMENT" && paymentFeeId && accessToken && (
              viewingDue > 0 ? (
                <RentalPaymentBox
                  token={accessToken}
                  feeId={paymentFeeId}
                  amount={viewing.tenant_payment_due_amount}
                  currency={viewing.reservation_fee_currency}
                  description={`Reservation fee ${money(viewing.reservation_fee_amount, viewing.reservation_fee_currency)} + finder's fee ${money(viewing.finder_fee_amount, viewing.finder_fee_currency)} (combined tenant payment). Finder's fee is earned only on confirmed successful rental.`}
                  defaultPhone={customer?.whatsapp_number || customer?.phone || ""}
                  onPaid={refreshCurrentViewing}
                />
              ) : (
                <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-xs text-emerald-900">
                  Reservation fee waived — your appointment is confirmed.{" "}
                  <button type="button" onClick={refreshCurrentViewing} className="font-semibold underline">
                    Refresh status
                  </button>
                </div>
              )
            )}

            {viewing.latest_payment && viewing.latest_payment.status === "REQUIRES_REVIEW" && (
              <div className="rounded-2xl border border-orange-300 bg-orange-50 p-4 text-xs text-orange-900">
                Your payment needs ROOMZA administrator review before the viewing can be confirmed. Payment reference:{" "}
                <span className="font-mono">{viewing.latest_payment.reference}</span>
              </div>
            )}

            <div className="flex flex-wrap gap-2">
              {isTerminalFailure && (
                <button
                  type="button"
                  onClick={resetForNewRequest}
                  className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 hover:bg-navy-800"
                >
                  <CalendarDays className="h-3.5 w-3.5" />
                  Request Another Viewing
                </button>
              )}
              <button
                type="button"
                onClick={refreshCurrentViewing}
                className="inline-flex items-center gap-2 rounded-xl border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-800 hover:border-gold-400"
              >
                Refresh Status
              </button>
              {CANCELLABLE_STATUSES.includes(viewing.status) && (
                <button
                  type="button"
                  onClick={() => void cancelViewing()}
                  disabled={cancelling}
                  className="inline-flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-rose-800 hover:border-rose-400 disabled:opacity-50"
                >
                  {cancelling ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <XCircle className="h-3.5 w-3.5" />}
                  Cancel Viewing Request
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="mt-5 space-y-4">
            {authLoading ? (
              <div className="flex items-center gap-2 rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs text-navy-700">
                <Loader2 className="h-4 w-4 animate-spin text-gold-500" />
                Checking your ROOMZA account...
              </div>
            ) : !customer ? (
              <div className="rounded-2xl border border-gold-400/45 bg-gradient-to-br from-gold-400/10 via-alabaster-50 to-white p-4">
                <p className="text-sm font-semibold text-navy-900">Sign in or register to request a viewing</p>
                <p className="mt-1 text-xs leading-relaxed text-navy-700">
                  You can choose your preferred date and time now. ROOMZA will preserve your selection when you sign in or
                  create your shared customer account, then continue your request.
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => redirectToAuth("/login")}
                    className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
                  >
                    <LogIn className="h-3.5 w-3.5" />
                    Sign In
                  </button>
                  <button
                    type="button"
                    onClick={() => redirectToAuth("/register")}
                    className="inline-flex items-center gap-2 rounded-xl border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-800 hover:border-gold-400"
                  >
                    <UserPlus className="h-3.5 w-3.5 text-gold-600" />
                    Create Account
                  </button>
                </div>
              </div>
            ) : !customer.can_book ? (
              <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-950">
                <p className="flex items-center gap-2 text-sm font-semibold">
                  <ShieldCheck className="h-4 w-4" />
                  Identity verification required
                </p>
                <p className="mt-1.5 leading-relaxed">
                  Your account is linked, but viewing requests require completed ROOMZA identity verification. Status:{" "}
                  <strong>{customer.identity_status.replace("_", " ")}</strong>.
                </p>
                <p className="mt-2">
                  Signed in as {customer.email}. Complete verification through the secure ROOMZA WhatsApp link, then return here.
                </p>
              </div>
            ) : (
              <>
                <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs leading-relaxed text-navy-700">
                  <p className="flex items-start gap-2">
                    <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-gold-600" />
                    <span>
                      Booking as <strong className="text-navy-900">{customer.full_name}</strong> ({customer.email}). The
                      landlord receives a five-minute availability confirmation on WhatsApp. A viewing is confirmed only after
                      the landlord says the home is available and the reservation fee is paid and verified.
                    </span>
                  </p>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label htmlFor="rental_preferred_date" className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">
                      Preferred date
                    </label>
                    <input
                      id="rental_preferred_date"
                      type="date"
                      min={todayISO()}
                      value={preferredDate}
                      onChange={(event) => setPreferredDate(event.target.value)}
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label htmlFor="rental_preferred_time" className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">
                      Preferred time
                    </label>
                    <input
                      id="rental_preferred_time"
                      type="time"
                      value={preferredTime}
                      onChange={(event) => setPreferredTime(event.target.value)}
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    />
                  </div>
                </div>
                <div>
                  <label htmlFor="rental_note" className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">
                    Note for the viewing (optional)
                  </label>
                  <textarea
                    id="rental_note"
                    rows={2}
                    value={note}
                    onChange={(event) => setNote(event.target.value)}
                    placeholder="Any preferred arrival detail or question..."
                    className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                  />
                </div>
                <button
                  type="button"
                  onClick={() => void requestViewing()}
                  disabled={submitting || !preferredDate || !preferredTime}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-gold-400 to-gold-500 px-5 py-3.5 text-xs font-bold uppercase tracking-wider text-navy-950 shadow-goldGlow transition hover:brightness-110 disabled:opacity-50"
                >
                  {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <MessageCircle className="h-4 w-4" />}
                  {submitting ? "Sending to landlord..." : "Request a Viewing"}
                </button>
                <p className="text-center text-[11px] leading-relaxed text-navy-500">
                  Requesting a viewing does not charge you yet. You only pay the disclosed reservation fee after the
                  landlord confirms availability within five minutes.
                </p>
              </>
            )}
          </div>
        )}

        {error && (
          <div className="mt-4 flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            {error}
          </div>
        )}
      </div>

      <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2">
          <KeyRound className="h-4 w-4 text-gold-600" />
          <h3 className="font-serif text-xl font-semibold text-navy-900">Rental fees disclosed upfront</h3>
        </div>
        <div className="mt-4 space-y-3">
          {initialFees.map((fee) => (
            <div key={fee.fee_type} className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-3.5">
              <div className="flex items-start justify-between gap-3">
                <p className="text-xs font-semibold text-navy-900">{fee.label}</p>
                <p className="font-serif text-lg font-bold text-navy-900">{money(fee.amount, fee.currency)}</p>
              </div>
              <p className="mt-1 text-[11px] leading-relaxed text-navy-600">{fee.description}</p>
              <p className="mt-1 text-[11px] leading-relaxed text-navy-500">
                {fee.refundable
                  ? `Refundable up to ${fee.refund_percentage}% under ROOMZA review${fee.refund_window_hours ? ` within ${fee.refund_window_hours} hours` : ""}. ${fee.refund_policy_note}`
                  : fee.refund_policy_note}
              </p>
            </div>
          ))}
        </div>
        <p className="mt-3 text-[11px] leading-relaxed text-navy-500">
          {reservationQuote
            ? "The viewing reservation fee becomes payable only after the landlord confirms availability. The finder's fee is due only when a qualifying rental completes; it is not charged by attending a viewing."
            : "Fees are calculated by the backend before payment."}
        </p>
      </div>
    </div>
  );
}
