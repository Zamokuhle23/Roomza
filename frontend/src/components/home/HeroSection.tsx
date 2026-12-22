"use client";

import { motion } from "framer-motion";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { ArrowRight, Calendar, Clock, KeyRound, MapPin, Moon, Search, Sparkles } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { todayISO } from "@/lib/format";
import type { Location } from "@/types/roomza";

const HeroScene3D = dynamic(
  () => import("@/components/three/HeroScene3D").then((m) => m.HeroScene3D),
  { ssr: false }
);

gsap.registerPlugin(ScrollTrigger);

export function HeroSection({ locations }: { locations: Location[] }) {
  const router = useRouter();
  const sectionRef = useRef<HTMLElement>(null);
  const bgRef = useRef<HTMLDivElement>(null);

  const [selectedLocation, setSelectedLocation] = useState("all");
  const [stayMode, setStayMode] = useState<"HOURLY" | "OVERNIGHT">("HOURLY");
  const [selectedDate, setSelectedDate] = useState(todayISO());

  useEffect(() => {
    const ctx = gsap.context(() => {
      if (bgRef.current && sectionRef.current) {
        gsap.to(bgRef.current, {
          yPercent: 14,
          scale: 1.08,
          ease: "none",
          scrollTrigger: {
            trigger: sectionRef.current,
            start: "top top",
            end: "bottom top",
            scrub: true,
          },
        });
      }
    }, sectionRef);
    return () => ctx.revert();
  }, []);

  function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    const sp = new URLSearchParams();
    if (selectedLocation !== "all") sp.set("location", selectedLocation);
    sp.set("booking_type", stayMode);
    if (selectedDate) sp.set("date", selectedDate);
    router.push(`/properties?${sp.toString()}`);
  }

  return (
    <section
      ref={sectionRef}
      className="relative min-h-[96vh] w-full overflow-hidden bg-navy-950 text-white flex items-center pt-28 pb-16 sm:pt-32 sm:pb-20"
    >
      {/* Parallax Luxury Apartment Interior Photography */}
      <div ref={bgRef} className="absolute inset-0 z-0 scale-105">
        <img
          src="/images/hero-suite.jpg"
          alt="ROOMZA luxury apartment interior overlooking Eswatini hills at dusk"
          className="h-full w-full object-cover object-center"
        />
        <div className="absolute inset-0 bg-gradient-to-r from-navy-950/92 via-navy-950/72 to-navy-950/35" />
        <div className="absolute inset-0 bg-gradient-to-t from-navy-950 via-transparent to-navy-950/45" />
      </div>

      {/* Interactive 3D Architectural Glass & Gold Overlay */}
      <HeroScene3D />

      <div className="relative z-20 mx-auto w-full max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="max-w-3xl">
          <motion.div
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1] }}
            className="inline-flex items-center gap-2 rounded-full border border-gold-400/35 bg-navy-900/70 px-4 py-1.5 backdrop-blur-md"
          >
            <Sparkles className="h-3.5 w-3.5 text-gold-300" />
            <span className="text-[11px] font-semibold uppercase tracking-[0.26em] text-gold-200">
              Private Smart-Access Suites · Eswatini
            </span>
          </motion.div>

          <motion.h1
            initial={{ opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.85, delay: 0.1, ease: [0.22, 1, 0.36, 1] }}
            className="mt-6 font-serif text-5xl font-semibold leading-[1.03] tracking-tight text-white sm:text-6xl lg:text-7xl"
          >
            Your Space.{" "}
            <span className="gold-gradient-text italic font-normal">Your Time.</span>
          </motion.h1>

          <motion.p
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.85, delay: 0.2, ease: [0.22, 1, 0.36, 1] }}
            className="mt-6 max-w-2xl text-base leading-relaxed text-white/80 sm:text-lg"
          >
            Reserve serene, hotel-grade private apartments by the hour from{" "}
            <strong className="text-gold-300 font-semibold">E50/hr</strong> or overnight from{" "}
            <strong className="text-gold-300 font-semibold">E200/night</strong> across
            Ngwane Park, Fairview, Kwaluseni, Mhlaleni, and Mbikwakhe. Live online
            availability and keyless PIN entry.
          </motion.p>

          <motion.div
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.85, delay: 0.3, ease: [0.22, 1, 0.36, 1] }}
            className="mt-8 flex flex-wrap items-center gap-4"
          >
            <Link
              href="/properties"
              className="group inline-flex items-center gap-2.5 rounded-full bg-gradient-to-r from-gold-400 to-gold-500 px-7 py-3.5 text-sm font-semibold uppercase tracking-wider text-navy-950 shadow-goldGlow transition-all hover:scale-[1.02] hover:brightness-110"
            >
              Explore Rooms
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-1" />
            </Link>

            <Link
              href="/bookings/lookup"
              className="inline-flex items-center gap-2 rounded-full border border-white/25 bg-white/5 px-6 py-3.5 text-sm font-medium text-white backdrop-blur-md transition hover:border-gold-400/60 hover:bg-white/10"
            >
              <KeyRound className="h-4 w-4 text-gold-300" />
              Retrieve Access Password
            </Link>
          </motion.div>
        </div>

        {/* Glassmorphic Quick Booking & Availability Bar */}
        <motion.form
          onSubmit={handleSearch}
          initial={{ opacity: 0, y: 28 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.9, delay: 0.38, ease: [0.22, 1, 0.36, 1] }}
          className="mt-12 rounded-3xl glass-navy p-4 sm:p-5 shadow-luxury"
        >
          <div className="grid gap-4 md:grid-cols-12 items-end">
            {/* Location */}
            <div className="md:col-span-4">
              <label className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.2em] text-gold-300">
                <MapPin className="h-3.5 w-3.5" />
                Location in Eswatini
              </label>
              <select
                value={selectedLocation}
                onChange={(e) => setSelectedLocation(e.target.value)}
                className="w-full rounded-2xl border border-white/15 bg-navy-950/75 px-4 py-3 text-sm text-white focus:border-gold-400 focus:outline-none"
              >
                <option value="all">All Eswatini Hubs (5 Areas)</option>
                {locations.map((loc) => (
                  <option key={loc.slug} value={loc.slug}>
                    {loc.name} — {loc.region}
                  </option>
                ))}
              </select>
            </div>

            {/* Stay Mode */}
            <div className="md:col-span-3">
              <label className="mb-1.5 block text-[11px] font-semibold uppercase tracking-[0.2em] text-gold-300">
                Stay Format
              </label>
              <div className="grid grid-cols-2 gap-1.5 rounded-2xl border border-white/15 bg-navy-950/75 p-1">
                <button
                  type="button"
                  onClick={() => setStayMode("HOURLY")}
                  className={`flex items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-semibold transition ${
                    stayMode === "HOURLY"
                      ? "bg-gold-400 text-navy-950 shadow"
                      : "text-white/75 hover:text-white"
                  }`}
                >
                  <Clock className="h-3.5 w-3.5" />
                  Hourly · E50
                </button>
                <button
                  type="button"
                  onClick={() => setStayMode("OVERNIGHT")}
                  className={`flex items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-semibold transition ${
                    stayMode === "OVERNIGHT"
                      ? "bg-gold-400 text-navy-950 shadow"
                      : "text-white/75 hover:text-white"
                  }`}
                >
                  <Moon className="h-3.5 w-3.5" />
                  Night · E200
                </button>
              </div>
            </div>

            {/* Date */}
            <div className="md:col-span-3">
              <label className="mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.2em] text-gold-300">
                <Calendar className="h-3.5 w-3.5" />
                Preferred Date
              </label>
              <input
                type="date"
                min={todayISO()}
                value={selectedDate}
                onChange={(e) => setSelectedDate(e.target.value)}
                className="w-full rounded-2xl border border-white/15 bg-navy-950/75 px-4 py-3 text-sm text-white focus:border-gold-400 focus:outline-none [color-scheme:dark]"
              />
            </div>

            {/* Submit */}
            <div className="md:col-span-2">
              <button
                type="submit"
                className="flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-gold-400 to-gold-500 px-5 py-3.5 text-xs font-bold uppercase tracking-wider text-navy-950 shadow-goldGlow transition hover:brightness-110"
              >
                <Search className="h-4 w-4" />
                Find Suites
              </button>
            </div>
          </div>
        </motion.form>
      </div>
    </section>
  );
}
