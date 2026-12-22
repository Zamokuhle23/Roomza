"use client";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { CalendarSearch, Clock, KeyRound, ShieldCheck, Sparkles, Zap } from "lucide-react";
import { useEffect, useRef } from "react";

gsap.registerPlugin(ScrollTrigger);

const pillars = [
  {
    icon: Clock,
    title: "Flexible Booking Durations",
    description:
      "Pay only for the hours you need from E50/hour, or unwind overnight from E200/night with generous check-in windows.",
    tag: "Hourly & Overnight",
  },
  {
    icon: CalendarSearch,
    title: "Real-Time Online Availability",
    description:
      "Every date and hourly slot syncs live with our reservation engine—zero guesswork and zero double bookings.",
    tag: "Live Sync",
  },
  {
    icon: KeyRound,
    title: "Convenient Keyless Access",
    description:
      "Receive a verified suite access password and entry instructions once confirmed, engineered for future smart-lock automation.",
    tag: "Smart PIN",
  },
  {
    icon: Sparkles,
    title: "Comfortable Boutique Suites",
    description:
      "Hotel-grade crisp linens, quiet acoustic privacy, climate control, and fast fiber Wi-Fi tailored for rest or focused work.",
    tag: "Luxury Standard",
  },
  {
    icon: Zap,
    title: "Simple Reservation Flow",
    description:
      "Select your suite, choose your hours or nights, enter your contact details, and receive your booking pass in under a minute.",
    tag: "60-Second Booking",
  },
];

export function WhyRoomzaSection() {
  const ref = useRef<HTMLElement>(null);

  useEffect(() => {
    const ctx = gsap.context(() => {
      gsap.from(".why-card", {
        y: 28,
        opacity: 0,
        duration: 0.7,
        stagger: 0.1,
        ease: "power2.out",
        scrollTrigger: {
          trigger: ref.current,
          start: "top 75%",
          once: true,
        },
      });
    }, ref);
    return () => ctx.revert();
  }, []);

  return (
    <section ref={ref} className="relative overflow-hidden bg-navy-900 py-24 sm:py-28 text-white">
      <div className="pointer-events-none absolute -top-40 right-0 h-96 w-96 rounded-full bg-gold-400/10 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-40 left-0 h-96 w-96 rounded-full bg-blue-500/10 blur-3xl" />

      <div className="relative z-10 mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="grid gap-12 lg:grid-cols-12 items-start">
          <div className="lg:col-span-5 lg:sticky lg:top-28">
            <p className="text-xs font-semibold uppercase tracking-[0.28em] text-gold-300">
              The ROOMZA Standard
            </p>
            <h2 className="mt-3 font-serif text-4xl font-semibold leading-tight sm:text-5xl">
              Why Discerning Guests Choose{" "}
              <span className="gold-gradient-text italic font-normal">ROOMZA</span>
            </h2>
            <p className="mt-5 text-sm leading-relaxed text-white/75 sm:text-base">
              We reimagined short-stay hospitality in Eswatini—combining boutique luxury
              interiors with smart digital access and honest, accessible pricing.
            </p>

            <div className="mt-8 rounded-3xl border border-gold-400/25 bg-navy-800/70 p-6 backdrop-blur-md">
              <div className="flex items-center gap-3">
                <ShieldCheck className="h-6 w-6 text-gold-400" />
                <div>
                  <p className="text-sm font-semibold text-white">
                    Verified Privacy & Security
                  </p>
                  <p className="text-xs text-white/65">
                    Access codes are never exposed publicly and unlock only upon confirmation.
                  </p>
                </div>
              </div>
            </div>
          </div>

          <div className="lg:col-span-7 grid gap-5 sm:grid-cols-2">
            {pillars.map((item, idx) => {
              const Icon = item.icon;
              return (
                <div
                  key={item.title}
                  className={`why-card rounded-3xl border border-white/10 bg-navy-800/60 p-7 backdrop-blur-md transition hover:border-gold-400/45 ${
                    idx === 4 ? "sm:col-span-2" : ""
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gold-400/15 text-gold-300">
                      <Icon className="h-5 w-5" />
                    </div>
                    <span className="rounded-full border border-gold-400/25 px-3 py-1 text-[10px] font-semibold uppercase tracking-widest text-gold-200">
                      {item.tag}
                    </span>
                  </div>
                  <h3 className="mt-5 font-serif text-2xl font-semibold text-white">
                    {item.title}
                  </h3>
                  <p className="mt-2.5 text-sm leading-relaxed text-white/70">
                    {item.description}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
