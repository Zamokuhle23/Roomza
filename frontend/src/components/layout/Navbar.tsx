"use client";

import { AnimatePresence, motion } from "framer-motion";
import { Building2, CalendarDays, House, KeyRound, ListPlus, LogIn, LogOut, Menu, ShieldCheck, UserPlus, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useCustomerAuth } from "@/lib/customerAuth";

const navLinks = [
  { href: "/#how-it-works", label: "How It Works" },
  { href: "/properties", label: "Suites" },
  { href: "/#locations", label: "Locations" },
  { href: "/bookings/lookup", label: "Access Pass" },
];

export function Navbar() {
  const pathname = usePathname();
  const { customer, logout } = useCustomerAuth();
  const [scrolled, setScrolled] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const isHome = pathname === "/";
  const isAdmin = pathname?.startsWith("/admin-portal");
  const isRentals = Boolean(
    pathname === "/rentals" ||
      pathname?.startsWith("/rentals/") ||
      pathname?.startsWith("/landlord") ||
      pathname?.startsWith("/account/rentals")
  );

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 36);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  if (isAdmin) return null;

  const darkHeader = !isHome || scrolled;

  return (
    <header
      className={`fixed top-0 left-0 right-0 z-50 transition-all duration-500 ${
        darkHeader
          ? "bg-navy-900/90 backdrop-blur-xl border-b border-gold-400/15 py-3.5 shadow-lg"
          : "bg-gradient-to-b from-navy-950/80 via-navy-950/35 to-transparent py-5"
      }`}
    >
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        <Link href="/" className="group flex items-center gap-3">
          <div className="relative flex h-10 w-10 items-center justify-center rounded-xl border border-gold-400/40 bg-navy-800/90 transition-transform duration-300 group-hover:scale-105">
            <div className="h-4 w-4 rotate-45 border-[1.5px] border-gold-400" />
            <span className="absolute h-1.5 w-1.5 rounded-full bg-gold-300" />
          </div>
          <div>
            <span className="font-serif text-xl font-semibold tracking-[0.22em] text-white">
              ROOMZA
            </span>
            <span className="block text-[10px] uppercase tracking-[0.24em] text-gold-300/80">
              Eswatini
            </span>
          </div>
        </Link>

        <div className="hidden md:flex items-center gap-3 xl:gap-5">
          <div
            className="flex items-center rounded-full border border-gold-400/25 bg-navy-950/70 p-1 shadow-inner"
            role="tablist"
            aria-label="ROOMZA services"
          >
            <Link
              href="/"
              role="tab"
              aria-selected={!isRentals}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-[11px] font-bold uppercase tracking-wider transition ${
                !isRentals
                  ? "bg-gradient-to-r from-gold-400 to-gold-500 text-navy-950 shadow"
                  : "text-white/80 hover:text-gold-300"
              }`}
            >
              <CalendarDays className="h-3.5 w-3.5" />
              Bookings
            </Link>
            <Link
              href="/rentals"
              role="tab"
              aria-selected={isRentals}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-[11px] font-bold uppercase tracking-wider transition ${
                isRentals
                  ? "bg-gradient-to-r from-gold-400 to-gold-500 text-navy-950 shadow"
                  : "text-white/80 hover:text-gold-300"
              }`}
            >
              <House className="h-3.5 w-3.5" />
              Rentals
            </Link>
          </div>
          <nav className="hidden xl:flex items-center gap-5">
            {navLinks.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className="text-sm font-medium tracking-wide text-white/85 transition-colors hover:text-gold-300"
              >
                {item.label}
              </Link>
            ))}
          </nav>
        </div>

        <div className="hidden md:flex items-center gap-2 xl:gap-2.5">
          {customer ? (
            <>
              <div className="hidden lg:block text-right leading-tight">
                <p className="max-w-[120px] truncate text-xs font-semibold text-white">
                  {customer.full_name || customer.email}
                </p>
                <p className="text-[10px] uppercase tracking-wider text-gold-300/80">
                  {customer.can_book ? "Verified guest" : customer.identity_status.replace("_", " ")}
                </p>
              </div>
              <button
                type="button"
                onClick={logout}
                title="Sign out"
                className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-white/20 bg-white/5 text-white/80 transition hover:border-gold-400/60 hover:text-gold-300"
                aria-label="Sign out"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/5 px-3.5 py-2 text-xs font-semibold uppercase tracking-wider text-white transition hover:border-gold-400/60 hover:text-gold-300"
              >
                <LogIn className="h-3.5 w-3.5 text-gold-400" />
                Sign In
              </Link>
              <Link
                href="/register"
                className="inline-flex items-center gap-1.5 rounded-full border border-gold-400/40 bg-gold-400/10 px-3.5 py-2 text-xs font-semibold uppercase tracking-wider text-gold-200 transition hover:border-gold-300 hover:text-white"
              >
                <UserPlus className="h-3.5 w-3.5" />
                Register
              </Link>
            </>
          )}
          <Link
            href="/bookings/lookup"
            className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/5 px-3.5 py-2 text-xs font-medium uppercase tracking-wider text-white transition hover:border-gold-400/60 hover:text-gold-300"
          >
            <KeyRound className="h-3.5 w-3.5 text-gold-400" />
            My Booking
          </Link>
          <Link
            href="/account/rentals"
            className="hidden xl:inline-flex items-center gap-1.5 rounded-full border border-white/20 bg-white/5 px-3 py-2 text-xs font-medium uppercase tracking-wider text-white transition hover:border-gold-400/60 hover:text-gold-300"
          >
            <Building2 className="h-3.5 w-3.5 text-gold-400" />
            My Rentals
          </Link>
          <Link
            href="/landlord"
            className="hidden xl:inline-flex items-center gap-1.5 rounded-full border border-gold-400/40 bg-gold-400/10 px-3 py-2 text-xs font-semibold uppercase tracking-wider text-gold-200 transition hover:border-gold-300 hover:text-white"
          >
            <ListPlus className="h-3.5 w-3.5" />
            List Property
          </Link>
          <Link
            href="/properties"
            className="inline-flex items-center gap-2 rounded-full bg-gradient-to-r from-gold-400 to-gold-500 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-950 shadow-goldGlow transition hover:brightness-110"
          >
            Explore Rooms
          </Link>
          <Link
            href="/admin-portal"
            title="Admin Portal"
            className="ml-0.5 flex h-9 w-9 items-center justify-center rounded-full border border-white/15 text-white/70 transition hover:border-gold-400/50 hover:text-gold-300"
          >
            <ShieldCheck className="h-4 w-4" />
          </Link>
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen((v) => !v)}
          className="md:hidden flex h-10 w-10 items-center justify-center rounded-xl border border-white/20 bg-navy-800/70 text-white"
          aria-label="Toggle Menu"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      <AnimatePresence>
        {mobileOpen && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="md:hidden overflow-hidden border-t border-gold-400/15 bg-navy-900/95 backdrop-blur-xl"
          >
            <div className="flex flex-col gap-3 px-6 py-5">
              <div className="grid grid-cols-2 gap-2 rounded-2xl border border-gold-400/20 bg-navy-950/70 p-1.5" role="tablist" aria-label="ROOMZA services">
                <Link
                  href="/"
                  role="tab"
                  aria-selected={!isRentals}
                  onClick={() => setMobileOpen(false)}
                  className={`inline-flex items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-xs font-bold uppercase tracking-wider ${
                    !isRentals ? "bg-gold-400 text-navy-950" : "text-white/80"
                  }`}
                >
                  <CalendarDays className="h-3.5 w-3.5" />
                  Bookings
                </Link>
                <Link
                  href="/rentals"
                  role="tab"
                  aria-selected={isRentals}
                  onClick={() => setMobileOpen(false)}
                  className={`inline-flex items-center justify-center gap-2 rounded-xl px-3 py-2.5 text-xs font-bold uppercase tracking-wider ${
                    isRentals ? "bg-gold-400 text-navy-950" : "text-white/80"
                  }`}
                >
                  <House className="h-3.5 w-3.5" />
                  Rentals
                </Link>
              </div>
              {navLinks.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  className="py-1.5 text-base font-medium text-white/90 hover:text-gold-300"
                >
                  {item.label}
                </Link>
              ))}
              <div className="grid grid-cols-2 gap-2">
                <Link
                  href="/account/rentals"
                  onClick={() => setMobileOpen(false)}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-white/15 px-3 py-2.5 text-center text-xs font-semibold text-white/85"
                >
                  <Building2 className="h-3.5 w-3.5 text-gold-400" />
                  My Rentals
                </Link>
                <Link
                  href="/landlord"
                  onClick={() => setMobileOpen(false)}
                  className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-gold-400/40 bg-gold-400/10 px-3 py-2.5 text-center text-xs font-semibold text-gold-200"
                >
                  <ListPlus className="h-3.5 w-3.5" />
                  List Your Property
                </Link>
              </div>
              <div className="mt-2 flex flex-col gap-2 border-t border-white/10 pt-4">
                {customer ? (
                  <>
                    <p className="px-1 text-xs text-white/70">
                      Signed in as <strong className="text-white">{customer.full_name || customer.email}</strong>
                    </p>
                    <button
                      type="button"
                      onClick={() => {
                        logout();
                        setMobileOpen(false);
                      }}
                      className="rounded-xl border border-white/15 px-4 py-2.5 text-center text-sm text-white/80"
                    >
                      Sign out
                    </button>
                  </>
                ) : (
                  <div className="grid grid-cols-2 gap-2">
                    <Link
                      href="/login"
                      onClick={() => setMobileOpen(false)}
                      className="rounded-xl border border-white/15 px-4 py-2.5 text-center text-sm text-white/85"
                    >
                      Sign In
                    </Link>
                    <Link
                      href="/register"
                      onClick={() => setMobileOpen(false)}
                      className="rounded-xl border border-gold-400/40 bg-gold-400/10 px-4 py-2.5 text-center text-sm font-semibold text-gold-200"
                    >
                      Register
                    </Link>
                  </div>
                )}
                <Link
                  href="/bookings/lookup"
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl border border-white/15 px-4 py-2.5 text-center text-sm text-white/85"
                >
                  My Booking / Access Pass
                </Link>
                <Link
                  href="/properties"
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl bg-gradient-to-r from-gold-400 to-gold-500 px-4 py-3 text-center text-sm font-semibold text-navy-950"
                >
                  Explore Rooms
                </Link>
                <Link
                  href="/admin-portal"
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl border border-white/15 px-4 py-2.5 text-center text-sm text-white/80"
                >
                  Admin Portal
                </Link>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  );
}
