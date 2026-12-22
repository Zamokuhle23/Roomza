"use client";

import { motion } from "framer-motion";
import { ArrowUpRight, Bath, BedDouble, Building2, CheckCircle2, MapPin, Sofa } from "lucide-react";
import Link from "next/link";
import { formatSZL } from "@/lib/format";
import type { RentalPropertyPublic } from "@/types/roomza";

export function RentalPropertyCard({ property, index = 0 }: { property: RentalPropertyPublic; index?: number }) {
  const locationLine = [property.neighbourhood, property.town, property.location.name]
    .filter(Boolean)
    .filter((item, idx, arr) => arr.indexOf(item) === idx)
    .join(", ");
  return (
    <motion.article
      initial={{ opacity: 0, y: 22 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }}
      transition={{ duration: 0.5, delay: index * 0.06, ease: [0.22, 1, 0.36, 1] }}
      whileHover={{ y: -5 }}
      className="group relative flex flex-col overflow-hidden rounded-3xl border border-navy-900/10 bg-white shadow-[0_18px_45px_-20px_rgba(7,13,25,0.2)] transition-shadow duration-500 hover:shadow-[0_28px_65px_-18px_rgba(7,13,25,0.32)]"
    >
      <div className="relative aspect-[4/3] overflow-hidden bg-navy-900">
        <img
          src={property.primary_image || "/images/prop-ngwane-park.jpg"}
          alt={property.title}
          loading="lazy"
          className="h-full w-full object-cover transition-transform duration-700 ease-out group-hover:scale-105"
        />
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-navy-950/85 via-navy-950/10 to-transparent" />
        <div className="absolute left-4 right-4 top-4 flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full glass-navy px-3 py-1.5 text-xs font-medium text-white">
            <MapPin className="h-3.5 w-3.5 text-gold-400" />
            {property.location.name}
          </span>
          <span
            className={`rounded-full px-3 py-1 text-[10px] font-bold uppercase tracking-widest ${
              property.availability_status === "AVAILABLE"
                ? "bg-emerald-400 text-emerald-950"
                : "bg-amber-400 text-amber-950"
            }`}
          >
            {property.availability_status === "AVAILABLE" ? "Available" : property.availability_display}
          </span>
        </div>
        <div className="absolute bottom-4 left-4 right-4 flex items-end justify-between text-white">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-[0.22em] text-gold-300">Monthly rent</p>
            <p className="font-serif text-3xl font-semibold">
              {formatSZL(property.monthly_rent)}
              <span className="ml-1 text-xs font-normal text-white/75">/month</span>
            </p>
          </div>
          {property.featured && (
            <span className="rounded-full border border-gold-300/50 bg-gold-400/20 px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-gold-100 backdrop-blur-sm">
              Featured
            </span>
          )}
        </div>
      </div>

      <div className="flex flex-1 flex-col p-6">
        <div className="flex items-start justify-between gap-3">
          <h3 className="font-serif text-2xl font-semibold leading-tight text-navy-900 transition-colors group-hover:text-navy-700">
            {property.title}
          </h3>
          {property.landlord_verified && (
            <span title="Verified landlord" className="mt-1 inline-flex shrink-0 items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-emerald-700">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Verified
            </span>
          )}
        </div>
        <p className="mt-1.5 flex items-center gap-1.5 text-xs text-navy-600">
          <MapPin className="h-3.5 w-3.5 text-gold-600" />
          {locationLine || property.location.name}
        </p>

        <div className="mt-4 grid grid-cols-2 gap-2 text-xs text-navy-700">
          <span className="inline-flex items-center gap-1.5 rounded-xl bg-alabaster-100 px-3 py-2">
            <BedDouble className="h-3.5 w-3.5 text-gold-600" />
            {property.bedrooms} bedroom{property.bedrooms === 1 ? "" : "s"}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-xl bg-alabaster-100 px-3 py-2">
            <Bath className="h-3.5 w-3.5 text-gold-600" />
            {property.bathrooms} bathroom{Number(property.bathrooms) === 1 ? "" : "s"}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-xl bg-alabaster-100 px-3 py-2">
            <Building2 className="h-3.5 w-3.5 text-gold-600" />
            {property.property_type_display}
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-xl bg-alabaster-100 px-3 py-2">
            <Sofa className="h-3.5 w-3.5 text-gold-600" />
            {property.furnished_display}
          </span>
        </div>

        <p className="mt-4 line-clamp-2 text-sm leading-relaxed text-navy-700/75">{property.description}</p>

        {property.amenities?.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-1.5">
            {property.amenities.slice(0, 3).map((amenity) => (
              <span key={amenity} className="rounded-full border border-navy-900/10 bg-white px-2.5 py-1 text-[10px] font-medium text-navy-700">
                {amenity}
              </span>
            ))}
            {property.amenities.length > 3 && (
              <span className="rounded-full bg-alabaster-100 px-2.5 py-1 text-[10px] font-medium text-navy-600">
                +{property.amenities.length - 3} more
              </span>
            )}
          </div>
        )}

        <div className="mt-auto pt-6">
          <Link
            href={`/rentals/${property.slug}`}
            className="inline-flex w-full items-center justify-center gap-2 rounded-full bg-navy-900 px-5 py-3 text-xs font-semibold uppercase tracking-wider text-gold-300 transition-all hover:bg-gold-400 hover:text-navy-950"
          >
            View Rental Details
            <ArrowUpRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>
    </motion.article>
  );
}
