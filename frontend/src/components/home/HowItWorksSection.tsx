"use client";

import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { CalendarCheck2, KeyRound, SearchCheck } from "lucide-react";
import { useEffect, useRef } from "react";

gsap.registerPlugin(ScrollTrigger);

const steps = [
  {
    number: "01",
    title: "Find your preferred accommodation",
    description:
      "Browse curated private suites across Ngwane Park, Fairview, Kwaluseni, Mhlaleni, and Mbikwakhe with transparent hourly and overnight rates.",
    icon: SearchCheck,
    detail: "Choose by area, amenities & capacity",
  },
  {
    number: "02",
    title: "Check availability online & book",
    description:
      "Inspect live date and hourly time-slot availability in real time, lock in your exact duration, and submit your reservation without double-booking risk.",
    icon: CalendarCheck2,
    detail: "Instant overlap protection & clear SZL pricing",
  },
  {
    number: "03",
    title: "Receive your access password & enter",
    description:
      "Once your booking is confirmed, retrieve your unique suite access PIN and discreet arrival instructions directly through your ROOMZA digital pass.",
    icon: KeyRound,
    detail: "Private keyless entry · No front-desk queues",
  },
];

export function HowItWorksSection() {
  const containerRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const ctx = gsap.context(() => {
      gsap.from(".how-step-card", {
        y: 36,
        opacity: 0,
        duration: 0.75,
        stagger: 0.14,
        ease: "power3.out",
        scrollTrigger: {
          trigger: containerRef.current,
          start: "top 78%",
          once: true,
        },
      });
    }, containerRef);
    return () => ctx.revert();
  }, []);

  return (
    <section
      id="how-it-works"
      ref={containerRef}
      className="relative bg-alabaster-50 py-24 sm:py-28"
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.28em] text-gold-600">
              Effortless Arrival
            </p>
            <h2 className="mt-3 font-serif text-4xl font-semibold text-navy-900 sm:text-5xl">
              How ROOMZA Works
            </h2>
          </div>
          <p className="max-w-md text-sm leading-relaxed text-navy-700/75">
            Designed around privacy and speed—go from choosing a suite to unlocking your
            door in three friction-free steps.
          </p>
        </div>

        <div className="mt-14 grid gap-7 md:grid-cols-3">
          {steps.map((step) => {
            const Icon = step.icon;
            return (
              <div
                key={step.number}
                className="how-step-card group relative overflow-hidden rounded-3xl border border-navy-900/10 bg-white p-8 shadow-[0_20px_50px_-24px_rgba(7,13,25,0.18)] transition-all duration-300 hover:-translate-y-1.5 hover:border-gold-400/50"
              >
                <div className="flex items-center justify-between">
                  <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-navy-900 text-gold-300 shadow-lg transition-transform duration-300 group-hover:scale-105">
                    <Icon className="h-6 w-6" />
                  </div>
                  <span className="font-serif text-5xl font-semibold text-navy-900/10 group-hover:text-gold-400/35 transition-colors">
                    {step.number}
                  </span>
                </div>

                <h3 className="mt-7 font-serif text-2xl font-semibold text-navy-900">
                  {step.title}
                </h3>
                <p className="mt-3 text-sm leading-relaxed text-navy-700/75">
                  {step.description}
                </p>
                <p className="mt-6 border-t border-navy-900/10 pt-4 text-xs font-semibold uppercase tracking-wider text-gold-600">
                  {step.detail}
                </p>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
