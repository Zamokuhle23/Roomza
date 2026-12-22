"use client";

import {
  AlertTriangle,
  Building2,
  CalendarDays,
  CheckCircle2,
  Clock,
  FileText,
  ImagePlus,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Send,
  Trash2,
  Wallet,
  X,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { formatDateTime, formatSZL } from "@/lib/format";
import type {
  CustomerProfile,
  LandlordDashboardData,
  LandlordProfile,
  LandlordProfileResponse,
  LandlordSettlement,
  Location,
  RentalApplication,
  RentalFee,
  RentalLandlordProperty,
  RentalRefund,
  RentalViewingRequest,
} from "@/types/roomza";

type LandlordTab = "overview" | "properties" | "viewings" | "applications" | "finance";

interface PropertyForm {
  id?: number;
  title: string;
  description: string;
  location: string;
  town: string;
  neighbourhood: string;
  address_hint: string;
  property_type: string;
  monthly_rent: string;
  bedrooms: string;
  bathrooms: string;
  furnished: string;
  amenities: string;
  ownership_authorization: string;
}

const EMPTY_FORM: PropertyForm = {
  title: "",
  description: "",
  location: "",
  town: "",
  neighbourhood: "",
  address_hint: "",
  property_type: "HOUSE",
  monthly_rent: "",
  bedrooms: "2",
  bathrooms: "1",
  furnished: "UNFURNISHED",
  amenities: "",
  ownership_authorization: "",
};

function money(amount: string, currency = "SZL") {
  return currency.toUpperCase() === "SZL" ? formatSZL(amount) : `${currency} ${amount}`;
}

function moderationTone(status: string): string {
  if (status === "APPROVED") return "border-emerald-300 bg-emerald-50 text-emerald-900";
  if (status === "PENDING") return "border-amber-300 bg-amber-50 text-amber-900";
  if (status === "REJECTED") return "border-rose-300 bg-rose-50 text-rose-900";
  return "border-navy-900/15 bg-alabaster-50 text-navy-700";
}

function availabilityTone(status: string): string {
  if (status === "AVAILABLE") return "bg-emerald-100 text-emerald-900";
  if (status === "RENTED") return "bg-navy-900 text-gold-300";
  if (status === "RESERVED") return "bg-amber-100 text-amber-900";
  return "bg-rose-100 text-rose-900";
}

export function LandlordDashboard({ token, customer }: { token: string; customer: CustomerProfile }) {
  const [profileResponse, setProfileResponse] = useState<LandlordProfileResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [tab, setTab] = useState<LandlordTab>("overview");

  const [dashboard, setDashboard] = useState<LandlordDashboardData | null>(null);
  const [properties, setProperties] = useState<RentalLandlordProperty[]>([]);
  const [viewings, setViewings] = useState<RentalViewingRequest[]>([]);
  const [applications, setApplications] = useState<RentalApplication[]>([]);
  const [fees, setFees] = useState<RentalFee[]>([]);
  const [refunds, setRefunds] = useState<RentalRefund[]>([]);
  const [settlements, setSettlements] = useState<LandlordSettlement[]>([]);
  const [locations, setLocations] = useState<Location[]>([]);

  const [regBusiness, setRegBusiness] = useState("");
  const [regPhone, setRegPhone] = useState(customer.phone || "");
  const [regPreferred, setRegPreferred] = useState("WHATSAPP");
  const [regTerms, setRegTerms] = useState(false);

  const [showPropertyForm, setShowPropertyForm] = useState(false);
  const [propertyForm, setPropertyForm] = useState<PropertyForm>({ ...EMPTY_FORM });
  const [formError, setFormError] = useState<string | null>(null);

  const profile: LandlordProfile | null = profileResponse?.profile || null;

  const flash = useCallback((message: string) => {
    setNotice(message);
    window.setTimeout(() => setNotice(null), 5000);
  }, []);

  const loadDashboard = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const prof = await roomzaApi.getLandlordProfile(token);
      setProfileResponse(prof);
      if (!prof.registered || !prof.profile) {
        setDashboard(null);
        return;
      }
      const [dash, props, views, apps, feeRows, refundRows, settlementRows, locationRows] = await Promise.all([
        roomzaApi.getLandlordDashboard(token),
        roomzaApi.getLandlordProperties(token),
        roomzaApi.getLandlordViewings(token),
        roomzaApi.getLandlordApplications(token),
        roomzaApi.getLandlordFees(token),
        roomzaApi.getLandlordRefunds(token),
        roomzaApi.getLandlordSettlements(token),
        roomzaApi.getLocations(),
      ]);
      setDashboard(dash);
      setProperties(props);
      setViewings(views);
      setApplications(apps);
      setFees(feeRows);
      setRefunds(refundRows);
      setSettlements(settlementRows);
      setLocations(locationRows);
      if (!propertyForm.location && locationRows.length > 0) {
        setPropertyForm((prev) => ({ ...prev, location: String(locationRows[0].id) }));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load your landlord dashboard.");
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  async function runAction(key: string, action: () => Promise<unknown>, successMessage?: string) {
    setBusy(key);
    setError(null);
    setNotice(null);
    try {
      await action();
      await loadDashboard();
      if (successMessage) flash(successMessage);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "That action could not be completed.");
    } finally {
      setBusy(null);
    }
  }

  async function submitRegistration(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (!regTerms) {
      setError("Accept the ROOMZA landlord terms and conditions before continuing.");
      return;
    }
    await runAction(
      "register",
      () =>
        roomzaApi.registerLandlord(
          {
            business_name: regBusiness.trim(),
            contact_phone: regPhone.trim(),
            preferred_contact: regPreferred,
            terms_accepted: true,
          },
          token
        ),
      "Landlord profile registered. Your account is pending verification while you prepare listings."
    );
  }

  function openNewProperty() {
    setFormError(null);
    setPropertyForm({
      ...EMPTY_FORM,
      location: locations[0] ? String(locations[0].id) : "",
    });
    setShowPropertyForm(true);
  }

  function openEditProperty(prop: RentalLandlordProperty) {
    setFormError(null);
    setPropertyForm({
      id: prop.id,
      title: prop.title,
      description: prop.description,
      location: String(prop.location.id),
      town: prop.town || "",
      neighbourhood: prop.neighbourhood || "",
      address_hint: prop.address_hint || "",
      property_type: prop.property_type,
      monthly_rent: prop.monthly_rent,
      bedrooms: String(prop.bedrooms),
      bathrooms: String(prop.bathrooms),
      furnished: prop.furnished,
      amenities: (prop.amenities || []).join(", "),
      ownership_authorization: prop.ownership_authorization || "",
    });
    setShowPropertyForm(true);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function saveProperty(event: React.FormEvent) {
    event.preventDefault();
    setFormError(null);
    if (!propertyForm.title.trim() || !propertyForm.description.trim() || !propertyForm.location) {
      setFormError("Title, description and location are required.");
      return;
    }
    const rent = Number(propertyForm.monthly_rent);
    if (Number.isNaN(rent) || rent <= 0) {
      setFormError("Enter a valid monthly rent greater than zero.");
      return;
    }
    if (!propertyForm.ownership_authorization.trim()) {
      setFormError("Provide ownership/authorisation information for moderation.");
      return;
    }
    const payload = {
      location: Number(propertyForm.location),
      title: propertyForm.title.trim(),
      description: propertyForm.description.trim(),
      town: propertyForm.town.trim(),
      neighbourhood: propertyForm.neighbourhood.trim(),
      address_hint: propertyForm.address_hint.trim(),
      property_type: propertyForm.property_type,
      monthly_rent: propertyForm.monthly_rent,
      bedrooms: Number(propertyForm.bedrooms),
      bathrooms: propertyForm.bathrooms,
      furnished: propertyForm.furnished,
      amenities: propertyForm.amenities
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
      ownership_authorization: propertyForm.ownership_authorization.trim(),
    };
    const key = propertyForm.id ? `edit-${propertyForm.id}` : "create-property";
    setBusy(key);
    setError(null);
    try {
      if (propertyForm.id) {
        await roomzaApi.updateLandlordProperty(propertyForm.id, payload, token);
        flash("Listing updated. Any approved listing is sent back to moderation after content or price changes.");
      } else {
        await roomzaApi.createLandlordProperty(payload, token);
        flash("Draft rental listing created. Upload at least one photo, then submit it for moderation.");
      }
      setShowPropertyForm(false);
      setPropertyForm({ ...EMPTY_FORM });
      await loadDashboard();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Could not save the rental property.");
    } finally {
      setBusy(null);
    }
  }

  async function uploadPhotos(propertyId: number, fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    const formData = new FormData();
    Array.from(fileList).forEach((file) => formData.append("images", file));
    await runAction(
      `photos-${propertyId}`,
      () => roomzaApi.uploadLandlordPropertyPhotos(propertyId, formData, token),
      "Property photographs uploaded securely."
    );
  }

  async function respondToViewing(reference: string, response: "AVAILABLE" | "UNAVAILABLE" | "CONTACT_ME") {
    await runAction(
      `respond-${reference}`,
      () => roomzaApi.respondLandlordViewing(reference, response, token, "Landlord Dashboard response"),
      response === "AVAILABLE"
        ? "Availability confirmed. The tenant has been sent payment details; the viewing is confirmed after verified payment."
        : response === "UNAVAILABLE"
          ? "Request declined and tenant notified."
          : "Contact request recorded for ROOMZA follow-up."
    );
  }

  if (loading && !profileResponse) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-alabaster-50 text-sm text-navy-700">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-gold-500" />
        Loading your landlord workspace...
      </div>
    );
  }

  if (!profile) {
    return (
      <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
        <div className="mx-auto max-w-2xl px-4 sm:px-6">
          <div className="rounded-3xl border border-navy-900/10 bg-white p-7 shadow-luxury sm:p-9">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-navy-900 text-gold-300">
              <Building2 className="h-6 w-6" />
            </div>
            <p className="mt-5 text-xs font-semibold uppercase tracking-[0.24em] text-gold-600">Landlord registration</p>
            <h1 className="mt-2 font-serif text-3xl font-semibold text-navy-900 sm:text-4xl">List your property on ROOMZA</h1>
            <p className="mt-3 text-sm leading-relaxed text-navy-700">
              Register as a landlord using your existing verified ROOMZA customer account ({customer.email}). New
              listings stay unpublished until you add photos, confirm ownership/authorisation details and ROOMZA approves
              the listing.
            </p>
            {error && (
              <div className="mt-4 rounded-2xl border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-900 flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                {error}
              </div>
            )}
            <form onSubmit={submitRegistration} className="mt-6 space-y-4">
              <div>
                <label htmlFor="landlord_business" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                  Business or landlord name
                </label>
                <input
                  id="landlord_business"
                  type="text"
                  value={regBusiness}
                  onChange={(event) => setRegBusiness(event.target.value)}
                  placeholder="e.g. Mamba Family Properties"
                  className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                />
              </div>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="landlord_phone" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                    Contact phone / WhatsApp
                  </label>
                  <input
                    id="landlord_phone"
                    type="tel"
                    value={regPhone}
                    onChange={(event) => setRegPhone(event.target.value)}
                    placeholder="+268 76XX XXXX"
                    className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                  />
                </div>
                <div>
                  <label htmlFor="landlord_contact_pref" className="text-xs font-semibold uppercase tracking-wider text-navy-600">
                    Preferred contact channel
                  </label>
                  <select
                    id="landlord_contact_pref"
                    value={regPreferred}
                    onChange={(event) => setRegPreferred(event.target.value)}
                    className="mt-1.5 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                  >
                    <option value="WHATSAPP">WhatsApp</option>
                    <option value="PHONE">Phone</option>
                    <option value="EMAIL">Email</option>
                  </select>
                </div>
              </div>
              <label className="flex items-start gap-3 rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4 text-sm text-navy-700">
                <input
                  type="checkbox"
                  checked={regTerms}
                  onChange={(event) => setRegTerms(event.target.checked)}
                  className="mt-1 h-4 w-4 rounded border-navy-300"
                />
                <span>
                  I confirm I am authorised to list rental property and accept the ROOMZA landlord terms and conditions
                  (version {profileResponse?.terms_version || "2026-01"}), including moderation, response deadlines,
                  refund review and dispute/penalty procedures.
                </span>
              </label>
              <button
                type="submit"
                disabled={busy === "register"}
                className="inline-flex w-full items-center justify-center gap-2 rounded-2xl bg-gradient-to-r from-gold-400 to-gold-500 px-5 py-3.5 text-xs font-bold uppercase tracking-wider text-navy-950 shadow-goldGlow transition hover:brightness-110 disabled:opacity-50"
              >
                {busy === "register" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Building2 className="h-4 w-4" />}
                Register as a landlord
              </button>
            </form>
          </div>
        </div>
      </div>
    );
  }

  const counts = dashboard?.counts;

  return (
    <div className="min-h-screen bg-alabaster-50 pt-28 pb-24">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 space-y-7">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-gold-600">ROOMZA Landlord Dashboard</p>
            <h1 className="mt-2 font-serif text-4xl font-semibold text-navy-900">{profile.business_name || customer.full_name}</h1>
            <p className="mt-2 text-sm text-navy-700/75">
              Manage rental listings, photos, availability and viewing requests.{" "}
              <span className="font-semibold text-navy-900">
                {profile.status === "VERIFIED" ? "Verified landlord" : profile.status === "PENDING" ? "Landlord verification pending" : "Landlord suspended"}
              </span>
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link href="/rentals" className="rounded-full border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold text-navy-800 hover:border-gold-400">
              View Rentals Marketplace
            </Link>
            <Link href="/account/rentals" className="rounded-full border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold text-navy-800 hover:border-gold-400">
              My Tenant Requests
            </Link>
            <button
              type="button"
              onClick={() => void loadDashboard()}
              className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-4 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        {notice && (
          <div className="flex items-start gap-2 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
            {notice}
          </div>
        )}
        {error && (
          <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            {error}
          </div>
        )}

        {counts && (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {[
              { label: "Active properties", value: counts.active_properties },
              { label: "Pending listings", value: counts.pending_listings },
              { label: "Viewing requests", value: counts.pending_viewing_requests },
              { label: "Confirmed viewings", value: counts.confirmed_viewings },
              {
                label: "Available landlord payable",
                value: money(
                  (dashboard?.settlement_ledgers || [])
                    .filter((ledger) => !["SETTLED", "ON_HOLD"].includes(ledger.status))
                    .reduce((sum, ledger) => sum + Number(ledger.available_balance || 0), 0)
                    .toFixed(2)
                ),
              },
            ].map((item) => (
              <div key={item.label} className="rounded-2xl border border-navy-900/10 bg-white p-4 shadow-sm">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-navy-500">{item.label}</p>
                <p className="mt-1.5 font-serif text-2xl font-semibold text-navy-900">{item.value}</p>
              </div>
            ))}
          </div>
        )}

        <div className="flex flex-wrap gap-1.5 rounded-2xl border border-navy-900/10 bg-white p-1.5 shadow-sm">
          {([
            { id: "overview" as const, label: "Overview", icon: CheckCircle2 },
            { id: "properties" as const, label: `Properties (${properties.length})`, icon: Building2 },
            { id: "viewings" as const, label: `Viewing Requests (${viewings.length})`, icon: CalendarDays },
            { id: "applications" as const, label: `Applications (${applications.length})`, icon: FileText },
            { id: "finance" as const, label: "Fees & Settlements", icon: Wallet },
          ]).map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-semibold transition ${
                  tab === item.id ? "bg-navy-900 text-gold-300 shadow" : "text-navy-700 hover:bg-alabaster-100"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </button>
            );
          })}
        </div>

        {tab === "overview" && dashboard && (
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm lg:col-span-4">
              <h2 className="font-serif text-2xl font-semibold text-navy-900">Reliability &amp; response history</h2>
              <p className="mt-1 text-xs text-navy-600">Your responses to viewing requests affect landlord reliability.</p>
              <div className="mt-5 space-y-3 text-sm">
                <div className="flex items-center justify-between rounded-2xl bg-alabaster-50 px-4 py-3">
                  <span className="text-navy-600">Reliability score</span>
                  <strong className="text-navy-900">{dashboard.response_history.reliability_score}%</strong>
                </div>
                <div className="flex items-center justify-between rounded-2xl bg-alabaster-50 px-4 py-3">
                  <span className="text-navy-600">Response rate</span>
                  <strong className="text-navy-900">{dashboard.response_history.response_rate}%</strong>
                </div>
                <div className="flex items-center justify-between rounded-2xl bg-alabaster-50 px-4 py-3">
                  <span className="text-navy-600">Responded</span>
                  <strong className="text-navy-900">
                    {dashboard.response_history.responded} / {dashboard.response_history.total_requested}
                  </strong>
                </div>
                <div className="flex items-center justify-between rounded-2xl bg-rose-50 px-4 py-3">
                  <span className="text-rose-700">Missed 5-minute responses</span>
                  <strong className="text-rose-900">{dashboard.response_history.missed}</strong>
                </div>
                <div className="flex items-center justify-between rounded-2xl bg-emerald-50 px-4 py-3">
                  <span className="text-emerald-700">Successful rentals</span>
                  <strong className="text-emerald-900">{counts?.successful_rentals || 0}</strong>
                </div>
              </div>
            </div>
            <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm lg:col-span-8">
              <h2 className="font-serif text-2xl font-semibold text-navy-900">Property performance</h2>
              {dashboard.property_performance.length === 0 ? (
                <div className="mt-6 rounded-2xl border border-dashed border-navy-900/20 p-8 text-center text-sm text-navy-600">
                  No rental listings yet. Open the Properties tab to create your first listing.
                </div>
              ) : (
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full min-w-[620px] text-left text-xs">
                    <thead className="border-b border-navy-900/10 text-[10px] uppercase tracking-wider text-navy-500">
                      <tr>
                        <th className="py-2.5 pr-3">Property</th>
                        <th className="py-2.5 pr-3">Moderation</th>
                        <th className="py-2.5 pr-3">Availability</th>
                        <th className="py-2.5 pr-3">Views</th>
                        <th className="py-2.5 pr-3">Viewings</th>
                        <th className="py-2.5">Rentals</th>
                      </tr>
                    </thead>
                    <tbody>
                      {dashboard.property_performance.map((item) => (
                        <tr key={item.property_id} className="border-b border-navy-900/5 text-navy-700">
                          <td className="py-3 pr-3 font-semibold text-navy-900">{item.title}</td>
                          <td className="py-3 pr-3">{item.moderation_status}</td>
                          <td className="py-3 pr-3">{item.availability_status}</td>
                          <td className="py-3 pr-3">{item.view_count}</td>
                          <td className="py-3 pr-3">{item.viewing_request_count}</td>
                          <td className="py-3">{item.successful_rental_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {dashboard.property_performance.some((item) => item.fee_quotes?.length) && (
                <div className="mt-5 rounded-2xl bg-alabaster-50 p-4 text-[11px] text-navy-700">
                  <p className="font-semibold text-navy-900">Configured fee preview</p>
                  {dashboard.property_performance.slice(0, 2).map((item) => (
                    <p key={item.property_id} className="mt-1.5">
                      <strong>{item.title}:</strong>{" "}
                      {item.fee_quotes
                        .map((fee) => `${fee.label} ${money(fee.amount, fee.currency)}`)
                        .join(" · ")}
                    </p>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {tab === "properties" && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-serif text-2xl font-semibold text-navy-900">My rental properties</h2>
                <p className="text-xs text-navy-600">All new and edited listings require ROOMZA moderation before publication.</p>
              </div>
              <button
                type="button"
                onClick={openNewProperty}
                className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300 hover:bg-navy-800"
              >
                <Plus className="h-3.5 w-3.5" />
                Add New Property
              </button>
            </div>

            {showPropertyForm && (
              <form onSubmit={saveProperty} className="rounded-3xl border border-gold-400/40 bg-white p-6 shadow-luxury space-y-5">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="font-serif text-2xl font-semibold text-navy-900">
                    {propertyForm.id ? "Edit rental property" : "Create a new rental listing"}
                  </h3>
                  <button type="button" onClick={() => setShowPropertyForm(false)} className="rounded-full border border-navy-900/15 p-2 text-navy-600">
                    <X className="h-4 w-4" />
                  </button>
                </div>
                {formError && (
                  <div className="rounded-2xl border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-800 flex items-start gap-2">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    {formError}
                  </div>
                )}
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Property title</label>
                    <input
                      type="text"
                      required
                      value={propertyForm.title}
                      onChange={(event) => setPropertyForm((prev) => ({ ...prev, title: event.target.value }))}
                      placeholder="e.g. Ngwane Park Family House"
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Description</label>
                    <textarea
                      rows={4}
                      required
                      value={propertyForm.description}
                      onChange={(event) => setPropertyForm((prev) => ({ ...prev, description: event.target.value }))}
                      placeholder="Describe the home, condition, security, utilities and what makes it suitable for a tenant."
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">ROOMZA location</label>
                    <select
                      required
                      value={propertyForm.location}
                      onChange={(event) => setPropertyForm((prev) => ({ ...prev, location: event.target.value }))}
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    >
                      <option value="">Select location</option>
                      {locations.map((loc) => (
                        <option key={loc.id} value={loc.id}>
                          {loc.name} — {loc.region}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Town</label>
                      <input
                        type="text"
                        value={propertyForm.town}
                        onChange={(event) => setPropertyForm((prev) => ({ ...prev, town: event.target.value }))}
                        placeholder="Manzini"
                        className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Neighbourhood</label>
                      <input
                        type="text"
                        value={propertyForm.neighbourhood}
                        onChange={(event) => setPropertyForm((prev) => ({ ...prev, neighbourhood: event.target.value }))}
                        placeholder="Ngwane Park"
                        className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Property type</label>
                    <select
                      value={propertyForm.property_type}
                      onChange={(event) => setPropertyForm((prev) => ({ ...prev, property_type: event.target.value }))}
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    >
                      <option value="HOUSE">House</option>
                      <option value="APARTMENT">Apartment</option>
                      <option value="TOWNHOUSE">Townhouse</option>
                      <option value="ROOM">Room</option>
                      <option value="COTTAGE">Cottage</option>
                      <option value="OTHER">Other</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Monthly rent (SZL)</label>
                    <input
                      type="number"
                      min={1}
                      step="0.01"
                      required
                      value={propertyForm.monthly_rent}
                      onChange={(event) => setPropertyForm((prev) => ({ ...prev, monthly_rent: event.target.value }))}
                      placeholder="4500"
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Bedrooms</label>
                      <input
                        type="number"
                        min={0}
                        value={propertyForm.bedrooms}
                        onChange={(event) => setPropertyForm((prev) => ({ ...prev, bedrooms: event.target.value }))}
                        className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Bathrooms</label>
                      <input
                        type="number"
                        min={0}
                        step="0.5"
                        value={propertyForm.bathrooms}
                        onChange={(event) => setPropertyForm((prev) => ({ ...prev, bathrooms: event.target.value }))}
                        className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Furnishing</label>
                    <select
                      value={propertyForm.furnished}
                      onChange={(event) => setPropertyForm((prev) => ({ ...prev, furnished: event.target.value }))}
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    >
                      <option value="UNFURNISHED">Unfurnished</option>
                      <option value="SEMI_FURNISHED">Semi-furnished</option>
                      <option value="FURNISHED">Furnished</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Neighbourhood / address hint (optional)</label>
                    <input
                      type="text"
                      value={propertyForm.address_hint}
                      onChange={(event) => setPropertyForm((prev) => ({ ...prev, address_hint: event.target.value }))}
                      placeholder="Near Ngwane Park shopping centre"
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">Amenities (comma separated)</label>
                    <input
                      type="text"
                      value={propertyForm.amenities}
                      onChange={(event) => setPropertyForm((prev) => ({ ...prev, amenities: event.target.value }))}
                      placeholder="Secure parking, Garden, Water tank"
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">
                      Ownership / authorisation information (private to ROOMZA moderators)
                    </label>
                    <textarea
                      rows={2}
                      required
                      value={propertyForm.ownership_authorization}
                      onChange={(event) => setPropertyForm((prev) => ({ ...prev, ownership_authorization: event.target.value }))}
                      placeholder="Describe your ownership or written authority to rent out this property. Do not paste ID numbers in public descriptions."
                      className="mt-1 w-full rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-3 text-sm focus:border-gold-400 focus:outline-none"
                    />
                  </div>
                </div>
                <div className="flex flex-wrap gap-3">
                  <button
                    type="submit"
                    disabled={busy === "create-property" || busy === `edit-${propertyForm.id}`}
                    className="inline-flex items-center gap-2 rounded-2xl bg-navy-900 px-6 py-3 text-xs font-semibold uppercase tracking-wider text-gold-300 disabled:opacity-50"
                  >
                    {busy === "create-property" || busy === `edit-${propertyForm.id}` ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <CheckCircle2 className="h-4 w-4" />
                    )}
                    {propertyForm.id ? "Save Changes" : "Create Draft Listing"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowPropertyForm(false)}
                    className="rounded-2xl border border-navy-900/15 bg-white px-5 py-3 text-xs font-semibold uppercase tracking-wider text-navy-700"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}

            {properties.length === 0 && !showPropertyForm ? (
              <div className="rounded-3xl border border-dashed border-navy-900/20 bg-white p-10 text-center">
                <Building2 className="mx-auto h-8 w-8 text-gold-600" />
                <h3 className="mt-3 font-serif text-2xl font-semibold text-navy-900">No rental properties yet</h3>
                <p className="mt-2 text-sm text-navy-600">Create a draft, add photos and submit it for ROOMZA moderation.</p>
              </div>
            ) : (
              <div className="space-y-5">
                {properties.map((prop) => (
                  <div key={prop.id} className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm">
                    <div className="flex flex-col gap-5 lg:flex-row">
                      <div className="h-44 w-full shrink-0 overflow-hidden rounded-2xl bg-navy-900 lg:w-64">
                        {prop.primary_image ? (
                          <img src={prop.primary_image} alt={prop.title} className="h-full w-full object-cover" />
                        ) : (
                          <div className="flex h-full w-full flex-col items-center justify-center gap-2 text-white/60">
                            <ImagePlus className="h-7 w-7 text-gold-400" />
                            <span className="text-xs">No photos yet</span>
                          </div>
                        )}
                      </div>
                      <div className="min-w-0 flex-1 space-y-3">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <h3 className="font-serif text-2xl font-semibold text-navy-900">{prop.title}</h3>
                            <p className="mt-0.5 text-xs text-navy-600">
                              {prop.location.name}{prop.neighbourhood ? ` · ${prop.neighbourhood}` : ""} · {prop.bedrooms} bed · {prop.bathrooms} bath · {prop.furnished_display}
                            </p>
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider ${moderationTone(prop.moderation_status)}`}>
                              {prop.moderation_display}
                            </span>
                            <span className={`rounded-full px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider ${availabilityTone(prop.availability_status)}`}>
                              {prop.availability_display}
                            </span>
                          </div>
                        </div>
                        <p className="text-sm text-navy-700 line-clamp-2">{prop.description}</p>
                        <p className="font-serif text-2xl font-semibold text-navy-900">
                          {money(prop.monthly_rent, prop.currency)}
                          <span className="text-xs font-normal text-navy-500">/month</span>
                        </p>
                        {prop.moderation_status === "REJECTED" && prop.rejection_reason && (
                          <div className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                            <strong>Moderation feedback:</strong> {prop.rejection_reason}
                          </div>
                        )}
                        {prop.moderation_status === "APPROVED" && prop.is_public && (
                          <p className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-emerald-700">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            Published on the ROOMZA Rentals marketplace
                          </p>
                        )}
                        {prop.moderation_status === "APPROVED" && !prop.is_public && (
                          <p className="inline-flex items-start gap-1.5 text-[11px] font-semibold text-amber-800">
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            Approved, but currently unavailable/not public. Update availability to AVAILABLE to publish.
                          </p>
                        )}
                        {prop.evidence_requested_at && (
                          <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
                            <strong>ROOMZA requested additional evidence</strong>{" "}
                            ({formatDateTime(prop.evidence_requested_at)}): {prop.evidence_request_note}
                          </div>
                        )}
                        {prop.moderation_status === "DRAFT" && (
                          <p className="text-[11px] text-navy-500">Draft not visible to tenants. Add at least one photo and ownership details, then submit for moderation.</p>
                        )}
                        {prop.moderation_status === "PENDING" && (
                          <p className="text-[11px] text-amber-700">Awaiting ROOMZA moderation — not yet published.</p>
                        )}
                        <div className="flex flex-wrap items-center gap-2 pt-2 text-xs text-navy-600">
                          <span>Views: <strong>{prop.view_count}</strong></span>
                          <span>· Viewings: <strong>{prop.viewing_request_count}</strong></span>
                          <span>· Rentals: <strong>{prop.successful_rental_count}</strong></span>
                          <span>· Photos: <strong>{prop.photos.length}</strong></span>
                        </div>

                        {prop.photos.length > 0 && (
                          <div className="flex flex-wrap gap-2 pt-1">
                            {prop.photos.map((photo) => (
                              <div key={photo.id} className="relative h-16 w-20 overflow-hidden rounded-xl border border-navy-900/10">
                                <img src={photo.url} alt={photo.caption || prop.title} className="h-full w-full object-cover" />
                                <button
                                  type="button"
                                  title="Delete photo"
                                  onClick={() => {
                                    if (!window.confirm("Remove this property photograph?")) return;
                                    void runAction(`delete-photo-${photo.id}`, () =>
                                      roomzaApi.deleteLandlordPropertyPhoto(prop.id, photo.id, token)
                                    );
                                  }}
                                  className="absolute right-1 top-1 rounded-full bg-navy-950/80 p-1 text-white hover:bg-rose-600"
                                >
                                  <X className="h-3 w-3" />
                                </button>
                              </div>
                            ))}
                          </div>
                        )}

                        <div className="flex flex-wrap gap-2 border-t border-navy-900/10 pt-4">
                          {prop.moderation_status !== "ARCHIVED" && (
                            <button
                              type="button"
                              onClick={() => openEditProperty(prop)}
                              className="inline-flex items-center gap-1.5 rounded-xl border border-navy-900/15 bg-white px-3.5 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400"
                            >
                              <Pencil className="h-3.5 w-3.5" />
                              Edit
                            </button>
                          )}
                          {["DRAFT", "REJECTED"].includes(prop.moderation_status) && (
                            <button
                              type="button"
                              disabled={busy === `submit-${prop.id}`}
                              onClick={() =>
                                void runAction(
                                  `submit-${prop.id}`,
                                  () => roomzaApi.submitLandlordProperty(prop.id, token),
                                  "Listing submitted for ROOMZA moderation."
                                )
                              }
                              className="inline-flex items-center gap-1.5 rounded-xl bg-navy-900 px-3.5 py-2 text-xs font-semibold text-gold-300 disabled:opacity-50"
                            >
                              <Send className="h-3.5 w-3.5" />
                              Submit for moderation
                            </button>
                          )}
                          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-navy-900/15 bg-white px-3.5 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400">
                            <ImagePlus className="h-3.5 w-3.5 text-gold-600" />
                            {busy === `photos-${prop.id}` ? "Uploading..." : "Upload photos"}
                            <input
                              type="file"
                              accept="image/jpeg,image/png,image/webp"
                              multiple
                              className="sr-only"
                              onChange={(event) => {
                                void uploadPhotos(prop.id, event.target.files);
                                event.target.value = "";
                              }}
                            />
                          </label>
                          {prop.availability_status !== "AVAILABLE" && (
                            <button
                              type="button"
                              disabled={busy === `availability-${prop.id}`}
                              onClick={() =>
                                void runAction(
                                  `availability-${prop.id}`,
                                  () => roomzaApi.updateLandlordPropertyAvailability(prop.id, "AVAILABLE", token),
                                  "Availability updated to available."
                                )
                              }
                              className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-emerald-800 hover:border-emerald-400 disabled:opacity-50"
                            >
                              Mark available
                            </button>
                          )}
                          {prop.availability_status !== "RENTED" && (
                            <button
                              type="button"
                              disabled={busy === `availability-${prop.id}`}
                              onClick={() =>
                                void runAction(
                                  `availability-${prop.id}`,
                                  () => roomzaApi.updateLandlordPropertyAvailability(prop.id, "RENTED", token),
                                  "Property marked as rented."
                                )
                              }
                              className="rounded-xl border border-navy-900/15 bg-white px-3.5 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400 disabled:opacity-50"
                            >
                              Mark rented
                            </button>
                          )}
                          {prop.availability_status !== "UNAVAILABLE" && prop.availability_status !== "RENTED" && (
                            <button
                              type="button"
                              disabled={busy === `availability-${prop.id}`}
                              onClick={() =>
                                void runAction(
                                  `availability-${prop.id}`,
                                  () => roomzaApi.updateLandlordPropertyAvailability(prop.id, "UNAVAILABLE", token),
                                  "Availability updated to unavailable."
                                )
                              }
                              className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-800 hover:border-amber-400 disabled:opacity-50"
                            >
                              Temporarily deactivate
                            </button>
                          )}
                          {prop.moderation_status !== "ARCHIVED" && (
                            <button
                              type="button"
                              disabled={busy === `archive-${prop.id}`}
                              onClick={() => {
                                if (!window.confirm("Archive this listing? It will no longer appear to tenants.")) return;
                                void runAction(
                                  `archive-${prop.id}`,
                                  () => roomzaApi.archiveLandlordProperty(prop.id, token),
                                  "Listing archived."
                                );
                              }}
                              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-800 hover:border-rose-400 disabled:opacity-50"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                              Archive
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {tab === "viewings" && (
          <div className="space-y-5">
            <div>
              <h2 className="font-serif text-2xl font-semibold text-navy-900">Viewing requests</h2>
              <p className="text-xs text-navy-600">
                The five-minute response window is enforced by the backend. Late replies cannot approve an expired request.
              </p>
            </div>
            {viewings.length === 0 ? (
              <div className="rounded-3xl border border-dashed border-navy-900/20 bg-white p-10 text-center text-sm text-navy-600">
                No viewing requests yet. Keep your listings accurate and respond quickly when a tenant requests a viewing.
              </div>
            ) : (
              viewings.map((viewing) => (
                <div key={viewing.id} className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="text-[10px] font-semibold uppercase tracking-[0.2em] text-gold-600">Viewing request</p>
                      <h3 className="mt-1 font-serif text-2xl font-semibold text-navy-900">{viewing.property.title}</h3>
                      <p className="mt-1 text-xs text-navy-600">
                        {viewing.reference} · {viewing.tenant_name || "ROOMZA tenant"} · Preferred {formatDateTime(viewing.preferred_datetime)}
                      </p>
                    </div>
                    <span className="rounded-full border border-navy-900/10 bg-alabaster-50 px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-800">
                      {viewing.status_display}
                    </span>
                  </div>
                  {viewing.status === "AWAITING_LANDLORD_CONFIRMATION" && (
                    <div className="rounded-2xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900">
                      <p className="flex items-center gap-2 font-semibold">
                        <Clock className="h-4 w-4" />
                        Respond before {formatDateTime(viewing.landlord_response_deadline)}
                      </p>
                      <div className="mt-3 flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={busy === `respond-${viewing.reference}`}
                          onClick={() => void respondToViewing(viewing.reference, "AVAILABLE")}
                          className="rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                        >
                          Yes, available
                        </button>
                        <button
                          type="button"
                          disabled={busy === `respond-${viewing.reference}`}
                          onClick={() => void respondToViewing(viewing.reference, "UNAVAILABLE")}
                          className="rounded-xl bg-rose-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
                        >
                          No, already rented / unavailable
                        </button>
                        <button
                          type="button"
                          disabled={busy === `respond-${viewing.reference}`}
                          onClick={() => void respondToViewing(viewing.reference, "CONTACT_ME")}
                          className="rounded-xl border border-amber-400 bg-white px-4 py-2.5 text-xs font-semibold text-amber-900 hover:border-amber-500 disabled:opacity-50"
                        >
                          Contact me
                        </button>
                      </div>
                      <p className="mt-2 text-[11px] text-amber-800">
                        A WhatsApp availability prompt was also sent. If you do not respond in time this request expires and
                        a missed response is recorded.
                      </p>
                    </div>
                  )}
                  {viewing.landlord_response && (
                    <p className="text-xs text-navy-600">
                      Recorded response: <strong>{viewing.landlord_response}</strong>
                      {viewing.landlord_responded_at ? ` at ${formatDateTime(viewing.landlord_responded_at)}` : ""}
                      {viewing.landlord_response_channel ? ` via ${viewing.landlord_response_channel}` : ""}
                    </p>
                  )}
                  {viewing.status === "LANDLORD_CONFIRMED_AWAITING_PAYMENT" && (
                    <p className="text-xs text-navy-700">Tenant has been sent the reservation fee payment instructions. Viewing is confirmed only after verified payment.</p>
                  )}
                  {viewing.appointment && (
                    <p className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
                      Confirmed appointment: {formatDateTime(viewing.appointment.scheduled_for)} ({viewing.appointment.status_display})
                    </p>
                  )}
                  {viewing.status === "EXPIRED_NO_RESPONSE" && (
                    <p className="text-xs text-rose-800">This request expired after five minutes without a response and was recorded against your reliability history.</p>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {tab === "applications" && (
          <div className="space-y-5">
            <div>
              <h2 className="font-serif text-2xl font-semibold text-navy-900">Rental applications</h2>
              <p className="text-xs text-navy-600">
                A viewing or application is not a completed rental. Both required confirmations are recorded before ROOMZA marks a rental successful.
              </p>
            </div>
            {applications.length === 0 ? (
              <div className="rounded-3xl border border-dashed border-navy-900/20 bg-white p-10 text-center text-sm text-navy-600">
                No rental applications yet. Tenants can submit an application after a confirmed viewing.
              </div>
            ) : (
              applications.map((application) => (
                <div key={application.id} className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h3 className="font-serif text-2xl font-semibold text-navy-900">{application.property_title}</h3>
                      <p className="mt-1 text-xs text-navy-600">
                        {application.reference} · Tenant {application.tenant_name} ({application.tenant_email || application.tenant_phone})
                      </p>
                    </div>
                    <span className="rounded-full border border-navy-900/10 bg-alabaster-50 px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-800">
                      {application.status_display}
                    </span>
                  </div>
                  {application.message && <p className="rounded-2xl bg-alabaster-50 p-3.5 text-xs text-navy-700">{application.message}</p>}
                  {application.move_in_date && <p className="text-xs text-navy-600">Preferred move-in: {application.move_in_date}</p>}
                  <div className="grid gap-2 text-xs sm:grid-cols-2">
                    <div className="rounded-xl border border-navy-900/10 p-3">
                      <p className="font-semibold text-navy-900">Landlord completion confirmation</p>
                      <p className="mt-1 text-navy-600">
                        {application.landlord_completion_confirmed_at ? `Confirmed ${formatDateTime(application.landlord_completion_confirmed_at)}` : "Not yet confirmed"}
                      </p>
                      {application.landlord_completion_note && (
                        <p className="mt-1 text-[11px] text-navy-500">{application.landlord_completion_note}</p>
                      )}
                    </div>
                    <div className="rounded-xl border border-navy-900/10 p-3">
                      <p className="font-semibold text-navy-900">Tenant completion confirmation</p>
                      <p className="mt-1 text-navy-600">
                        {application.tenant_completion_confirmed_at ? `Confirmed ${formatDateTime(application.tenant_completion_confirmed_at)}` : "Not yet confirmed"}
                      </p>
                      {application.tenant_completion_note && (
                        <p className="mt-1 text-[11px] text-navy-500">{application.tenant_completion_note}</p>
                      )}
                    </div>
                  </div>
                  {application.settlement && (
                    <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-semibold text-navy-900">Settlement calculation</p>
                        <span className="rounded-full border border-navy-900/10 bg-white px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-800">
                          {application.settlement.status_display}
                        </span>
                      </div>
                      <div className="grid gap-1.5 text-navy-700 sm:grid-cols-2">
                        <p>Gross tenant payment: <strong>{money(application.settlement.gross_tenant_payment, application.settlement.currency)}</strong></p>
                        <p>Roomza finder&apos;s fee: <strong>{money(application.settlement.roomza_finder_fee, application.settlement.currency)}</strong></p>
                        <p>Listing fee deducted: <strong>{money(application.settlement.roomza_listing_fee, application.settlement.currency)}</strong></p>
                        <p>Your payable: <strong>{money(application.settlement.landlord_payable, application.settlement.currency)}</strong></p>
                        <p>Available for manual settlement: <strong>{money(application.settlement.available_balance, application.settlement.currency)}</strong></p>
                        {application.settlement.adjustment_decreases && (
                          <p>Adjustments/refunds: <strong>{money(application.settlement.adjustment_decreases, application.settlement.currency)}</strong></p>
                        )}
                      </div>
                      {application.settlement.status === "ON_HOLD" && (
                        <p className="text-amber-800">On hold while a tenant dispute or refund review is pending.</p>
                      )}
                    </div>
                  )}
                  {application.fees.length > 0 && (
                    <div className="space-y-2">
                      {application.fees.map((fee) => (
                        <div key={`${fee.id || fee.fee_id}-${fee.fee_type}`} className="rounded-xl border border-navy-900/10 bg-alabaster-50 p-3 text-xs flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <p className="font-semibold text-navy-900">{fee.fee_type_display || fee.fee_type} · {money(fee.amount, fee.currency)}</p>
                            <p className="text-navy-600">{fee.description}</p>
                          </div>
                          <span className="rounded-full bg-white px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-700 border border-navy-900/10">
                            {fee.status_display || fee.status}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="flex flex-wrap gap-2 border-t border-navy-900/10 pt-3">
                    {["APPLICATION_SUBMITTED", "AGREEMENT_PENDING"].includes(application.status) && !application.landlord_completion_confirmed_at && (
                      <button
                        type="button"
                        disabled={busy === `confirm-app-${application.id}`}
                        onClick={() => {
                          const note = window.prompt("Record your landlord completion confirmation. The tenant must still confirm the outcome in their account before settlement.", "Rental agreement completed; awaiting tenant confirmation");
                          if (note === null) return;
                          void runAction(
                            `confirm-app-${application.id}`,
                            () => roomzaApi.confirmLandlordApplicationCompletion(application.id, token, note),
                            "Landlord completion recorded. The tenant must now confirm the rental outcome in My Rentals before ROOMZA calculates settlement; your confirmation alone cannot release funds."
                          );
                        }}
                        className="rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
                      >
                        Record rental completed (tenant confirmation required)
                      </button>
                    )}
                    {["APPLICATION_SUBMITTED", "AGREEMENT_PENDING"].includes(application.status) && (
                      <button
                        type="button"
                        disabled={busy === `cancel-app-${application.id}`}
                        onClick={() => {
                          const reason = window.prompt("Reason for cancelling this rental application.", "Application withdrawn");
                          if (reason === null) return;
                          void runAction(
                            `cancel-app-${application.id}`,
                            () => roomzaApi.cancelLandlordApplication(application.id, token, reason),
                            "Rental application cancelled."
                          );
                        }}
                        className="rounded-xl border border-navy-900/15 bg-white px-4 py-2.5 text-xs font-semibold text-navy-700 hover:border-rose-300 disabled:opacity-50"
                      >
                        Cancel application
                      </button>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {tab === "finance" && (
          <div className="space-y-6">
            <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm space-y-4">
              <div>
                <h2 className="font-serif text-2xl font-semibold text-navy-900">Landlord payable &amp; transaction status</h2>
                <p className="mt-1 text-xs leading-relaxed text-navy-600">
                  No upfront listing fee is charged to landlords. After the tenant confirms a successful rental, ROOMZA
                  calculates gross tenant payment minus ROOMZA finder&apos;s fee, listing fee and authorised deductions.
                  Eligible balances are paid only through the manual settlement workflow with an administrator payout
                  reference. ROOMZA never automatically transfers funds.
                </p>
              </div>
              {(dashboard?.settlement_ledgers || []).length === 0 ? (
                <p className="rounded-2xl border border-dashed border-navy-900/15 p-6 text-sm text-navy-600">
                  No settlement balances yet. A ledger is created only when the tenant confirms a successful rental.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[980px] text-left text-xs">
                    <thead className="border-b border-navy-900/10 text-[10px] uppercase tracking-wider text-navy-500">
                      <tr>
                        <th className="py-2.5 pr-3">Application</th>
                        <th className="py-2.5 pr-3">Gross tenant payment</th>
                        <th className="py-2.5 pr-3">Roomza finder fee</th>
                        <th className="py-2.5 pr-3">Listing fee deducted</th>
                        <th className="py-2.5 pr-3">Payable</th>
                        <th className="py-2.5 pr-3">Settled</th>
                        <th className="py-2.5 pr-3">Pending settlement</th>
                        <th className="py-2.5 pr-3">Available</th>
                        <th className="py-2.5">Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(dashboard?.settlement_ledgers || []).map((ledger) => (
                        <tr key={ledger.id} className="border-b border-navy-900/5 text-navy-700">
                          <td className="py-3 pr-3">
                            <span className="font-mono font-semibold text-navy-900">{ledger.application_reference}</span>
                            <br />
                            <span className="text-[10px] text-navy-500">{ledger.property_title} · Ledger #{ledger.id}</span>
                          </td>
                          <td className="py-3 pr-3">{money(ledger.gross_tenant_payment, ledger.currency)}</td>
                          <td className="py-3 pr-3">{money(ledger.roomza_finder_fee, ledger.currency)}</td>
                          <td className="py-3 pr-3">{money(ledger.roomza_listing_fee, ledger.currency)}</td>
                          <td className="py-3 pr-3 font-semibold text-navy-900">{money(ledger.landlord_payable, ledger.currency)}</td>
                          <td className="py-3 pr-3">{money(ledger.settled_total, ledger.currency)}</td>
                          <td className="py-3 pr-3">{money(ledger.pending_settlements, ledger.currency)}</td>
                          <td className="py-3 pr-3 font-semibold text-emerald-800">{money(ledger.available_balance, ledger.currency)}</td>
                          <td className="py-3">
                            <span className="rounded-full border border-navy-900/10 bg-alabaster-50 px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-800">
                              {ledger.status_display}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {(dashboard?.settlement_ledgers || []).some((ledger) => ledger.adjustments.length > 0) && (
                <div className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs text-navy-700">
                  <p className="font-semibold text-navy-900">Approved adjustments and refunds</p>
                  {(dashboard?.settlement_ledgers || []).flatMap((ledger) =>
                    ledger.adjustments.map((adjustment) => (
                      <p key={adjustment.id} className="mt-1.5">
                        Ledger #{ledger.id}: {adjustment.direction_display} {money(adjustment.amount, ledger.currency)} ·{" "}
                        {adjustment.kind_display} · {adjustment.reason}
                      </p>
                    ))
                  )}
                </div>
              )}
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm">
                <h2 className="font-serif text-2xl font-semibold text-navy-900">Manual settlement records</h2>
                <p className="mt-1 text-xs text-navy-600">
                  Only authorised ROOMZA administrators can create and mark settlements paid after an actual manual
                  transfer. A settlement reserves available balance while pending/approved and requires a payout reference
                  to complete.
                </p>
                {settlements.length === 0 ? (
                  <p className="mt-4 text-sm text-navy-600">No settlement records yet.</p>
                ) : (
                  <div className="mt-4 space-y-2">
                    {settlements.map((settlement) => (
                      <div key={settlement.id} className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-3.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-navy-700">{settlement.reference}</span>
                          <span className="rounded-full bg-white px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-800 border border-navy-900/10">
                            {settlement.status_display}
                          </span>
                        </div>
                        <p className="mt-1.5 font-semibold text-navy-900">
                          {money(settlement.amount, settlement.currency)}
                          {settlement.ledger_application_reference ? ` · ${settlement.ledger_application_reference}` : ""}
                        </p>
                        {settlement.manual_reference && (
                          <p className="mt-1 text-navy-600">Payout reference: <span className="font-mono">{settlement.manual_reference}</span></p>
                        )}
                        {settlement.notes && <p className="mt-1 text-navy-600">{settlement.notes}</p>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <div className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm">
                <h2 className="font-serif text-2xl font-semibold text-navy-900">Refund requests on tenant fees</h2>
                {refunds.length === 0 ? (
                  <p className="mt-4 text-sm text-navy-600">No refund requests recorded for your listings.</p>
                ) : (
                  <div className="mt-4 space-y-2">
                    {refunds.map((refund) => (
                      <div key={refund.id} className="rounded-2xl border border-navy-900/10 bg-alabaster-50 p-3.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-navy-900">{refund.fee_type_display} · {refund.property_title}</span>
                          <span className="rounded-full bg-white px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-navy-800 border border-navy-900/10">
                            {refund.status_display}
                          </span>
                        </div>
                        <p className="mt-1 text-navy-600">
                          Requested {money(refund.requested_amount, refund.currency)} · Eligible {money(refund.eligible_amount, refund.currency)} · Approved {money(refund.approved_amount, refund.currency)}
                        </p>
                        <p className="mt-1 text-navy-600">{refund.reason}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
