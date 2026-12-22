"use client";

import { motion, useMotionValue, useSpring, useTransform } from "framer-motion";
import { CheckCircle2, Clock, KeyRound, Lock, ShieldCheck, Smartphone, XCircle } from "lucide-react";
import type { BookingPublic, BookingStatus } from "@/types/roomza";
import { formatDateTimeRange, formatSZL } from "@/lib/format";

function statusLabel(status: BookingStatus): string {
  switch (status) {
    case "HOLD":
      return "Awaiting MoMo Payment";
    case "PENDING":
      return "Pending Confirmation";
    case "CONFIRMED":
      return "Confirmed";
    case "COMPLETED":
      return "Completed";
    case "CANCELLED":
      return "Cancelled";
    case "EXPIRED":
      return "Expired";
    default:
      return status;
  }
}

export function AccessPass3D({ booking }: { booking: BookingPublic }) {
  const x = useMotionValue(0);
  const y = useMotionValue(0);

  const rotateX = useSpring(useTransform(y, [-0.5, 0.5], [10, -10]), {
    stiffness: 180,
    damping: 22,
  });
  const rotateY = useSpring(useTransform(x, [-0.5, 0.5], [-12, 12]), {
    stiffness: 180,
    damping: 22,
  });

  function handleMouseMove(e: React.MouseEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    x.set((e.clientX - rect.left) / rect.width - 0.5);
    y.set((e.clientY - rect.top) / rect.height - 0.5);
  }

  function handleMouseLeave() {
    x.set(0);
    y.set(0);
  }

  const isConfirmed = booking.status === "CONFIRMED" || booking.status === "COMPLETED";
  const isAwaitingPayment = booking.status === "HOLD" || booking.status === "PENDING";
  const isInactive = booking.status === "CANCELLED" || booking.status === "EXPIRED";
  const hasPassword = isConfirmed && Boolean(booking.access_password);

  return (
    <div style={{ perspective: 1200 }} className="w-full max-w-xl mx-auto">
      <motion.div
        onMouseMove={handleMouseMove}
        onMouseLeave={handleMouseLeave}
        style={{ rotateX, rotateY, transformStyle: "preserve-3d" }}
        className={`relative overflow-hidden rounded-3xl p-7 sm:p-8 text-white shadow-luxury border transition-colors ${
          hasPassword
            ? "bg-gradient-to-br from-navy-900 via-navy-800 to-navy-950 border-gold-400/50"
            : "bg-gradient-to-br from-navy-900 via-navy-800 to-navy-950 border-white/15"
        }`}
      >
        {/* Specular ambient glow */}
        <div className="pointer-events-none absolute -top-24 -right-24 h-64 w-64 rounded-full bg-gold-400/15 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 -left-24 h-56 w-56 rounded-full bg-blue-500/10 blur-3xl" />

        <div className="relative z-10 flex items-start justify-between gap-4">
          <div>
            <p className="text-[11px] uppercase tracking-[0.28em] text-gold-300">
              ROOMZA Digital Suite Key
            </p>
            <h3 className="mt-1 font-serif text-2xl sm:text-3xl font-semibold text-white">
              {booking.property.title}
            </h3>
            <p className="mt-0.5 text-xs text-white/65">
              {booking.property.location.name} · {booking.property.address_hint || booking.property.location.region}
            </p>
          </div>

          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-right ${
              isConfirmed
                ? "bg-emerald-500/20 text-emerald-300 border border-emerald-400/30"
                : isInactive
                ? "bg-rose-500/20 text-rose-300 border border-rose-400/30"
                : "bg-gold-400/20 text-gold-200 border border-gold-400/35"
            }`}
          >
            {isConfirmed ? (
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
            ) : isInactive ? (
              <XCircle className="h-3.5 w-3.5 shrink-0" />
            ) : isAwaitingPayment ? (
              <Smartphone className="h-3.5 w-3.5 shrink-0" />
            ) : (
              <Clock className="h-3.5 w-3.5 shrink-0" />
            )}
            {statusLabel(booking.status)}
          </span>
        </div>

        <div className="relative z-10 mt-6 grid grid-cols-2 gap-4 rounded-2xl border border-white/10 bg-white/5 p-4 text-xs">
          <div>
            <span className="text-white/50 uppercase tracking-wider">Reference</span>
            <p className="mt-1 font-mono text-base font-semibold text-gold-300">
              {booking.reference}
            </p>
          </div>
          <div>
            <span className="text-white/50 uppercase tracking-wider">Total Stay</span>
            <p className="mt-1 text-base font-semibold text-white">
              {formatSZL(booking.total_price)}{" "}
              <span className="text-xs font-normal text-white/60">
                ({booking.booking_type === "HOURLY" ? `${booking.duration_hours} hrs` : `${booking.nights} night(s)`})
              </span>
            </p>
          </div>
          <div className="col-span-2 border-t border-white/10 pt-3">
            <span className="text-white/50 uppercase tracking-wider">Schedule</span>
            <p className="mt-1 text-sm font-medium text-white/90">
              {formatDateTimeRange(booking.start_datetime, booking.end_datetime)}
            </p>
          </div>
        </div>

        {/* Access Password Reveal Box */}
        <div className="relative z-10 mt-6">
          {hasPassword ? (
            <div className="rounded-2xl border border-gold-400/45 bg-gradient-to-r from-gold-400/15 via-gold-300/10 to-transparent p-5">
              <div className="flex items-center justify-between gap-4">
                <div className="flex items-center gap-2.5 text-gold-300">
                  <KeyRound className="h-5 w-5" />
                  <span className="text-xs font-semibold uppercase tracking-[0.22em]">
                    Verified Smart Access PIN
                  </span>
                </div>
                <ShieldCheck className="h-4 w-4 text-emerald-300" />
              </div>
              <p className="mt-3 font-mono text-3xl sm:text-4xl font-bold tracking-[0.3em] text-white">
                {booking.access_password}
              </p>
              {booking.access_instructions && (
                <p className="mt-3 text-xs leading-relaxed text-white/80">
                  {booking.access_instructions}
                </p>
              )}
            </div>
          ) : (
            <div className="rounded-2xl border border-white/15 bg-navy-950/70 p-5 flex items-start gap-3.5">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gold-400/15 text-gold-300">
                <Lock className="h-5 w-5" />
              </div>
              <div>
                <p className="text-sm font-semibold text-white">
                  {booking.status === "HOLD"
                    ? "Payment Pending — Temporary Hold"
                    : booking.status === "EXPIRED"
                    ? "Reservation Hold Expired"
                    : booking.status === "CANCELLED"
                    ? "Reservation Cancelled"
                    : "Access Password Pending Confirmation"}
                </p>
                <p className="mt-1 text-xs leading-relaxed text-white/65">
                  {booking.status === "HOLD"
                    ? `Complete your payment of ${formatSZL(booking.total_price)} via MTN MoMo${
                        booking.hold_expires_at
                          ? ` before ${new Date(booking.hold_expires_at).toLocaleTimeString([], {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}`
                          : ""
                      } to confirm your suite and unlock your smart access PIN.`
                    : booking.status === "EXPIRED"
                    ? "This temporary hold expired before payment was confirmed and the suite has been released. Start a new booking to secure it."
                    : booking.status === "CANCELLED"
                    ? "This reservation has been cancelled and suite access is deactivated. If a payment was taken, our team will contact you regarding a refund."
                    : "For security, your unique door access PIN and entry instructions are released immediately after your MTN MoMo payment is verified and ROOMZA confirms your reservation."}
                </p>
              </div>
            </div>
          )}
        </div>
      </motion.div>
    </div>
  );
}
