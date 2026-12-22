"use client";

import { ArrowLeft, Loader2, LogIn, ShieldCheck, UserPlus } from "lucide-react";
import Link from "next/link";
import { useCustomerAuth } from "@/lib/customerAuth";
import { LandlordDashboard } from "@/components/rentals/LandlordDashboard";

export default function LandlordPage() {
  const { customer, accessToken, loading } = useCustomerAuth();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-alabaster-50 text-sm text-navy-700">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-gold-500" />
        Checking your ROOMZA account...
      </div>
    );
  }

  if (!customer || !accessToken) {
    return (
      <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
        <div className="mx-auto max-w-xl px-4">
          <Link href="/rentals" className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-navy-600 hover:text-navy-900">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Rentals
          </Link>
          <div className="mt-5 rounded-3xl border border-gold-400/45 bg-white p-8 text-center shadow-luxury">
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-navy-900 text-gold-300">
              <ShieldCheck className="h-6 w-6" />
            </div>
            <h1 className="mt-4 font-serif text-3xl font-semibold text-navy-900">Sign in to list your property</h1>
            <p className="mt-2 text-sm leading-relaxed text-navy-700">
              Landlords use the same shared ROOMZA customer account and identity verification as tenants. Sign in or
              create your account first, then complete landlord registration.
            </p>
            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <Link
                href="/login?next=%2Flandlord"
                className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
              >
                <LogIn className="h-4 w-4" />
                Sign In
              </Link>
              <Link
                href="/register?next=%2Flandlord"
                className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 bg-white px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-navy-800 hover:border-gold-400"
              >
                <UserPlus className="h-4 w-4 text-gold-600" />
                Create Account
              </Link>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (!customer.can_book) {
    return (
      <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
        <div className="mx-auto max-w-xl px-4">
          <Link href="/rentals" className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-navy-600 hover:text-navy-900">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Rentals
          </Link>
          <div className="mt-5 rounded-3xl border border-amber-300 bg-amber-50 p-8 text-center shadow-sm">
            <ShieldCheck className="mx-auto h-10 w-10 text-amber-600" />
            <h1 className="mt-4 font-serif text-3xl font-semibold text-navy-900">Identity verification required</h1>
            <p className="mt-2 text-sm leading-relaxed text-navy-800">
              Your ROOMZA account ({customer.email}) is linked, but landlord tools require completed identity
              verification. Current status: <strong>{customer.identity_status.replace("_", " ")}</strong>.
            </p>
            <p className="mt-2 text-xs text-navy-700">
              Complete verification through the secure ROOMZA WhatsApp registration/link process, then return here.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return <LandlordDashboard token={accessToken} customer={customer} />;
}
