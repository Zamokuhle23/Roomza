import { Instagram, Mail, MapPin, Phone, Shield } from "lucide-react";
import Link from "next/link";

export function Footer() {
  return (
    <footer className="bg-navy-950 text-white border-t border-gold-400/15">
      <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:px-8">
        <div className="grid gap-12 md:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-4">
            <div className="flex items-center gap-3">
              <div className="relative flex h-10 w-10 items-center justify-center rounded-xl border border-gold-400/40 bg-navy-800">
                <div className="h-4 w-4 rotate-45 border-[1.5px] border-gold-400" />
                <span className="absolute h-1.5 w-1.5 rounded-full bg-gold-300" />
              </div>
              <div>
                <p className="font-serif text-xl font-semibold tracking-[0.22em]">ROOMZA</p>
                <p className="text-[10px] uppercase tracking-[0.25em] text-gold-300">
                  Your Space. Your Time.
                </p>
              </div>
            </div>
            <p className="text-sm leading-relaxed text-white/65">
              Private, technology-enabled hourly and overnight luxury suites across Eswatini.
              Reserve online in seconds and unlock your suite with a verified digital PIN.
            </p>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-[0.22em] text-gold-300">
              Explore
            </h3>
            <ul className="mt-4 space-y-2.5 text-sm text-white/75">
              <li>
                <Link href="/properties" className="hover:text-gold-300 transition">
                  All Suites & Properties
                </Link>
              </li>
              <li>
                <Link href="/#how-it-works" className="hover:text-gold-300 transition">
                  How ROOMZA Works
                </Link>
              </li>
              <li>
                <Link href="/#locations" className="hover:text-gold-300 transition">
                  Operating Locations
                </Link>
              </li>
              <li>
                <Link href="/bookings/lookup" className="hover:text-gold-300 transition">
                  Retrieve Access Password
                </Link>
              </li>
              <li>
                <Link href="/admin-portal" className="hover:text-gold-300 transition">
                  Administration Portal
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-[0.22em] text-gold-300">
              Eswatini Hubs
            </h3>
            <ul className="mt-4 space-y-2.5 text-sm text-white/75">
              {["Ngwane Park", "Fairview", "Kwaluseni", "Mhlaleni", "Mbikwakhe"].map((loc) => (
                <li key={loc} className="flex items-center gap-2">
                  <MapPin className="h-3.5 w-3.5 text-gold-400/80" />
                  <Link
                    href={`/properties?location=${loc.toLowerCase().replace(/\s+/g, "-")}`}
                    className="hover:text-gold-300 transition"
                  >
                    {loc}
                  </Link>
                </li>
              ))}
            </ul>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-[0.22em] text-gold-300">
              Concierge & Legal
            </h3>
            <ul className="mt-4 space-y-3 text-sm text-white/75">
              <li className="flex items-center gap-2.5">
                <Phone className="h-4 w-4 text-gold-400" />
                <span>+268 2505 0000 (Placeholder)</span>
              </li>
              <li className="flex items-center gap-2.5">
                <Mail className="h-4 w-4 text-gold-400" />
                <span>concierge@roomza.sz</span>
              </li>
              <li className="flex items-center gap-2.5">
                <Instagram className="h-4 w-4 text-gold-400" />
                <span>@roomza.eswatini</span>
              </li>
              <li className="pt-2 flex flex-wrap gap-4 text-xs text-white/55">
                <Link href="/terms" className="hover:text-gold-300">
                  Terms of Stay
                </Link>
                <Link href="/privacy" className="hover:text-gold-300">
                  Privacy Policy
                </Link>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-12 flex flex-col items-center justify-between gap-4 border-t border-white/10 pt-8 text-xs text-white/50 sm:flex-row">
          <p>© {new Date().getFullYear()} ROOMZA Eswatini. All rights reserved.</p>
          <p className="inline-flex items-center gap-1.5 text-white/55">
            <Shield className="h-3.5 w-3.5 text-gold-400" />
            Smart-Lock Ready · Secure Verified Reservations
          </p>
        </div>
      </div>
    </footer>
  );
}
