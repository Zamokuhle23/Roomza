import { ArrowLeft, BedDouble, Bath, Check, KeyRound, MapPin, Maximize2, Users } from "lucide-react";
import Link from "next/link";
import { notFound } from "next/navigation";
import { BookingWorkspace } from "@/components/booking/BookingWorkspace";
import { roomzaApi } from "@/lib/api";
import { formatSZL } from "@/lib/format";

export const dynamic = "force-dynamic";

export default async function PropertyDetailPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  let property;
  try {
    property = await roomzaApi.getProperty(slug);
  } catch {
    notFound();
  }

  return (
    <div className="min-h-screen bg-alabaster-50 pt-24 pb-24">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <Link
          href="/properties"
          className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-navy-700 hover:text-gold-600 transition mb-6"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to All Suites
        </Link>

        <div className="grid gap-10 lg:grid-cols-12 items-start">
          {/* Left Column: Imagery & Details */}
          <div className="lg:col-span-7 space-y-8">
            <div className="overflow-hidden rounded-3xl bg-navy-900 shadow-luxury border border-navy-900/10">
              <div className="relative aspect-[16/10]">
                <img
                  src={property.primary_image || "/images/prop-ngwane-park.jpg"}
                  alt={property.title}
                  className="h-full w-full object-cover"
                />
                <div className="absolute top-4 left-4 flex items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full glass-navy px-4 py-1.5 text-xs font-medium text-white">
                    <MapPin className="h-3.5 w-3.5 text-gold-400" />
                    {property.location.name} · {property.location.region}
                  </span>
                </div>
              </div>

              {property.images.length > 1 && (
                <div className="grid grid-cols-4 gap-2 p-3 bg-navy-950">
                  {property.images.map((img) => (
                    <div key={img.id} className="aspect-[4/3] overflow-hidden rounded-xl">
                      <img
                        src={img.url}
                        alt={img.caption || property.title}
                        className="h-full w-full object-cover"
                      />
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-3xl border border-navy-900/10 bg-white p-8 shadow-sm space-y-6">
              <div>
                <h1 className="font-serif text-3xl sm:text-4xl font-semibold text-navy-900">
                  {property.title}
                </h1>
                <p className="mt-2 text-base text-navy-700/80">{property.tagline}</p>
                {property.address_hint && (
                  <p className="mt-2 inline-flex items-center gap-1.5 text-xs font-medium text-gold-600">
                    <MapPin className="h-3.5 w-3.5" />
                    {property.address_hint}
                  </p>
                )}
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 border-y border-navy-900/10 py-5">
                <div className="rounded-2xl bg-alabaster-50 p-3.5">
                  <Users className="h-4 w-4 text-gold-600" />
                  <p className="mt-1.5 text-xs text-navy-600">Capacity</p>
                  <p className="text-sm font-semibold text-navy-900">
                    Up to {property.max_guests} Guests
                  </p>
                </div>
                <div className="rounded-2xl bg-alabaster-50 p-3.5">
                  <BedDouble className="h-4 w-4 text-gold-600" />
                  <p className="mt-1.5 text-xs text-navy-600">Bedrooms</p>
                  <p className="text-sm font-semibold text-navy-900">
                    {property.bedrooms} Suite
                  </p>
                </div>
                <div className="rounded-2xl bg-alabaster-50 p-3.5">
                  <Bath className="h-4 w-4 text-gold-600" />
                  <p className="mt-1.5 text-xs text-navy-600">Bathrooms</p>
                  <p className="text-sm font-semibold text-navy-900">
                    {property.bathrooms} Private
                  </p>
                </div>
                <div className="rounded-2xl bg-alabaster-50 p-3.5">
                  <Maximize2 className="h-4 w-4 text-gold-600" />
                  <p className="mt-1.5 text-xs text-navy-600">Floor Area</p>
                  <p className="text-sm font-semibold text-navy-900">{property.area_sqm} m²</p>
                </div>
              </div>

              <div>
                <h2 className="font-serif text-2xl font-semibold text-navy-900">
                  About This Suite
                </h2>
                <p className="mt-3 text-sm leading-relaxed text-navy-700/80">
                  {property.description}
                </p>
              </div>

              <div>
                <h2 className="font-serif text-2xl font-semibold text-navy-900">
                  Amenities & Smart Access
                </h2>
                <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
                  {(property.amenities || []).map((amenity) => (
                    <div
                      key={amenity}
                      className="flex items-center gap-2.5 rounded-2xl bg-alabaster-50 px-4 py-3 text-sm text-navy-800"
                    >
                      <Check className="h-4 w-4 text-gold-500 shrink-0" />
                      {amenity}
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-2xl bg-navy-900 p-6 text-white flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="flex items-start gap-3">
                  <KeyRound className="h-6 w-6 text-gold-400 shrink-0 mt-0.5" />
                  <div>
                    <p className="text-sm font-semibold">Transparent Rates</p>
                    <p className="text-xs text-white/70">
                      Hourly from {formatSZL(property.hourly_rate)}/hr · Overnight from{" "}
                      {formatSZL(property.overnight_rate)}/night
                    </p>
                  </div>
                </div>
                <span className="rounded-full border border-gold-400/40 px-3.5 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-gold-300">
                  Smart-Lock Ready
                </span>
              </div>
            </div>
          </div>

          {/* Right Column: Live Booking Engine */}
          <div className="lg:col-span-5 lg:sticky lg:top-24">
            <BookingWorkspace property={property} />
          </div>
        </div>
      </div>
    </div>
  );
}
