"use client";

import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, CheckCircle2, MapPin } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import type { Location } from "@/types/roomza";

export function LocationsSection({ locations }: { locations: Location[] }) {
  const [activeSlug, setActiveSlug] = useState(locations[0]?.slug || "ngwane-park");
  const active = locations.find((l) => l.slug === activeSlug) || locations[0];

  return (
    <section id="locations" className="bg-alabaster-50 py-24 sm:py-28">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="text-center max-w-2xl mx-auto">
          <p className="text-xs font-semibold uppercase tracking-[0.28em] text-gold-600">
            Eswatini Presence
          </p>
          <h2 className="mt-3 font-serif text-4xl font-semibold text-navy-900 sm:text-5xl">
            Strategic Neighbourhoods
          </h2>
          <p className="mt-4 text-sm leading-relaxed text-navy-700/75 sm:text-base">
            Positioned along Eswatini’s primary residential and commercial corridors—select an
            area to inspect local highlights and reserve nearby suites.
          </p>
        </div>

        {/* Interactive Location Selector Pills */}
        <div className="mt-12 flex flex-wrap justify-center gap-3">
          {locations.map((loc) => {
            const isSelected = loc.slug === active?.slug;
            return (
              <button
                key={loc.slug}
                type="button"
                onClick={() => setActiveSlug(loc.slug)}
                className={`inline-flex items-center gap-2 rounded-full px-5 py-3 text-sm font-medium transition-all ${
                  isSelected
                    ? "bg-navy-900 text-white shadow-luxury ring-2 ring-gold-400/60"
                    : "bg-white text-navy-800 border border-navy-900/10 hover:border-gold-400/50"
                }`}
              >
                <MapPin
                  className={`h-4 w-4 ${isSelected ? "text-gold-400" : "text-navy-500"}`}
                />
                {loc.name}
                <span
                  className={`ml-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                    isSelected
                      ? "bg-gold-400 text-navy-950"
                      : "bg-alabaster-100 text-navy-700"
                  }`}
                >
                  {loc.property_count}
                </span>
              </button>
            );
          })}
        </div>

        {/* Selected Location Showcase Card */}
        {active && (
          <AnimatePresence mode="wait">
            <motion.div
              key={active.slug}
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -12 }}
              transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
              className="mt-10 overflow-hidden rounded-3xl border border-navy-900/10 bg-white shadow-luxury grid lg:grid-cols-12"
            >
              <div className="lg:col-span-7 p-8 sm:p-12 flex flex-col justify-between">
                <div>
                  <span className="inline-flex items-center gap-2 rounded-full bg-alabaster-100 px-3.5 py-1 text-xs font-semibold uppercase tracking-widest text-gold-600">
                    {active.region}
                  </span>
                  <h3 className="mt-4 font-serif text-3xl sm:text-4xl font-semibold text-navy-900">
                    {active.name}
                  </h3>
                  <p className="mt-2 text-base font-medium text-navy-700">
                    {active.tagline}
                  </p>
                  <p className="mt-4 text-sm leading-relaxed text-navy-700/75">
                    {active.description}
                  </p>

                  <div className="mt-6 flex flex-wrap gap-3">
                    {(active.highlights || []).map((h) => (
                      <span
                        key={h}
                        className="inline-flex items-center gap-1.5 rounded-full border border-navy-900/10 bg-alabaster-50 px-3.5 py-1.5 text-xs font-medium text-navy-800"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5 text-gold-500" />
                        {h}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="mt-8 pt-6 border-t border-navy-900/10 flex flex-wrap items-center justify-between gap-4">
                  <p className="text-sm text-navy-700">
                    <strong className="text-navy-900">{active.property_count}</strong> active
                    suite{active.property_count === 1 ? "" : "s"} available for online booking
                  </p>
                  <Link
                    href={`/properties?location=${active.slug}`}
                    className="group inline-flex items-center gap-2 rounded-full bg-navy-900 px-6 py-3 text-xs font-semibold uppercase tracking-wider text-white transition hover:bg-gold-400 hover:text-navy-950"
                  >
                    Explore {active.name} Suites
                    <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
                  </Link>
                </div>
              </div>

              {/* Architectural Corridor Radar Visual */}
              <div className="lg:col-span-5 relative min-h-[280px] bg-navy-900 p-8 text-white flex flex-col justify-between overflow-hidden">
                <div className="pointer-events-none absolute inset-0 opacity-20 bg-[radial-gradient(#D4AF37_1px,transparent_1px)] [background-size:20px_20px]" />
                <div className="relative z-10 flex items-center justify-between text-xs text-gold-300 uppercase tracking-[0.2em]">
                  <span>Manzini – Matsapha Corridor</span>
                  <span className="font-mono">
                    {active.latitude ? `${active.latitude}, ${active.longitude}` : "Eswatini"}
                  </span>
                </div>

                <div className="relative z-10 my-auto py-8 flex items-center justify-center">
                  <div className="relative flex h-44 w-44 items-center justify-center rounded-full border border-gold-400/30">
                    <div className="h-28 w-28 rounded-full border border-gold-400/45 flex items-center justify-center">
                      <div className="h-14 w-14 rounded-full bg-gold-400/20 border border-gold-400 flex items-center justify-center shadow-goldGlow">
                        <MapPin className="h-6 w-6 text-gold-300" />
                      </div>
                    </div>
                  </div>
                </div>

                <div className="relative z-10 flex items-center justify-between text-xs text-white/70 border-t border-white/10 pt-4">
                  <span>Flexible Hourly (E50/hr)</span>
                  <span>Overnight (E200/night)</span>
                </div>
              </div>
            </motion.div>
          </AnimatePresence>
        )}
      </div>
    </section>
  );
}
