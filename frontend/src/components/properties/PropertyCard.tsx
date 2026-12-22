"use client";

import { motion } from "framer-motion";
import { ArrowUpRight, BedDouble, Clock, MapPin, Moon, Users } from "lucide-react";
import Link from "next/link";
import { formatSZL } from "@/lib/format";
import type { Property } from "@/types/roomza";

export function PropertyCard({ property, index = 0 }: { property: Property; index?: number }) {
  return (
    <motion.article
      initial={{ opacity: 0, y: 24 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }}
      transition={{ duration: 0.55, delay: index * 0.08, ease: [0.22, 1, 0.36, 1] }}
      whileHover={{ y: -6 }}
      className="group relative flex flex-col overflow-hidden rounded-3xl border border-navy-900/10 bg-white shadow-[0_18px_45px_-20px_rgba(7,13,25,0.2)] transition-shadow duration-500 hover:shadow-[0_28px_65px_-18px_rgba(7,13,25,0.32)]"
    >
      {/* Image Stage */}
      <div className="relative aspect-[4/3] overflow-hidden bg-navy-900">
        <img
          src={property.primary_image || "/images/prop-ngwane-park.jpg"}
          alt={property.title}
          loading="lazy"
          className="h-full w-full object-cover transition-transform duration-700 ease-out group-hover:scale-105"
        />
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-navy-950/85 via-navy-950/15 to-transparent" />

        <div className="absolute top-4 left-4 right-4 flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full glass-navy px-3 py-1.5 text-xs font-medium text-white">
            <MapPin className="h-3.5 w-3.5 text-gold-400" />
            {property.location.name}
          </span>
          {property.featured && (
            <span className="rounded-full bg-gold-400 px-3 py-1 text-[10px] font-bold uppercase tracking-widest text-navy-950">
              Signature
            </span>
          )}
        </div>

        <div className="absolute bottom-4 left-4 right-4 flex items-end justify-between text-white">
          <div className="flex items-center gap-3 text-xs text-white/85">
            <span className="inline-flex items-center gap-1">
              <Users className="h-3.5 w-3.5 text-gold-300" /> {property.max_guests} Guests
            </span>
            <span className="inline-flex items-center gap-1">
              <BedDouble className="h-3.5 w-3.5 text-gold-300" /> {property.area_sqm} m²
            </span>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="flex flex-1 flex-col p-6">
        <h3 className="font-serif text-2xl font-semibold text-navy-900 group-hover:text-navy-700 transition-colors">
          {property.title}
        </h3>
        <p className="mt-2 line-clamp-2 text-sm leading-relaxed text-navy-700/75">
          {property.tagline || property.description}
        </p>

        {/* Durations badges */}
        <div className="mt-4 flex flex-wrap gap-2">
          {property.allows_hourly && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-alabaster-100 px-3 py-1 text-xs font-medium text-navy-800">
              <Clock className="h-3.5 w-3.5 text-gold-500" />
              {property.min_hours}–{property.max_hours} Hours
            </span>
          )}
          {property.allows_overnight && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-alabaster-100 px-3 py-1 text-xs font-medium text-navy-800">
              <Moon className="h-3.5 w-3.5 text-navy-700" />
              Overnight Stay
            </span>
          )}
        </div>

        {/* Pricing + Action */}
        <div className="mt-auto pt-6 border-t border-navy-900/10 flex items-center justify-between gap-3 mt-6">
          <div className="flex items-baseline gap-3">
            {property.allows_hourly && (
              <div>
                <span className="text-lg font-bold text-navy-900">
                  {formatSZL(property.hourly_rate)}
                </span>
                <span className="text-xs text-navy-600">/hr</span>
              </div>
            )}
            {property.allows_hourly && property.allows_overnight && (
              <span className="text-navy-900/25">·</span>
            )}
            {property.allows_overnight && (
              <div>
                <span className="text-lg font-bold text-navy-900">
                  {formatSZL(property.overnight_rate)}
                </span>
                <span className="text-xs text-navy-600">/night</span>
              </div>
            )}
          </div>

          <Link
            href={`/properties/${property.slug}`}
            className="inline-flex items-center gap-1.5 rounded-full bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-white transition-all hover:bg-gold-400 hover:text-navy-950"
          >
            Check Availability
            <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>
    </motion.article>
  );
}
