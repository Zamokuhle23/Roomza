import {
  ArrowLeft,
  Bath,
  BedDouble,
  Building2,
  CheckCircle2,
  MapPin,
  ShieldCheck,
  Sofa,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { RentalViewingPanel } from "@/components/rentals/RentalViewingPanel";
import { roomzaApi } from "@/lib/api";
import { formatSZL } from "@/lib/format";
import type { RentalFeeQuote, RentalPropertyPublic } from "@/types/roomza";

export const dynamic = "force-dynamic";

export default async function RentalDetailPage({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<{ viewing?: string; resume?: string }>;
}) {
  const { slug } = await params;
  const query = await searchParams;
  let property: RentalPropertyPublic | null = null;
  let fees: RentalFeeQuote[] = [];
  try {
    property = await roomzaApi.getRentalProperty(slug);
    try {
      const quote = await roomzaApi.getRentalFeeQuote(slug);
      fees = quote.fees || [];
    } catch {
      fees = [];
    }
  } catch {
    notFound();
  }
  if (!property) notFound();

  const heroImage = property.primary_image || property.photos[0]?.url || "/images/prop-ngwane-park.jpg";
  const gallery = property.photos.length > 0 ? property.photos : [{ id: 0, url: heroImage, caption: property.title } as RentalPropertyPublic["photos"][number]];
  const place = [property.neighbourhood, property.town, property.location.name]
    .filter(Boolean)
    .filter((value, index, arr) => arr.indexOf(value) === index)
    .join(", ");

  return (
    <div className="min-h-screen bg-alabaster-50 pt-24 pb-24">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <Link
            href="/rentals"
            className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-navy-700 transition hover:text-gold-600"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Rentals
          </Link>
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <Link href="/account/rentals" className="rounded-full border border-navy-900/15 bg-white px-3.5 py-2 font-semibold text-navy-800 hover:border-gold-400">
              My Rentals
            </Link>
            <Link href="/landlord" className="rounded-full border border-gold-400/50 bg-gold-400/10 px-3.5 py-2 font-semibold text-gold-800 hover:border-gold-500">
              List Your Property
            </Link>
          </div>
        </div>

        <div className="grid items-start gap-10 lg:grid-cols-12">
          <div className="space-y-8 lg:col-span-7">
            <div className="overflow-hidden rounded-3xl border border-navy-900/10 bg-navy-950 shadow-luxury">
              <div className="relative aspect-[16/10]">
                <img src={heroImage} alt={property.title} className="h-full w-full object-cover" />
                <div className="absolute inset-0 bg-gradient-to-t from-navy-950/70 via-transparent to-transparent" />
                <div className="absolute left-4 top-4 flex flex-wrap gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full glass-navy px-3.5 py-1.5 text-xs text-white">
                    <MapPin className="h-3.5 w-3.5 text-gold-400" />
                    {place}
                  </span>
                  <span
                    className={`rounded-full px-3.5 py-1.5 text-[11px] font-bold uppercase tracking-wider ${
                      property.availability_status === "AVAILABLE"
                        ? "bg-emerald-400 text-emerald-950"
                        : "bg-amber-400 text-amber-950"
                    }`}
                  >
                    {property.availability_display}
                  </span>
                </div>
                <div className="absolute bottom-4 left-4 right-4 flex flex-wrap items-end justify-between gap-3 text-white">
                  <div>
                    <p className="text-[10px] font-semibold uppercase tracking-[0.22em] text-gold-300">Monthly rental</p>
                    <p className="font-serif text-4xl font-semibold">
                      {formatSZL(property.monthly_rent)}
                      <span className="ml-1 text-sm font-normal text-white/75">/month</span>
                    </p>
                  </div>
                  {property.landlord_verified && (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-300/40 bg-emerald-950/50 px-3 py-1.5 text-[11px] font-semibold text-emerald-200 backdrop-blur">
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Verified landlord
                    </span>
                  )}
                </div>
              </div>
              {gallery.length > 1 && (
                <div className="grid grid-cols-4 gap-2 bg-navy-950 p-3 sm:grid-cols-5">
                  {gallery.slice(0, 10).map((photo) => (
                    <div key={photo.id} className="aspect-[4/3] overflow-hidden rounded-xl">
                      <img src={photo.url} alt={photo.caption || property.title} className="h-full w-full object-cover" />
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm sm:p-8 space-y-6">
              <div>
                <p className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.22em] text-gold-600">
                  <Sparkles className="h-3.5 w-3.5" />
                  {property.property_type_display} · {property.furnished_display}
                </p>
                <h1 className="mt-2 font-serif text-3xl font-semibold text-navy-900 sm:text-4xl">{property.title}</h1>
                <p className="mt-2 flex items-center gap-1.5 text-sm text-navy-600">
                  <MapPin className="h-4 w-4 text-gold-600" />
                  {place}
                  {property.address_hint ? ` · ${property.address_hint}` : ""}
                </p>
              </div>

              <div className="grid grid-cols-2 gap-3 border-y border-navy-900/10 py-5 sm:grid-cols-4">
                <div className="rounded-2xl bg-alabaster-50 p-4">
                  <BedDouble className="h-4 w-4 text-gold-600" />
                  <p className="mt-1.5 text-[11px] text-navy-600">Bedrooms</p>
                  <p className="text-sm font-semibold text-navy-900">{property.bedrooms}</p>
                </div>
                <div className="rounded-2xl bg-alabaster-50 p-4">
                  <Bath className="h-4 w-4 text-gold-600" />
                  <p className="mt-1.5 text-[11px] text-navy-600">Bathrooms</p>
                  <p className="text-sm font-semibold text-navy-900">{property.bathrooms}</p>
                </div>
                <div className="rounded-2xl bg-alabaster-50 p-4">
                  <Building2 className="h-4 w-4 text-gold-600" />
                  <p className="mt-1.5 text-[11px] text-navy-600">Property type</p>
                  <p className="text-sm font-semibold text-navy-900">{property.property_type_display}</p>
                </div>
                <div className="rounded-2xl bg-alabaster-50 p-4">
                  <Sofa className="h-4 w-4 text-gold-600" />
                  <p className="mt-1.5 text-[11px] text-navy-600">Furnishing</p>
                  <p className="text-sm font-semibold text-navy-900">{property.furnished_display}</p>
                </div>
              </div>

              <div>
                <h2 className="font-serif text-2xl font-semibold text-navy-900">About this rental</h2>
                <p className="mt-3 whitespace-pre-line text-sm leading-relaxed text-navy-700/85">{property.description}</p>
              </div>

              <div>
                <h2 className="font-serif text-2xl font-semibold text-navy-900">Amenities &amp; features</h2>
                <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
                  {(property.amenities || []).map((amenity) => (
                    <div key={amenity} className="flex items-center gap-2.5 rounded-2xl bg-alabaster-50 px-4 py-3 text-sm text-navy-800">
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-gold-600" />
                      {amenity}
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-2xl bg-navy-900 p-5 text-white">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex items-start gap-3">
                    <ShieldCheck className="mt-0.5 h-6 w-6 shrink-0 text-gold-400" />
                    <div>
                      <p className="text-sm font-semibold">Managed through ROOMZA</p>
                      <p className="mt-1 text-xs leading-relaxed text-white/70">
                        Landlord contact details stay private by default. Viewing requests and payments are recorded
                        securely, and landlord responses are tracked.
                      </p>
                    </div>
                  </div>
                  <span className="shrink-0 rounded-full border border-gold-400/40 px-3.5 py-1.5 text-[10px] font-bold uppercase tracking-wider text-gold-300">
                    {property.landlord_business_name || "ROOMZA Landlord"}
                  </span>
                </div>
              </div>
            </div>
          </div>

          <div className="lg:sticky lg:top-24 lg:col-span-5">
            <RentalViewingPanel
              property={property}
              initialFees={fees}
              initialViewingReference={query.viewing || ""}
              resumeRequested={query.resume === "1"}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
