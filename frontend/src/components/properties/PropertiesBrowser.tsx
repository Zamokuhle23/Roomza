"use client";

import { Clock, MapPin, Moon, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { PropertyCard } from "@/components/properties/PropertyCard";
import type { Location, Property } from "@/types/roomza";

export function PropertiesBrowser({
  initialProperties,
  locations,
  initialLocation = "all",
  initialBookingType = "ALL",
}: {
  initialProperties: Property[];
  locations: Location[];
  initialLocation?: string;
  initialBookingType?: string;
}) {
  const [locationFilter, setLocationFilter] = useState(initialLocation);
  const [bookingType, setBookingType] = useState(initialBookingType);
  const [search, setSearch] = useState("");

  const filtered = useMemo(() => {
    return initialProperties.filter((p) => {
      if (locationFilter !== "all" && p.location.slug !== locationFilter) return false;
      if (bookingType === "HOURLY" && !p.allows_hourly) return false;
      if (bookingType === "OVERNIGHT" && !p.allows_overnight) return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        const hay = `${p.title} ${p.tagline} ${p.description} ${p.location.name}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [initialProperties, locationFilter, bookingType, search]);

  return (
    <div className="space-y-10">
      {/* Filter Bar */}
      <div className="rounded-3xl border border-navy-900/10 bg-white p-5 sm:p-6 shadow-sm space-y-5">
        <div className="flex flex-col lg:flex-row gap-4 justify-between">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-4 top-1/2 -translate-y-1/2 h-4 w-4 text-navy-500" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search suites, Ngwane Park, loft, smart pod..."
              className="w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 pl-11 pr-4 py-3 text-sm text-navy-900 focus:border-gold-400 focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {[
              { id: "ALL", label: "All Formats", icon: null },
              { id: "HOURLY", label: "Hourly (E50/hr)", icon: Clock },
              { id: "OVERNIGHT", label: "Overnight (E200/night)", icon: Moon },
            ].map((mode) => {
              const Icon = mode.icon;
              const active = bookingType === mode.id;
              return (
                <button
                  key={mode.id}
                  type="button"
                  onClick={() => setBookingType(mode.id)}
                  className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2.5 text-xs font-semibold transition ${
                    active
                      ? "bg-navy-900 text-white shadow"
                      : "bg-alabaster-100 text-navy-800 hover:bg-alabaster-200"
                  }`}
                >
                  {Icon && <Icon className="h-3.5 w-3.5 text-gold-400" />}
                  {mode.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Locations row */}
        <div className="flex flex-wrap items-center gap-2 pt-3 border-t border-navy-900/10">
          <button
            type="button"
            onClick={() => setLocationFilter("all")}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-medium transition ${
              locationFilter === "all"
                ? "bg-gold-400 text-navy-950 font-semibold"
                : "bg-alabaster-100 text-navy-700 hover:bg-alabaster-200"
            }`}
          >
            All Locations
          </button>
          {locations.map((loc) => (
            <button
              key={loc.slug}
              type="button"
              onClick={() => setLocationFilter(loc.slug)}
              className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-medium transition ${
                locationFilter === loc.slug
                  ? "bg-gold-400 text-navy-950 font-semibold"
                  : "bg-alabaster-100 text-navy-700 hover:bg-alabaster-200"
              }`}
            >
              <MapPin className="h-3 w-3" />
              {loc.name}
            </button>
          ))}
        </div>
      </div>

      {/* Results */}
      {filtered.length === 0 ? (
        <div className="rounded-3xl border border-navy-900/10 bg-white p-14 text-center">
          <p className="font-serif text-2xl text-navy-900">No suites matched your filters</p>
          <p className="mt-2 text-sm text-navy-600">
            Try clearing your search or selecting another Eswatini hub.
          </p>
          <button
            type="button"
            onClick={() => {
              setLocationFilter("all");
              setBookingType("ALL");
              setSearch("");
            }}
            className="mt-6 rounded-full bg-navy-900 px-6 py-2.5 text-xs font-semibold uppercase tracking-wider text-white"
          >
            Reset Filters
          </button>
        </div>
      ) : (
        <div className="grid gap-8 md:grid-cols-2 lg:grid-cols-3">
          {filtered.map((prop, idx) => (
            <PropertyCard key={prop.id} property={prop} index={idx} />
          ))}
        </div>
      )}
    </div>
  );
}
