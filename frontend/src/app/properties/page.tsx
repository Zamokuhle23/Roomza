import { PropertiesBrowser } from "@/components/properties/PropertiesBrowser";
import { roomzaApi } from "@/lib/api";
import type { Location, Property } from "@/types/roomza";

export const dynamic = "force-dynamic";

export default async function PropertiesPage({
  searchParams,
}: {
  searchParams: Promise<{ location?: string; booking_type?: string }>;
}) {
  const sp = await searchParams;
  let properties: Property[] = [];
  let locations: Location[] = [];

  try {
    [properties, locations] = await Promise.all([
      roomzaApi.getProperties(),
      roomzaApi.getLocations(),
    ]);
  } catch {
    // Graceful fallback
  }

  return (
    <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="max-w-3xl mb-10">
          <p className="text-xs font-semibold uppercase tracking-[0.28em] text-gold-600">
            ROOMZA Collection · Eswatini
          </p>
          <h1 className="mt-3 font-serif text-4xl font-semibold text-navy-900 sm:text-5xl">
            Private Luxury Suites
          </h1>
          <p className="mt-3 text-base text-navy-700/75">
            Select a property to inspect live calendar availability, choose hourly or
            overnight stays, and reserve instantaneously.
          </p>
        </div>

        <PropertiesBrowser
          initialProperties={properties}
          locations={locations}
          initialLocation={sp.location || "all"}
          initialBookingType={sp.booking_type || "ALL"}
        />
      </div>
    </div>
  );
}
