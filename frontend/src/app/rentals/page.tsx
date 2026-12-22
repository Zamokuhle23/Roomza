import { ArrowRight, Building2, CheckCircle2, FileCheck2, ListPlus, Search, ShieldCheck, Sparkles, Wallet } from "lucide-react";
import Link from "next/link";
import { RentalsBrowser } from "@/components/rentals/RentalsBrowser";
import { roomzaApi } from "@/lib/api";
import type { Location, RentalPropertyPublic } from "@/types/roomza";

export const dynamic = "force-dynamic";

export default async function RentalsPage() {
  let rentals: RentalPropertyPublic[] = [];
  let locations: Location[] = [];
  try {
    [rentals, locations] = await Promise.all([roomzaApi.getRentalProperties(), roomzaApi.getLocations()]);
  } catch {
    // Show the graceful empty state when the API is offline during development.
  }

  return (
    <div className="min-h-screen bg-alabaster-50 pb-24">
      <section className="relative overflow-hidden bg-navy-950 pb-20 pt-32 text-white sm:pt-36">
        <div className="absolute inset-0 opacity-35">
          <img src="/images/hero-suite.jpg" alt="" className="h-full w-full object-cover" />
        </div>
        <div className="absolute inset-0 bg-gradient-to-r from-navy-950 via-navy-950/90 to-navy-950/45" />
        <div className="relative mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-3xl">
            <div className="inline-flex items-center gap-2 rounded-full border border-gold-400/35 bg-navy-900/70 px-4 py-1.5 backdrop-blur-md">
              <Sparkles className="h-3.5 w-3.5 text-gold-300" />
              <span className="text-[11px] font-semibold uppercase tracking-[0.24em] text-gold-200">
                ROOMZA Rentals · Long-term homes in Eswatini
              </span>
            </div>
            <h1 className="mt-6 font-serif text-4xl font-semibold leading-[1.05] sm:text-6xl">
              Find a place to call <span className="gold-gradient-text italic font-normal">home.</span>
            </h1>
            <p className="mt-5 max-w-2xl text-base leading-relaxed text-white/80 sm:text-lg">
              Browse verified long-term rental houses, apartments and rooms across Eswatini. Compare monthly rent,
              neighbourhoods, bedrooms, furnishing and amenities, then request a viewing online.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <a
                href="#rental-listings"
                className="inline-flex items-center gap-2 rounded-full bg-gradient-to-r from-gold-400 to-gold-500 px-6 py-3.5 text-sm font-semibold uppercase tracking-wider text-navy-950 shadow-goldGlow transition hover:brightness-110"
              >
                <Search className="h-4 w-4" />
                Browse Rentals
              </a>
              <Link
                href="/landlord"
                className="inline-flex items-center gap-2 rounded-full border border-gold-400/50 bg-gold-400/10 px-6 py-3.5 text-sm font-semibold uppercase tracking-wider text-gold-200 backdrop-blur-md transition hover:border-gold-300 hover:text-white"
              >
                <ListPlus className="h-4 w-4" />
                List Your Property
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                href="/account/rentals"
                className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/5 px-6 py-3.5 text-sm font-medium text-white backdrop-blur-md transition hover:border-gold-400/60"
              >
                <Building2 className="h-4 w-4 text-gold-300" />
                My Rentals
              </Link>
            </div>
          </div>

          <div className="mt-12 grid gap-4 sm:grid-cols-3">
            {[
              { icon: Search, title: "Browse without signing in", body: "Explore real listings, monthly prices and neighbourhood details first." },
              { icon: ShieldCheck, title: "Verified identity to request", body: "A shared ROOMZA account keeps tenants, landlords and viewings safer." },
              { icon: Wallet, title: "Clear, disclosed fees", body: "Viewing reservation, finder's and listing fees are shown before payment." },
            ].map((item) => {
              const Icon = item.icon;
              return (
                <div key={item.title} className="rounded-2xl border border-white/10 bg-white/5 p-5 backdrop-blur-sm">
                  <Icon className="h-5 w-5 text-gold-300" />
                  <p className="mt-3 text-sm font-semibold text-white">{item.title}</p>
                  <p className="mt-1 text-xs leading-relaxed text-white/65">{item.body}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      <section id="rental-listings" className="mx-auto max-w-7xl px-4 pt-14 sm:px-6 lg:px-8">
        <div className="mb-8 flex flex-col justify-between gap-4 sm:flex-row sm:items-end">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.26em] text-gold-600">Rental Marketplace</p>
            <h2 className="mt-2 font-serif text-4xl font-semibold text-navy-900">Available rental properties</h2>
            <p className="mt-2 text-sm text-navy-700/75">
              Every published listing is moderated by ROOMZA. Request a viewing once you find a home you like.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 text-[11px] font-medium text-navy-700">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-navy-900/10 bg-white px-3 py-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" /> Moderated listings
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-navy-900/10 bg-white px-3 py-1.5">
              <FileCheck2 className="h-3.5 w-3.5 text-gold-600" /> Viewing reservations
            </span>
          </div>
        </div>

        <RentalsBrowser initialProperties={rentals} locations={locations} />
      </section>

      <section className="mx-auto mt-16 max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col items-start justify-between gap-6 rounded-3xl bg-navy-950 p-8 text-white sm:flex-row sm:items-center sm:p-10">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-gold-300">Are you a property owner?</p>
            <h2 className="mt-2 font-serif text-3xl font-semibold sm:text-4xl">List your rental property on ROOMZA</h2>
            <p className="mt-3 text-sm leading-relaxed text-white/70">
              Create a landlord account with your existing ROOMZA customer profile, upload photos, set availability and
              respond to viewing requests. Every listing goes through moderation before publication.
            </p>
          </div>
          <Link
            href="/landlord"
            className="inline-flex shrink-0 items-center gap-2 rounded-full bg-gradient-to-r from-gold-400 to-gold-500 px-6 py-3.5 text-sm font-semibold uppercase tracking-wider text-navy-950 shadow-goldGlow transition hover:brightness-110"
          >
            <ListPlus className="h-4 w-4" />
            List Your Property
          </Link>
        </div>
      </section>
    </div>
  );
}
