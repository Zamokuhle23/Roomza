"use client";

import { motion } from "framer-motion";
import {
  AlertCircle,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  Clock3,
  Loader2,
  LogIn,
  Moon,
  ShieldCheck,
  Smartphone,
  UserPlus,
  Users,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { useCustomerAuth } from "@/lib/customerAuth";
import { formatSZL, todayISO } from "@/lib/format";
import { MomoPaymentPanel } from "@/components/booking/MomoPaymentPanel";
import type {
  BookingPublic,
  BookingType,
  PaymentPublic,
  Property,
  PropertyAvailabilityResponse,
} from "@/types/roomza";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

interface BookingDraft {
  selectedDate: string;
  activeMonth: string;
  bookingType: BookingType;
  selectedStartHour: number | null;
  durationHours: number;
  nights: number;
  guestsCount: number;
  specialRequests: string;
  momoPhone: string;
}

export function BookingWorkspace({ property }: { property: Property }) {
  const router = useRouter();
  const { customer, accessToken, loading: authLoading, logout } = useCustomerAuth();
  const formRef = useRef<HTMLFormElement>(null);
  const autoSubmittedRef = useRef(false);
  const draftKey = `roomza_booking_draft:${property.slug}`;

  const initialDate = todayISO();
  const [selectedDate, setSelectedDate] = useState(initialDate);
  const [activeMonth, setActiveMonth] = useState(initialDate.slice(0, 7));
  const [draftLoaded, setDraftLoaded] = useState(false);
  const [resumeRequested, setResumeRequested] = useState(false);

  const [bookingType, setBookingType] = useState<BookingType>(
    property.allows_hourly ? "HOURLY" : "OVERNIGHT"
  );
  const [availability, setAvailability] = useState<PropertyAvailabilityResponse | null>(null);
  const [loadingAvail, setLoadingAvail] = useState(true);
  const [availError, setAvailError] = useState<string | null>(null);

  const [selectedStartHour, setSelectedStartHour] = useState<number | null>(null);
  const [durationHours, setDurationHours] = useState<number>(property.min_hours || 1);
  const [nights, setNights] = useState<number>(1);
  const [guestsCount, setGuestsCount] = useState<number>(1);

  const [momoPhone, setMomoPhone] = useState("");
  const [specialRequests, setSpecialRequests] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [checkout, setCheckout] = useState<{ booking: BookingPublic; payment: PaymentPublic } | null>(null);

  useEffect(() => {
    try {
      const raw = window.sessionStorage.getItem(draftKey);
      if (raw) {
        const draft = JSON.parse(raw) as Partial<BookingDraft>;
        if (draft.selectedDate) {
          setSelectedDate(draft.selectedDate);
          setActiveMonth(draft.activeMonth || draft.selectedDate.slice(0, 7));
        }
        if (draft.bookingType === "HOURLY" || draft.bookingType === "OVERNIGHT") {
          setBookingType(draft.bookingType);
        }
        if (draft.selectedStartHour === null || typeof draft.selectedStartHour === "number") {
          setSelectedStartHour(draft.selectedStartHour);
        }
        if (typeof draft.durationHours === "number") setDurationHours(draft.durationHours);
        if (typeof draft.nights === "number") setNights(draft.nights);
        if (typeof draft.guestsCount === "number") setGuestsCount(draft.guestsCount);
        if (typeof draft.specialRequests === "string") setSpecialRequests(draft.specialRequests);
        if (typeof draft.momoPhone === "string") setMomoPhone(draft.momoPhone);
        window.sessionStorage.removeItem(draftKey);
      }
    } catch {
      window.sessionStorage.removeItem(draftKey);
    }
    setDraftLoaded(true);
  }, [draftKey]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("resume") === "1") {
      setResumeRequested(true);
      params.delete("resume");
      const query = params.toString();
      window.history.replaceState(
        {},
        "",
        `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`
      );
    }
  }, []);

  useEffect(() => {
    if (!momoPhone && customer) {
      setMomoPhone(customer.whatsapp_number || customer.phone || "");
    }
  }, [customer, momoPhone]);

  const loadAvailability = useCallback(
    async (dateStr: string, monthStr: string) => {
      setLoadingAvail(true);
      setAvailError(null);
      try {
        const res = await roomzaApi.getAvailability(property.slug, dateStr, monthStr);
        setAvailability(res);
      } catch (err) {
        setAvailError(err instanceof Error ? err.message : "Could not load live availability.");
      } finally {
        setLoadingAvail(false);
      }
    },
    [property.slug]
  );

  useEffect(() => {
    if (!draftLoaded) return;
    loadAvailability(selectedDate, activeMonth);
  }, [selectedDate, activeMonth, draftLoaded, loadAvailability]);

  // Reset slot if selected slot is no longer available after date change
  useEffect(() => {
    if (!availability) return;
    if (selectedStartHour !== null) {
      const slot = availability.hourly_slots.find((s) => s.hour === selectedStartHour);
      if (!slot || !slot.available) {
        setSelectedStartHour(null);
      } else if (durationHours > slot.max_consecutive_hours) {
        setDurationHours(Math.max(property.min_hours, slot.max_consecutive_hours));
      }
    }
  }, [availability, selectedStartHour, durationHours, property.min_hours]);

  const selectedSlot = useMemo(() => {
    if (!availability || selectedStartHour === null) return null;
    return availability.hourly_slots.find((s) => s.hour === selectedStartHour) || null;
  }, [availability, selectedStartHour]);

  const selectedDayInfo = useMemo(() => {
    return availability?.month_days.find((d) => d.date === selectedDate) || null;
  }, [availability, selectedDate]);

  // Compute Monday-first grid offset for activeMonth
  const calendarLeadingBlanks = useMemo(() => {
    const [y, m] = activeMonth.split("-").map(Number);
    const first = new Date(y, m - 1, 1);
    const jsDay = first.getDay(); // 0=Sun .. 6=Sat
    return jsDay === 0 ? 6 : jsDay - 1;
  }, [activeMonth]);

  const monthHeading = useMemo(() => {
    const [y, m] = activeMonth.split("-").map(Number);
    return new Intl.DateTimeFormat("en-US", { month: "long", year: "numeric" }).format(
      new Date(y, m - 1, 1)
    );
  }, [activeMonth]);

  function shiftMonth(delta: number) {
    const [y, m] = activeMonth.split("-").map(Number);
    const d = new Date(y, m - 1 + delta, 1);
    const nextMonth = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    setActiveMonth(nextMonth);
  }

  const totalPrice = useMemo(() => {
    if (bookingType === "HOURLY") {
      return parseFloat(property.hourly_rate) * durationHours;
    }
    return parseFloat(property.overnight_rate) * nights;
  }, [bookingType, property.hourly_rate, property.overnight_rate, durationHours, nights]);

  const selectionReady = useMemo(() => {
    if (bookingType === "HOURLY") {
      return selectedStartHour !== null && Boolean(selectedSlot?.available);
    }
    return Boolean(selectedDayInfo?.overnight_available);
  }, [bookingType, selectedStartHour, selectedSlot, selectedDayInfo]);

  const momoReady = momoPhone.replace(/\D/g, "").length >= 8;
  const canSubmit = selectionReady && momoReady && Boolean(customer?.can_book) && Boolean(accessToken);

  function saveDraft() {
    try {
      const draft: BookingDraft = {
        selectedDate,
        activeMonth,
        bookingType,
        selectedStartHour,
        durationHours,
        nights,
        guestsCount,
        specialRequests,
        momoPhone,
      };
      window.sessionStorage.setItem(draftKey, JSON.stringify(draft));
    } catch {
      // Ignore storage failures; sign in still works without resuming the draft.
    }
  }

  function goToAuth(path: "/login" | "/register") {
    saveDraft();
    const next = `${window.location.pathname}?resume=1`;
    router.push(`${path}?next=${encodeURIComponent(next)}`);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (authLoading) return;
    if (!customer) {
      setSubmitError(null);
      goToAuth("/login");
      return;
    }
    if (!customer.can_book) {
      setSubmitError(
        "Your ROOMZA identity verification must be completed before a booking can be held."
      );
      return;
    }
    if (!canSubmit || !accessToken) return;
    setSubmitting(true);
    setSubmitError(null);

    try {
      const booking = await roomzaApi.createBooking(
        {
          property_slug: property.slug,
          booking_type: bookingType,
          date: selectedDate,
          start_hour: bookingType === "HOURLY" ? selectedStartHour! : undefined,
          duration_hours: bookingType === "HOURLY" ? durationHours : undefined,
          nights: bookingType === "OVERNIGHT" ? nights : undefined,
          guests_count: guestsCount,
          special_requests: specialRequests,
        },
        accessToken
      );
      const initiated = await roomzaApi.initiateMomoPayment(
        {
          access_token: booking.access_token,
          phone: momoPhone.trim(),
        },
        accessToken
      );
      setCheckout({ booking: initiated.booking, payment: initiated.payment });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        goToAuth("/login");
        return;
      }
      const message =
        err instanceof ApiError
          ? err.message
          : "Could not complete reservation. Please try again.";
      setSubmitError(message);
      await loadAvailability(selectedDate, activeMonth);
    } finally {
      setSubmitting(false);
    }
  }

  useEffect(() => {
    if (!resumeRequested || !draftLoaded || autoSubmittedRef.current) return;
    if (authLoading) return;
    if (!customer || !customer.can_book) {
      setResumeRequested(false);
      return;
    }
    if (loadingAvail) return;
    if (selectionReady && !momoReady) {
      setResumeRequested(false);
      return;
    }
    if (!canSubmit) return;
    autoSubmittedRef.current = true;
    setResumeRequested(false);
    formRef.current?.requestSubmit();
  }, [
    resumeRequested,
    draftLoaded,
    authLoading,
    customer,
    canSubmit,
    loadingAvail,
    selectionReady,
    momoReady,
  ]);

  const verificationCopy = useMemo(() => {
    if (!customer || customer.can_book) return null;
    if (customer.identity_status === "FAILED") {
      return {
        title: "Identity verification not completed",
        body: "We could not verify the details provided. Message ROOMZA on WhatsApp so our team can help you submit a new verification.",
      };
    }
    if (customer.identity_status === "MANUAL_REVIEW") {
      return {
        title: "Awaiting verification review",
        body: "Your documents were received securely and are awaiting ROOMZA review. We will update you on WhatsApp once complete.",
      };
    }
    if (customer.identity_status === "PENDING") {
      return {
        title: "Identity verification in progress",
        body: "Your documents are being verified securely. Booking unlocks automatically once verification is complete.",
      };
    }
    return {
      title: "Identity verification required",
      body: "Complete ROOMZA identity verification through the secure WhatsApp registration link before placing a booking.",
    };
  }, [customer]);

  async function handlePaymentPanelReset() {
    setCheckout(null);
    setSubmitError(null);
    autoSubmittedRef.current = false;
    await loadAvailability(selectedDate, activeMonth);
  }

  if (checkout) {
    return (
      <MomoPaymentPanel
        booking={checkout.booking}
        payment={checkout.payment}
        accessToken={accessToken}
        onRetry={handlePaymentPanelReset}
      />
    );
  }

  return (
    <form
      ref={formRef}
      onSubmit={handleSubmit}
      className="rounded-3xl border border-navy-900/12 bg-white p-6 sm:p-8 shadow-luxury space-y-7"
    >
      {/* Header & Pricing Summary */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-navy-900/10 pb-5">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.24em] text-gold-600">
            Live Online Reservation
          </p>
          <h2 className="mt-1 font-serif text-2xl sm:text-3xl font-semibold text-navy-900">
            Check Availability & Book
          </h2>
        </div>
        <div className="text-right">
          <p className="text-xs text-navy-600">Selected Total</p>
          <p className="font-serif text-3xl font-bold text-navy-900">
            {formatSZL(totalPrice)}
          </p>
        </div>
      </div>

      {/* Step 1: Booking Type */}
      <div>
        <label className="text-xs font-semibold uppercase tracking-[0.18em] text-navy-700">
          1. Choose Stay Format
        </label>
        <div className="mt-2.5 grid grid-cols-2 gap-3">
          <button
            type="button"
            disabled={!property.allows_hourly}
            onClick={() => setBookingType("HOURLY")}
            className={`flex flex-col items-start rounded-2xl border p-4 text-left transition ${
              bookingType === "HOURLY"
                ? "border-navy-900 bg-navy-900 text-white shadow-md"
                : "border-navy-900/15 bg-alabaster-50 text-navy-900 hover:border-gold-400"
            } disabled:opacity-40`}
          >
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-gold-400">
              <Clock className="h-4 w-4" />
              Hourly Stay
            </div>
            <p className="mt-1.5 text-lg font-bold">
              {formatSZL(property.hourly_rate)}
              <span className="text-xs font-normal opacity-75"> / hour</span>
            </p>
            <p className="mt-0.5 text-[11px] opacity-70">
              {property.min_hours}–{property.max_hours} hours flexible window
            </p>
          </button>

          <button
            type="button"
            disabled={!property.allows_overnight}
            onClick={() => setBookingType("OVERNIGHT")}
            className={`flex flex-col items-start rounded-2xl border p-4 text-left transition ${
              bookingType === "OVERNIGHT"
                ? "border-navy-900 bg-navy-900 text-white shadow-md"
                : "border-navy-900/15 bg-alabaster-50 text-navy-900 hover:border-gold-400"
            } disabled:opacity-40`}
          >
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-gold-400">
              <Moon className="h-4 w-4" />
              Overnight Stay
            </div>
            <p className="mt-1.5 text-lg font-bold">
              {formatSZL(property.overnight_rate)}
              <span className="text-xs font-normal opacity-75"> / night</span>
            </p>
            <p className="mt-0.5 text-[11px] opacity-70">19:00 check-in · 07:00 check-out</p>
          </button>
        </div>
      </div>

      {/* Step 2: Live Calendar Availability */}
      <div>
        <div className="flex items-center justify-between">
          <label className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.18em] text-navy-700">
            <Calendar className="h-4 w-4 text-gold-600" />
            2. Select Date ({monthHeading})
          </label>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => shiftMonth(-1)}
              className="flex h-8 w-8 items-center justify-center rounded-full border border-navy-900/15 hover:bg-alabaster-100"
              aria-label="Previous month"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => shiftMonth(1)}
              className="flex h-8 w-8 items-center justify-center rounded-full border border-navy-900/15 hover:bg-alabaster-100"
              aria-label="Next month"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="mt-3 rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4">
          <div className="grid grid-cols-7 gap-1.5 text-center text-[11px] font-semibold text-navy-500 mb-2">
            {WEEKDAYS.map((w) => (
              <div key={w}>{w}</div>
            ))}
          </div>

          {loadingAvail && !availability ? (
            <div className="py-10 flex items-center justify-center gap-2 text-sm text-navy-600">
              <Loader2 className="h-4 w-4 animate-spin text-gold-500" />
              Checking live availability...
            </div>
          ) : (
            <div className="grid grid-cols-7 gap-1.5">
              {Array.from({ length: calendarLeadingBlanks }).map((_, i) => (
                <div key={`blank-${i}`} />
              ))}
              {availability?.month_days.map((day) => {
                const isSelected = day.date === selectedDate;
                const modeAvailable =
                  bookingType === "HOURLY" ? day.hourly_available : day.overnight_available;
                const disabled = day.is_past || !modeAvailable;

                return (
                  <button
                    key={day.date}
                    type="button"
                    disabled={day.is_past}
                    onClick={() => setSelectedDate(day.date)}
                    title={
                      day.is_past
                        ? "Past date"
                        : modeAvailable
                        ? `${day.available_hourly_slots} hourly slots open`
                        : "Unavailable for selected stay mode"
                    }
                    className={`relative flex flex-col items-center justify-center rounded-xl py-2 text-xs font-semibold transition ${
                      isSelected
                        ? "bg-navy-900 text-white ring-2 ring-gold-400"
                        : disabled
                        ? "bg-navy-900/5 text-navy-900/30 cursor-not-allowed line-through"
                        : "bg-white text-navy-900 border border-navy-900/10 hover:border-gold-400"
                    }`}
                  >
                    <span>{day.day}</span>
                    {!day.is_past && (
                      <span
                        className={`mt-0.5 h-1.5 w-1.5 rounded-full ${
                          modeAvailable
                            ? day.status === "partial"
                              ? "bg-amber-400"
                              : "bg-emerald-500"
                            : "bg-rose-400"
                        }`}
                      />
                    )}
                  </button>
                );
              })}
            </div>
          )}

          <div className="mt-3 flex flex-wrap items-center gap-4 text-[11px] text-navy-600 pt-3 border-t border-navy-900/10">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-emerald-500" /> Available
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-amber-400" /> Partial slots
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-rose-400" /> Booked
            </span>
          </div>
        </div>
      </div>

      {availError && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-700 flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          {availError}
        </div>
      )}

      {/* Step 3: Time Slot / Nights */}
      {bookingType === "HOURLY" ? (
        <div className="space-y-4">
          <label className="block text-xs font-semibold uppercase tracking-[0.18em] text-navy-700">
            3. Select Check-In Time ({selectedDate})
          </label>
          <div className="grid grid-cols-3 sm:grid-cols-5 gap-2">
            {availability?.hourly_slots.map((slot) => {
              const active = selectedStartHour === slot.hour;
              return (
                <button
                  key={slot.hour}
                  type="button"
                  disabled={!slot.available}
                  onClick={() => {
                    setSelectedStartHour(slot.hour);
                    if (durationHours > slot.max_consecutive_hours) {
                      setDurationHours(Math.max(property.min_hours, slot.max_consecutive_hours));
                    }
                  }}
                  className={`rounded-xl py-2.5 px-2 text-xs font-semibold transition border ${
                    active
                      ? "border-gold-400 bg-navy-900 text-gold-300 shadow"
                      : slot.available
                      ? "border-navy-900/10 bg-alabaster-50 text-navy-900 hover:border-gold-400"
                      : "border-transparent bg-navy-900/5 text-navy-900/30 line-through cursor-not-allowed"
                  }`}
                >
                  {slot.label}
                </button>
              );
            })}
          </div>

          {selectedSlot && selectedSlot.available && (
            <motion.div
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              className="rounded-2xl border border-gold-400/30 bg-gold-400/10 p-4"
            >
              <div className="flex items-center justify-between text-xs font-semibold text-navy-900">
                <span>Duration (hours)</span>
                <span>
                  {selectedSlot.label} →{" "}
                  {String(selectedSlot.hour + durationHours).padStart(2, "0")}:00
                </span>
              </div>
              <div className="mt-2.5 flex flex-wrap gap-2">
                {Array.from(
                  { length: selectedSlot.max_consecutive_hours - property.min_hours + 1 },
                  (_, i) => property.min_hours + i
                ).map((hrs) => (
                  <button
                    key={hrs}
                    type="button"
                    onClick={() => setDurationHours(hrs)}
                    className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                      durationHours === hrs
                        ? "bg-navy-900 text-gold-300"
                        : "bg-white text-navy-800 border border-navy-900/10"
                    }`}
                  >
                    {hrs} hr{hrs > 1 ? "s" : ""} ·{" "}
                    {formatSZL(parseFloat(property.hourly_rate) * hrs)}
                  </button>
                ))}
              </div>
            </motion.div>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          <label className="block text-xs font-semibold uppercase tracking-[0.18em] text-navy-700">
            3. Overnight Duration
          </label>
          {selectedDayInfo && !selectedDayInfo.overnight_available ? (
            <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900">
              Overnight check-in on {selectedDate} is unavailable due to an existing reservation.
              Please pick an available green date or switch to Hourly Stay.
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4">
              <div>
                <p className="text-sm font-semibold text-navy-900">Number of Nights</p>
                <p className="text-xs text-navy-600">
                  Check-in {selectedDate} at 19:00 · Check-out 07:00
                </p>
              </div>
              <div className="flex items-center gap-2">
                {[1, 2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setNights(n)}
                    className={`h-10 w-10 rounded-xl text-xs font-bold transition ${
                      nights === n
                        ? "bg-navy-900 text-gold-300"
                        : "bg-white text-navy-900 border border-navy-900/15"
                    }`}
                  >
                    {n}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Step 4: Customer Account */}
      <div className="space-y-4 border-t border-navy-900/10 pt-5">
        <div className="flex items-center justify-between gap-3">
          <label className="text-xs font-semibold uppercase tracking-[0.18em] text-navy-700">
            4. Customer Account
          </label>
          <div className="flex items-center gap-2 text-xs text-navy-700">
            <Users className="h-3.5 w-3.5 text-gold-600" />
            <span>Guests:</span>
            <select
              value={guestsCount}
              onChange={(e) => setGuestsCount(Number(e.target.value))}
              className="rounded-lg border border-navy-900/15 bg-alabaster-50 px-2 py-1 text-xs font-semibold"
            >
              {Array.from({ length: property.max_guests }, (_, i) => i + 1).map((g) => (
                <option key={g} value={g}>
                  {g}
                </option>
              ))}
            </select>
          </div>
        </div>

        {authLoading && !customer ? (
          <div className="flex items-center gap-2 rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs text-navy-700">
            <Loader2 className="h-4 w-4 animate-spin text-gold-500" />
            Checking your ROOMZA account...
          </div>
        ) : !customer ? (
          <div className="rounded-2xl border border-gold-400/45 bg-gradient-to-br from-gold-400/10 via-alabaster-50 to-white p-5 space-y-3">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-navy-900 text-gold-300">
                <LogIn className="h-4 w-4" />
              </div>
              <div>
                <p className="text-sm font-semibold text-navy-900">
                  Sign in or create a ROOMZA account to book
                </p>
                <p className="mt-1 text-xs leading-relaxed text-navy-700">
                  One secure customer account is required for bookings and MTN MoMo payment. Your
                  selected date, time, duration and guest count are saved and resume automatically
                  after sign in.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2.5">
              <button
                type="button"
                onClick={() => goToAuth("/login")}
                className="inline-flex items-center gap-2 rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 transition hover:bg-navy-800"
              >
                <LogIn className="h-3.5 w-3.5" />
                Sign In
              </button>
              <button
                type="button"
                onClick={() => goToAuth("/register")}
                className="inline-flex items-center gap-2 rounded-xl border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-800 transition hover:border-gold-400"
              >
                <UserPlus className="h-3.5 w-3.5 text-gold-600" />
                Create Account
              </button>
            </div>
          </div>
        ) : customer.can_book ? (
          <div className="rounded-2xl border border-emerald-300/70 bg-emerald-50 p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-600 text-white">
                  <ShieldCheck className="h-5 w-5" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-emerald-950">
                    Booking as {customer.full_name}
                  </p>
                  <p className="mt-0.5 text-xs text-emerald-800">
                    {customer.email}
                    {customer.phone ? ` · ${customer.phone}` : ""}
                  </p>
                  <p className="mt-1 text-[11px] font-semibold uppercase tracking-wider text-emerald-700">
                    Verified ROOMZA customer
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={logout}
                className="shrink-0 text-[11px] font-semibold uppercase tracking-wider text-emerald-800 underline hover:text-emerald-950"
              >
                Sign out
              </button>
            </div>
          </div>
        ) : (
          <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-500 text-white">
                  <Clock3 className="h-5 w-5" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-amber-950">
                    {verificationCopy?.title || "Identity verification required"}
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-amber-900">
                    {verificationCopy?.body}
                  </p>
                  <p className="mt-1.5 text-[11px] text-amber-800">
                    Signed in as {customer.email} · Status:{" "}
                    <strong>{customer.identity_status.replace("_", " ")}</strong>
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={logout}
                className="shrink-0 text-[11px] font-semibold uppercase tracking-wider text-amber-900 underline hover:text-amber-950"
              >
                Sign out
              </button>
            </div>
          </div>
        )}

        <textarea
          rows={2}
          placeholder="Optional arrival notes or special requests..."
          value={specialRequests}
          onChange={(e) => setSpecialRequests(e.target.value)}
          className="w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm text-navy-900 focus:border-gold-400 focus:outline-none"
        />
      </div>

      {/* Step 5: Payment Method */}
      <div className="space-y-3 border-t border-navy-900/10 pt-5">
        <label className="text-xs font-semibold uppercase tracking-[0.18em] text-navy-700">
          5. Payment Method
        </label>
        <div className="rounded-2xl border-2 border-gold-400 bg-navy-900 p-4 text-white shadow-md space-y-3">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gold-400 text-navy-950">
                <Smartphone className="h-5 w-5" />
              </div>
              <div>
                <p className="text-sm font-semibold">MTN Mobile Money (MoMo)</p>
                <p className="text-[11px] text-white/65">Secure Request to Pay · Eswatini</p>
              </div>
            </div>
            <span className="rounded-full border border-emerald-400/40 bg-emerald-500/20 px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-emerald-300">
              Selected
            </span>
          </div>
          <div>
            <label className="text-[11px] font-semibold uppercase tracking-wider text-white/70">
              MTN MoMo Phone Number
            </label>
            <input
              type="tel"
              placeholder="+268 76XX XXXX"
              value={momoPhone}
              onChange={(e) => setMomoPhone(e.target.value)}
              className="mt-1.5 w-full rounded-xl border border-white/15 bg-navy-950 px-4 py-3 font-mono text-sm text-white placeholder-white/35 focus:border-gold-400 focus:outline-none"
            />
            <p className="mt-2 text-[11px] leading-relaxed text-white/60">
              We will send a payment approval prompt to this number. Approve it on your phone to confirm your
              suite. You will be charged {formatSZL(totalPrice)}.
            </p>
          </div>
        </div>
      </div>

      {submitError && (
        <div className="rounded-2xl border border-rose-300 bg-rose-50 p-4 text-xs text-rose-800 flex items-start gap-2.5">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{submitError}</span>
        </div>
      )}

      <button
        type="submit"
        disabled={
          !selectionReady ||
          submitting ||
          authLoading ||
          Boolean(customer && !customer.can_book) ||
          Boolean(customer?.can_book && !momoReady)
        }
        className="flex w-full items-center justify-center gap-2.5 rounded-2xl bg-gradient-to-r from-navy-900 via-navy-800 to-navy-900 px-6 py-4 text-sm font-semibold uppercase tracking-wider text-gold-300 shadow-luxury transition hover:brightness-110 disabled:opacity-45 disabled:cursor-not-allowed"
      >
        {authLoading && !customer ? (
          <>
            <Loader2 className="h-4 w-4 animate-spin" />
            Checking your account...
          </>
        ) : submitting ? (
          <>
            <Loader2 className="h-4 w-4 animate-spin" />
            Sending MoMo Payment Request...
          </>
        ) : !customer ? (
          <>
            <LogIn className="h-4 w-4" />
            Sign In or Register to Book
          </>
        ) : !customer.can_book ? (
          <>
            <Clock3 className="h-4 w-4" />
            Identity Verification Required
          </>
        ) : (
          <>
            <Smartphone className="h-4 w-4" />
            Pay with MTN MoMo · {formatSZL(totalPrice)}
          </>
        )}
      </button>

      <div className="flex items-start gap-2.5 rounded-2xl bg-alabaster-100 p-3.5 text-[11px] leading-relaxed text-navy-700">
        <ShieldCheck className="h-4 w-4 shrink-0 text-gold-600 mt-0.5" />
        <span>
          <strong className="text-navy-900">Access Password Security:</strong> Your unique
          smart-lock PIN is withheld until ROOMZA confirms your booking, preventing
          unauthorized access.
        </span>
      </div>
    </form>
  );
}
