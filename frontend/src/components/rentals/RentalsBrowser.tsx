"use client";

import { Bath, BedDouble, Building2, MapPin, Search, SlidersHorizontal, Sofa } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { RentalPropertyCard } from "@/components/rentals/RentalPropertyCard";
import type { Location, RentalPropertyPublic } from "@/types/roomza";

export function RentalsBrowser({
  initialProperties,
  locations,
}: {
  initialProperties: RentalPropertyPublic[];
  locations: Location[];
}) {
  const [search, setSearch] = useState("");
  const [location, setLocation] = useState("all");
  const [propertyType, setPropertyType] = useState("ALL");
  const [bedrooms, setBedrooms] = useState("ALL");
  const [furnished, setFurnished] = useState("ALL");
  const [maxRent, setMaxRent] = useState("");

  const filtered = useMemo(() => {
    return initialProperties.filter((prop) => {
      if (location !== "all" && prop.location.slug !== location) return false;
      if (propertyType !== "ALL" && prop.property_type !== propertyType) return false;
      if (bedrooms !== "ALL" && prop.bedrooms < Number(bedrooms)) return false;
      if (furnished !== "ALL" && prop.furnished !== furnished) return false;
      if (maxRent.trim()) {
        const max = Number(maxRent);
        if (!Number.isNaN(max) && Number(prop.monthly_rent) > max) return false;
      }
      if (search.trim()) {
        const q = search.trim().toLowerCase();
        const hay = `${prop.title} ${prop.description} ${prop.location.name} ${prop.town} ${prop.neighbourhood} ${prop.amenities.join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [initialProperties, location, propertyType, bedrooms, furnished, maxRent, search]);

  function resetFilters() {
    setSearch("");
    setLocation("all");
    setPropertyType("ALL");
    setBedrooms("ALL");
    setFurnished("ALL");
    setMaxRent("");
  }

  return (
    <div className="space-y-8">
      <div className="rounded-3xl border border-navy-900/10 bg-white p-5 shadow-sm sm:p-6 space-y-5">
        <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
          <div className="relative flex-1 max-w-xl">
            <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-navy-500" />
            <input
              type="text"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search town, neighbourhood, house, apartment or amenity..."
              className="w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 py-3 pl-11 pr-4 text-sm text-navy-900 focus:border-gold-400 focus:outline-none"
            />
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-navy-700">
            <span className="inline-flex items-center gap-1.5 font-semibold uppercase tracking-wider text-navy-600">
              <SlidersHorizontal className="h-3.5 w-3.5 text-gold-600" />
              Filters
            </span>
            <select
              value={propertyType}
              onChange={(event) => setPropertyType(event.target.value)}
              className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2.5 font-medium focus:border-gold-400 focus:outline-none"
              aria-label="Property type"
            >
              <option value="ALL">All property types</option>
              <option value="HOUSE">House</option>
              <option value="APARTMENT">Apartment</option>
              <option value="TOWNHOUSE">Townhouse</option>
              <option value="ROOM">Room</option>
              <option value="COTTAGE">Cottage</option>
            </select>
            <select
              value={bedrooms}
              onChange={(event) => setBedrooms(event.target.value)}
              className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2.5 font-medium focus:border-gold-400 focus:outline-none"
              aria-label="Minimum bedrooms"
            >
              <option value="ALL">Any bedrooms</option>
              <option value="1">1+ bedroom</option>
              <option value="2">2+ bedrooms</option>
              <option value="3">3+ bedrooms</option>
              <option value="4">4+ bedrooms</option>
            </select>
            <select
              value={furnished}
              onChange={(event) => setFurnished(event.target.value)}
              className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2.5 font-medium focus:border-gold-400 focus:outline-none"
              aria-label="Furnished status"
            >
              <option value="ALL">Furnished or not</option>
              <option value="FURNISHED">Furnished</option>
              <option value="SEMI_FURNISHED">Semi-furnished</option>
              <option value="UNFURNISHED">Unfurnished</option>
            </select>
            <div className="relative">
              <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-navy-500">E</span>
              <input
                type="number"
                min={0}
                value={maxRent}
                onChange={(event) => setMaxRent(event.target.value)}
                placeholder="Max monthly"
                aria-label="Maximum monthly rent"
                className="w-36 rounded-xl border border-navy-900/15 bg-alabaster-50 py-2.5 pl-7 pr-3 text-xs font-medium focus:border-gold-400 focus:outline-none"
              />
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t border-navy-900/10 pt-4">
          <button
            type="button"
            onClick={() => setLocation("all")}
            className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-medium transition ${
              location === "all" ? "bg-gold-400 font-semibold text-navy-950" : "bg-alabaster-100 text-navy-700 hover:bg-alabaster-200"
            }`}
          >
            <MapPin className="h-3 w-3" />
            All Locations
          </button>
          {locations.map((loc) => (
            <button
              key={loc.slug}
              type="button"
              onClick={() => setLocation(loc.slug)}
              className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-medium transition ${
                location === loc.slug ? "bg-gold-400 font-semibold text-navy-950" : "bg-alabaster-100 text-navy-700 hover:bg-alabaster-200"
              }`}
            >
              <MapPin className="h-3 w-3" />
              {loc.name}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-navy-700">
          <strong className="text-navy-900">{filtered.length}</strong> rental propert{filtered.length === 1 ? "y" : "ies"} available
        </p>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1.5 text-navy-600 border border-navy-900/10">
            <BedDouble className="h-3.5 w-3.5 text-gold-600" /> Bedrooms
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1.5 text-navy-600 border border-navy-900/10">
            <Bath className="h-3.5 w-3.5 text-gold-600" /> Bathrooms
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1.5 text-navy-600 border border-navy-900/10">
            <Sofa className="h-3.5 w-3.5 text-gold-600" /> Furnishing
          </span>
          <span className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1.5 text-navy-600 border border-navy-900/10">
            <Building2 className="h-3.5 w-3.5 text-gold-600" /> Property type
          </span>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="rounded-3xl border border-navy-900/10 bg-white p-12 text-center">
          <p className="font-serif text-2xl text-navy-900">No rental properties match those filters</p>
          <p className="mt-2 text-sm text-navy-600">
            Try broadening your search or explore another Eswatini town. Landlords can publish new homes through the Landlord Dashboard.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <button
              type="button"
              onClick={resetFilters}
              className="rounded-full bg-navy-900 px-6 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
            >
              Reset Filters
            </button>
            <Link
              href="/landlord"
              className="rounded-full border border-navy-900/15 px-6 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-800 hover:border-gold-400"
            >
              List Your Property
            </Link>
          </div>
        </div>
      ) : (
        <div className="grid gap-7 md:grid-cols-2 xl:grid-cols-3">
          {filtered.map((property, idx) => (
            <RentalPropertyCard key={property.id} property={property} index={idx} />
          ))}
        </div>
      )}
    </div>
  );
}
