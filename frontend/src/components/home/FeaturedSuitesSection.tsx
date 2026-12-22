import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { PropertyCard } from "@/components/properties/PropertyCard";
import type { Property } from "@/types/roomza";

export function FeaturedSuitesSection({ properties }: { properties: Property[] }) {
  return (
    <section className="bg-alabaster-100/70 py-24 sm:py-28 border-y border-navy-900/5">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.28em] text-gold-600">
              Curated Collection
            </p>
            <h2 className="mt-3 font-serif text-4xl font-semibold text-navy-900 sm:text-5xl">
              Featured Accommodation
            </h2>
          </div>

          <Link
            href="/properties"
            className="group inline-flex items-center gap-2 self-start md:self-auto rounded-full border border-navy-900/20 bg-white px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-900 transition hover:border-navy-900 hover:bg-navy-900 hover:text-white"
          >
            View All Suites
            <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-1" />
          </Link>
        </div>

        <div className="mt-12 grid gap-8 md:grid-cols-2 lg:grid-cols-3">
          {properties.map((prop, idx) => (
            <PropertyCard key={prop.id} property={prop} index={idx} />
          ))}
        </div>
      </div>
    </section>
  );
}
