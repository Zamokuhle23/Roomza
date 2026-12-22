"use client";

import {
  AlertTriangle,
  Building2,
  CheckCircle2,
  CircleDollarSign,
  Clock,
  FileText,
  Loader2,
  RefreshCw,
  Scale,
  ScrollText,
  ShieldCheck,
  Users,
  Wallet,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { ApiError, roomzaApi } from "@/lib/api";
import { formatDateTime, formatSZL } from "@/lib/format";
import type {
  LandlordIncident,
  LandlordProfile,
  LandlordSettlement,
  RentalAdminOverview,
  RentalAdminProperty,
  RentalAdminTransaction,
  RentalAuditLogEntry,
  RentalDispute,
  RentalFee,
  RentalFeeRule,
  RentalPenaltyRule,
  RentalRefund,
  RentalRevenueReport,
  RentalSettlementLedger,
  RentalViewingRequest,
} from "@/types/roomza";

type RentalsAdminTab =
  | "overview"
  | "properties"
  | "landlords"
  | "viewings"
  | "finance"
  | "rules"
  | "disputes"
  | "audit";

function money(value: string | number | null | undefined, currency = "SZL") {
  const text = String(value ?? "0");
  return currency.toUpperCase() === "SZL" ? formatSZL(text) : `${currency} ${text}`;
}

function statusBadge(status: string) {
  const normalized = status.toUpperCase();
  if (["APPROVED", "VERIFIED", "PAID", "SUCCESSFUL", "PROCESSED", "RESOLVED", "UPHELD", "RENTAL_SUCCESSFUL", "VIEWING_RESERVED"].includes(normalized)) {
    return "border-emerald-300 bg-emerald-50 text-emerald-800";
  }
  if (["REJECTED", "FAILED", "SUSPENDED", "REQUIRES_REVIEW", "EXPIRED", "CANCELLED"].includes(normalized)) {
    return "border-rose-300 bg-rose-50 text-rose-800";
  }
  return "border-amber-300 bg-amber-50 text-amber-900";
}

export function RentalsAdminPanel({ token }: { token: string }) {
  const [tab, setTab] = useState<RentalsAdminTab>("overview");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [overview, setOverview] = useState<RentalAdminOverview | null>(null);
  const [revenue, setRevenue] = useState<RentalRevenueReport | null>(null);
  const [properties, setProperties] = useState<RentalAdminProperty[]>([]);
  const [landlords, setLandlords] = useState<LandlordProfile[]>([]);
  const [viewings, setViewings] = useState<RentalViewingRequest[]>([]);
  const [fees, setFees] = useState<RentalFee[]>([]);
  const [transactions, setTransactions] = useState<RentalAdminTransaction[]>([]);
  const [refunds, setRefunds] = useState<RentalRefund[]>([]);
  const [settlements, setSettlements] = useState<LandlordSettlement[]>([]);
  const [ledgers, setLedgers] = useState<RentalSettlementLedger[]>([]);
  const [feeRules, setFeeRules] = useState<RentalFeeRule[]>([]);
  const [penaltyRules, setPenaltyRules] = useState<RentalPenaltyRule[]>([]);
  const [incidents, setIncidents] = useState<LandlordIncident[]>([]);
  const [disputes, setDisputes] = useState<RentalDispute[]>([]);
  const [auditLogs, setAuditLogs] = useState<RentalAuditLogEntry[]>([]);

  const [propertyFilter, setPropertyFilter] = useState("PENDING");
  const [landlordFilter, setLandlordFilter] = useState("ALL");
  const [viewingFilter, setViewingFilter] = useState("ALL");

  const [newRule, setNewRule] = useState({
    name: "",
    fee_type: "VIEWING_RESERVATION",
    amount_type: "FIXED",
    fixed_amount: "100",
    percentage: "0",
    property: "",
    refundable: true,
    refund_percentage: "100",
    refund_window_hours: "0",
    refund_policy_note: "",
    priority: "0",
  });
  const [newPenaltyRule, setNewPenaltyRule] = useState({
    name: "",
    incident_type: "MISREPRESENTATION",
    amount_type: "FIXED",
    fixed_amount: "0",
    percentage: "0",
    requires_contract_confirmation: true,
    description: "",
  });
  const [settlementForm, setSettlementForm] = useState({
    ledger_id: "",
    landlord_id: "",
    rental_property_id: "",
    amount: "",
    payout_phone: "",
    manual_reference: "",
    notes: "",
  });

  const flash = useCallback((message: string) => {
    setNotice(message);
    window.setTimeout(() => setNotice(null), 5000);
  }, []);

  const loadTab = useCallback(async (current: RentalsAdminTab = tab) => {
    setLoading(true);
    setError(null);
    try {
      if (current === "overview") {
        setOverview(await roomzaApi.getAdminRentalOverview(token));
      } else if (current === "properties") {
        setProperties(await roomzaApi.getAdminRentalProperties(token, { moderation_status: propertyFilter }));
      } else if (current === "landlords") {
        setLandlords(await roomzaApi.getAdminRentalLandlords(token, { status: landlordFilter }));
      } else if (current === "viewings") {
        setViewings(await roomzaApi.getAdminRentalViewings(token, { status: viewingFilter }));
      } else if (current === "finance") {
        const [feeRows, txRows, refundRows, settlementRows, ledgerRows, rev] = await Promise.all([
          roomzaApi.getAdminRentalFees(token),
          roomzaApi.getAdminRentalTransactions(token),
          roomzaApi.getAdminRentalRefunds(token),
          roomzaApi.getAdminRentalSettlements(token),
          roomzaApi.getAdminRentalLedgers(token),
          roomzaApi.getAdminRentalRevenue(token),
        ]);
        setFees(feeRows);
        setTransactions(txRows);
        setRefunds(refundRows);
        setSettlements(settlementRows);
        setLedgers(ledgerRows);
        setRevenue(rev);
      } else if (current === "rules") {
        const [feeRuleRows, penaltyRuleRows] = await Promise.all([
          roomzaApi.getAdminRentalFeeRules(token),
          roomzaApi.getAdminRentalPenaltyRules(token),
        ]);
        setFeeRules(feeRuleRows);
        setPenaltyRules(penaltyRuleRows);
      } else if (current === "disputes") {
        const [incidentRows, disputeRows] = await Promise.all([
          roomzaApi.getAdminRentalIncidents(token),
          roomzaApi.getAdminRentalDisputes(token),
        ]);
        setIncidents(incidentRows);
        setDisputes(disputeRows);
      } else if (current === "audit") {
        setAuditLogs(await roomzaApi.getAdminRentalAuditLogs(token, { limit: 150 }));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load rentals admin data.");
    } finally {
      setLoading(false);
    }
  }, [token, tab, propertyFilter, landlordFilter, viewingFilter]);

  useEffect(() => {
    void loadTab(tab);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, propertyFilter, landlordFilter, viewingFilter, token]);

  async function act(key: string, action: () => Promise<unknown>, message?: string) {
    setError(null);
    setNotice(null);
    setLoading(true);
    try {
      await action();
      await loadTab(tab);
      if (message) flash(message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "That admin action could not be completed.");
      setLoading(false);
    }
  }

  const tabs: { id: RentalsAdminTab; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
    { id: "overview", label: "Overview", icon: CheckCircle2 },
    { id: "properties", label: "Listings Moderation", icon: Building2 },
    { id: "landlords", label: "Landlords", icon: Users },
    { id: "viewings", label: "Viewing Deadlines", icon: Clock },
    { id: "finance", label: "Fees, Refunds & Settlements", icon: Wallet },
    { id: "rules", label: "Fee & Penalty Rules", icon: CircleDollarSign },
    { id: "disputes", label: "Disputes & Incidents", icon: Scale },
    { id: "audit", label: "Audit Trail", icon: ScrollText },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-serif text-2xl font-semibold text-navy-900">Rental Marketplace Management</h2>
          <p className="text-xs text-navy-600">
            Moderate listings, verify landlords, enforce five-minute deadlines, manage rental money records and disputes.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadTab(tab)}
          disabled={loading}
          className="inline-flex items-center gap-2 rounded-full border border-navy-900/15 bg-white px-4 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh Rentals
        </button>
      </div>

      <div className="flex flex-wrap gap-1.5 rounded-2xl border border-navy-900/10 bg-white p-1.5 shadow-sm">
        {tabs.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`inline-flex items-center gap-1.5 rounded-xl px-3 py-2 text-[11px] font-semibold transition ${
                tab === item.id ? "bg-navy-900 text-gold-300 shadow" : "text-navy-700 hover:bg-alabaster-100"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {item.label}
            </button>
          );
        })}
      </div>

      {notice && (
        <div className="flex items-start gap-2 rounded-2xl border border-emerald-200 bg-emerald-50 p-3.5 text-xs text-emerald-900">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          {notice}
        </div>
      )}
      {error && (
        <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          {error}
        </div>
      )}

      {loading && (
        <div className="flex items-center justify-center gap-2 rounded-2xl border border-navy-900/10 bg-white py-10 text-sm text-navy-600">
          <Loader2 className="h-4 w-4 animate-spin text-gold-500" />
          Loading rentals administration...
        </div>
      )}

      {!loading && tab === "overview" && overview && (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {[
              { label: "Total listings", value: overview.properties.total },
              { label: "Pending moderation", value: overview.properties.pending },
              { label: "Awaiting landlord deadline", value: overview.viewings.awaiting_landlord },
              { label: "Expired without response", value: overview.viewings.expired_no_response },
              { label: "Landlords", value: overview.landlords.total },
              { label: "Suspended landlords", value: overview.landlords.suspended },
              { label: "Successful rentals", value: overview.applications.successful },
              { label: "Awaiting tenant confirmation", value: overview.applications.pending_tenant_confirmation },
              { label: "Tenant-confirmed rentals", value: overview.applications.tenant_confirmed_successful },
              { label: "Open refunds", value: overview.finance.open_refunds },
              { label: "Settlement ledgers eligible", value: overview.finance.eligible_ledgers },
              { label: "Settlement ledgers on hold", value: overview.finance.ledgers_on_hold },
            ].map((item) => (
              <div key={item.label} className="rounded-2xl border border-navy-900/10 bg-white p-4 shadow-sm">
                <p className="text-[10px] font-semibold uppercase tracking-wider text-navy-500">{item.label}</p>
                <p className="mt-1.5 font-serif text-3xl font-semibold text-navy-900">{item.value}</p>
              </div>
            ))}
          </div>

          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm">
            <h3 className="font-serif text-xl font-semibold text-navy-900">Rental revenue report</h3>
            <div className="mt-4 grid grid-cols-2 gap-3 text-xs lg:grid-cols-4">
              <div className="rounded-xl bg-alabaster-50 p-3.5">
                <p className="text-navy-500">Gross tenant payments collected</p>
                <p className="mt-1 text-lg font-bold text-navy-900">{money(overview.revenue.tenant_payments_collected ?? overview.revenue.gross_collected)}</p>
              </div>
              <div className="rounded-xl bg-alabaster-50 p-3.5">
                <p className="text-navy-500">Finder&apos;s fees earned / listing deducted</p>
                <p className="mt-1 text-sm font-bold text-navy-900">
                  {money(overview.revenue.finder_fees_earned)} / {money(overview.revenue.listing_fees_deducted)}
                </p>
              </div>
              <div className="rounded-xl bg-alabaster-50 p-3.5">
                <p className="text-navy-500">Refunds processed</p>
                <p className="mt-1 text-lg font-bold text-navy-900">{money(overview.revenue.refunded_processed)}</p>
              </div>
              <div className="rounded-xl bg-alabaster-50 p-3.5">
                <p className="text-navy-500">Landlord payable available</p>
                <p className="mt-1 text-lg font-bold text-navy-900">{money(overview.revenue.landlord_payables_available)}</p>
              </div>
              <div className="rounded-xl bg-alabaster-50 p-3.5">
                <p className="text-navy-500">Landlord payables recorded</p>
                <p className="mt-1 text-lg font-bold text-navy-900">{money(overview.revenue.landlord_payables_recorded)}</p>
              </div>
              <div className="rounded-xl bg-alabaster-50 p-3.5">
                <p className="text-navy-500">Unearned tenant funds held</p>
                <p className="mt-1 text-lg font-bold text-navy-900">{money(overview.revenue.unearned_tenant_funds_held)}</p>
              </div>
              <div className="rounded-xl bg-alabaster-50 p-3.5">
                <p className="text-navy-500">Manual settlements paid / pending</p>
                <p className="mt-1 text-sm font-bold text-navy-900">{money(overview.revenue.settlements_paid)} / {money(overview.revenue.settlements_pending)}</p>
              </div>
              <div className="rounded-xl bg-alabaster-50 p-3.5">
                <p className="text-navy-500">Net tenant payments</p>
                <p className="mt-1 text-lg font-bold text-navy-900">{money(overview.revenue.net_collected)}</p>
              </div>
            </div>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[620px] text-left text-xs">
                <thead className="border-b border-navy-900/10 text-[10px] uppercase tracking-wider text-navy-500">
                  <tr>
                    <th className="py-2 pr-3">Fee stream</th>
                    <th className="py-2 pr-3">Gross collected</th>
                    <th className="py-2 pr-3">Refunded</th>
                    <th className="py-2 pr-3">Net</th>
                    <th className="py-2 pr-3">Paid count</th>
                    <th className="py-2">Outstanding</th>
                  </tr>
                </thead>
                <tbody>
                  {overview.revenue.by_fee_type.map((row) => (
                    <tr key={row.fee_type} className="border-b border-navy-900/5 text-navy-700">
                      <td className="py-2.5 pr-3 font-semibold text-navy-900">{row.label}</td>
                      <td className="py-2.5 pr-3">{money(row.gross_collected)}</td>
                      <td className="py-2.5 pr-3">{money(row.refunded)}</td>
                      <td className="py-2.5 pr-3">{money(row.net_collected)}</td>
                      <td className="py-2.5 pr-3">{row.paid_count}</td>
                      <td className="py-2.5">{money(row.outstanding)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-3 text-[11px] leading-relaxed text-navy-500">{overview.revenue.note}</p>
          </div>
        </div>
      )}

      {!loading && tab === "properties" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            {["PENDING", "APPROVED", "REJECTED", "DRAFT", "ARCHIVED", "ALL"].map((status) => (
              <button
                key={status}
                type="button"
                onClick={() => setPropertyFilter(status)}
                className={`rounded-full px-3.5 py-2 text-[11px] font-semibold ${
                  propertyFilter === status ? "bg-navy-900 text-gold-300" : "bg-white text-navy-700 border border-navy-900/10"
                }`}
              >
                {status}
              </button>
            ))}
          </div>
          {properties.length === 0 ? (
            <p className="rounded-2xl border border-navy-900/10 bg-white p-7 text-sm text-navy-600">No rental listings match this filter.</p>
          ) : (
            properties.map((prop) => (
              <div key={prop.id} className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm space-y-3">
                <div className="flex flex-col gap-4 lg:flex-row">
                  <div className="h-36 w-full shrink-0 overflow-hidden rounded-xl bg-navy-900 lg:w-48">
                    {prop.primary_image ? (
                      <img src={prop.primary_image} alt={prop.title} className="h-full w-full object-cover" />
                    ) : (
                      <div className="flex h-full items-center justify-center text-xs text-white/60">No photo</div>
                    )}
                  </div>
                  <div className="flex-1 space-y-2">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="font-serif text-xl font-semibold text-navy-900">{prop.title}</p>
                        <p className="text-xs text-navy-600">
                          {prop.landlord_name || prop.landlord_customer_name} · {prop.landlord_customer_email} · {prop.location.name}
                        </p>
                        <p className="mt-1 text-xs text-navy-700">
                          {money(prop.monthly_rent, prop.currency)}/month · {prop.bedrooms} bed · {prop.bathrooms} bath · {prop.furnished_display}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${statusBadge(prop.moderation_status)}`}>
                          {prop.moderation_display}
                        </span>
                        <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${statusBadge(prop.availability_status)}`}>
                          {prop.availability_display}
                        </span>
                        {prop.moderation_status === "APPROVED" && !prop.is_public && (
                          <span className="rounded-full border border-amber-300 bg-amber-50 px-2.5 py-1 text-[10px] font-bold uppercase text-amber-900">
                            Not public · {prop.availability_display}
                          </span>
                        )}
                      </div>
                    </div>
                    <p className="line-clamp-2 text-xs text-navy-700">{prop.description}</p>
                    <p className="text-[11px] text-navy-600">
                      Ownership/authorisation: {prop.ownership_authorization || "Not provided"} · Photos: {prop.photos.length} · Views: {prop.view_count}
                    </p>
                    {prop.rejection_reason && <p className="text-[11px] text-rose-700">Previous rejection: {prop.rejection_reason}</p>}
                    {prop.evidence_requested_at && (
                      <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-[11px] text-amber-950">
                        Evidence requested {formatDateTime(prop.evidence_requested_at)}: {prop.evidence_request_note}
                      </div>
                    )}
                    <div className="flex flex-wrap gap-2 pt-2">
                      {["PENDING", "DRAFT", "REJECTED"].includes(prop.moderation_status) && (
                        <button
                          type="button"
                          onClick={() => {
                            const note = window.prompt("Optional moderation note for the approval audit trail.", "Ownership/listing reviewed and approved") || "";
                            void act(`approve-${prop.id}`, () => roomzaApi.approveAdminRentalProperty(prop.id, token, { note }), "Listing approved. No upfront landlord listing fee is raised; the listing is public while availability is AVAILABLE.");
                          }}
                          className="rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                        >
                          Approve & publish
                        </button>
                      )}
                      {prop.moderation_status !== "ARCHIVED" && (
                        <button
                          type="button"
                          onClick={() => {
                            const reason = window.prompt("Reason for rejecting this rental listing.");
                            if (!reason) return;
                            void act(`reject-${prop.id}`, () => roomzaApi.rejectAdminRentalProperty(prop.id, reason, token), "Listing rejected and landlord notified.");
                          }}
                          className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-800 hover:border-rose-400"
                        >
                          Reject
                        </button>
                      )}
                      {prop.availability_status !== "UNAVAILABLE" && (
                        <button
                          type="button"
                          onClick={() => void act(`deactivate-${prop.id}`, () => roomzaApi.updateAdminRentalProperty(prop.id, { availability_status: "UNAVAILABLE" }, token), "Listing deactivated.")}
                          className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-900 hover:border-amber-400"
                        >
                          Deactivate
                        </button>
                      )}
                      {prop.availability_status !== "AVAILABLE" && prop.moderation_status !== "ARCHIVED" && (
                        <button
                          type="button"
                          onClick={() => void act(`activate-${prop.id}`, () => roomzaApi.updateAdminRentalProperty(prop.id, { availability_status: "AVAILABLE" }, token), "Listing availability restored.")}
                          className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-emerald-800 hover:border-emerald-400"
                        >
                          Mark available
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void act(`feature-${prop.id}`, () => roomzaApi.updateAdminRentalProperty(prop.id, { featured: !prop.featured }, token), prop.featured ? "Removed from featured." : "Marked featured.")}
                        className="rounded-xl border border-navy-900/15 bg-white px-3.5 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400"
                      >
                        {prop.featured ? "Unfeature" : "Feature"}
                      </button>
                      {prop.moderation_status !== "ARCHIVED" && (
                        <button
                          type="button"
                          onClick={() => {
                            const note = window.prompt("Describe the ownership/authorisation evidence requested from this landlord.");
                            if (!note) return;
                            void act(`evidence-${prop.id}`, () => roomzaApi.requestAdminRentalEvidence(prop.id, token, note), "Evidence request sent to the landlord. The listing remains visible unless separately deactivated or archived.");
                          }}
                          className="rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-900 hover:border-amber-500"
                        >
                          Request evidence
                        </button>
                      )}
                    </div>
                    {prop.photos.length > 0 && (
                      <div className="flex flex-wrap gap-2 pt-1">
                        {prop.photos.map((photo) => (
                          <a key={photo.id} href={photo.url} target="_blank" rel="noreferrer" className="h-14 w-20 overflow-hidden rounded-lg border border-navy-900/10">
                            <img src={photo.url} alt={photo.caption || prop.title} className="h-full w-full object-cover" />
                          </a>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {!loading && tab === "landlords" && (
        <div className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {["ALL", "PENDING", "VERIFIED", "SUSPENDED"].map((status) => (
              <button
                key={status}
                type="button"
                onClick={() => setLandlordFilter(status)}
                className={`rounded-full px-3.5 py-2 text-[11px] font-semibold ${
                  landlordFilter === status ? "bg-navy-900 text-gold-300" : "bg-white text-navy-700 border border-navy-900/10"
                }`}
              >
                {status}
              </button>
            ))}
          </div>
          {landlords.length === 0 ? (
            <p className="rounded-2xl border border-navy-900/10 bg-white p-7 text-sm text-navy-600">No landlords found.</p>
          ) : (
            landlords.map((landlord) => (
              <div key={landlord.id} className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="font-serif text-xl font-semibold text-navy-900">{landlord.business_name || landlord.customer_name}</p>
                    <p className="text-xs text-navy-600">
                      {landlord.customer_name} · {landlord.customer_email} · {landlord.contact_phone || landlord.customer_phone}
                    </p>
                  </div>
                  <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${statusBadge(landlord.status)}`}>
                    {landlord.status}
                  </span>
                </div>
                <div className="grid gap-2 text-xs text-navy-700 sm:grid-cols-4">
                  <p>Properties: <strong>{landlord.property_count}</strong> ({landlord.active_property_count} active)</p>
                  <p>Reliability: <strong>{landlord.reliability_score}%</strong></p>
                  <p>Responses: <strong>{landlord.responded_viewing_requests} / {landlord.total_viewing_requests}</strong></p>
                  <p>Missed: <strong>{landlord.missed_viewing_responses}</strong> · Rentals: <strong>{landlord.successful_rentals}</strong></p>
                </div>
                {landlord.verification_note && <p className="text-[11px] text-navy-600">Note: {landlord.verification_note}</p>}
                {landlord.suspended_reason && <p className="text-[11px] text-rose-700">Suspended: {landlord.suspended_reason}</p>}
                <div className="flex flex-wrap gap-2">
                  {landlord.status === "PENDING" && (
                    <button
                      type="button"
                      onClick={() => {
                        const note = window.prompt("Verification note (ownership/identity checks).", "Landlord details verified") || "";
                        void act(`verify-${landlord.id}`, () => roomzaApi.verifyAdminRentalLandlord(landlord.id, token, note), "Landlord verified.");
                      }}
                      className="rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      Verify landlord
                    </button>
                  )}
                  {landlord.status !== "SUSPENDED" && (
                    <button
                      type="button"
                      onClick={() => {
                        const reason = window.prompt("Reason for suspending this landlord (contract/incident reference).");
                        if (!reason) return;
                        void act(`suspend-${landlord.id}`, () => roomzaApi.suspendAdminRentalLandlord(landlord.id, reason, token), "Landlord suspended and active listings made unavailable.");
                      }}
                      className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-800 hover:border-rose-400"
                    >
                      Suspend
                    </button>
                  )}
                  {landlord.status === "SUSPENDED" && (
                    <button
                      type="button"
                      onClick={() => {
                        const note = window.prompt("Reinstatement note.", "Reinstated after review") || "";
                        void act(`reinstate-${landlord.id}`, () => roomzaApi.reinstateAdminRentalLandlord(landlord.id, token, note), "Landlord reinstated.");
                      }}
                      className="rounded-xl bg-navy-900 px-3.5 py-2 text-xs font-semibold text-gold-300"
                    >
                      Reinstate
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {!loading && tab === "viewings" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-2">
              {["ALL", "AWAITING_LANDLORD_CONFIRMATION", "LANDLORD_CONFIRMED_AWAITING_PAYMENT", "VIEWING_RESERVED", "EXPIRED_NO_RESPONSE", "LANDLORD_DECLINED"].map((status) => (
                <button
                  key={status}
                  type="button"
                  onClick={() => setViewingFilter(status)}
                  className={`rounded-full px-3 py-2 text-[11px] font-semibold ${
                    viewingFilter === status ? "bg-navy-900 text-gold-300" : "bg-white text-navy-700 border border-navy-900/10"
                  }`}
                >
                  {status.replace(/_/g, " ")}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={() => void act("expire", () => roomzaApi.expireAdminRentalViewings(token), "Overdue viewing requests expired.")}
              className="rounded-full border border-amber-300 bg-amber-50 px-4 py-2 text-xs font-semibold text-amber-900 hover:border-amber-400"
            >
              Expire overdue now
            </button>
          </div>
          {viewings.length === 0 ? (
            <p className="rounded-2xl border border-navy-900/10 bg-white p-7 text-sm text-navy-600">No viewing requests match this filter.</p>
          ) : (
            viewings.map((viewing) => (
              <div key={viewing.id} className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="font-serif text-lg font-semibold text-navy-900">{viewing.property.title}</p>
                    <p className="text-xs text-navy-600">
                      {viewing.reference} · Tenant {viewing.tenant_name}
                      {viewing.tenant_name ? ` · ${viewing.property.property_type_display || ""}` : ""}
                      {" · "}Landlord {viewing.property.landlord_business_name || "ROOMZA landlord"}
                    </p>
                  </div>
                  <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${statusBadge(viewing.status)}`}>
                    {viewing.status_display}
                  </span>
                </div>
                <div className="grid gap-1.5 text-xs text-navy-700 sm:grid-cols-2">
                  <p>Preferred viewing: <strong>{formatDateTime(viewing.preferred_datetime)}</strong></p>
                  <p>5-minute deadline: <strong>{formatDateTime(viewing.landlord_response_deadline)}</strong></p>
                  <p>Landlord response: <strong>{viewing.landlord_response || "Pending"}</strong>{viewing.landlord_responded_at ? ` at ${formatDateTime(viewing.landlord_responded_at)}` : ""}</p>
                  <p>Fee: {money(viewing.reservation_fee_amount, viewing.reservation_fee_currency)} · {viewing.reservation_fee_status}</p>
                </div>
                {viewing.landlord_notification_error && <p className="text-[11px] text-amber-700">Notification: {viewing.landlord_notification_error}</p>}
                {viewing.appointment && <p className="text-[11px] text-emerald-700">Appointment: {formatDateTime(viewing.appointment.scheduled_for)} ({viewing.appointment.status})</p>}
              </div>
            ))
          )}
        </div>
      )}

      {!loading && tab === "finance" && (
        <div className="space-y-6">
          {revenue && (
            <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm">
              <h3 className="font-serif text-xl font-semibold text-navy-900">Revenue summary</h3>
              <div className="mt-3 grid grid-cols-2 gap-3 text-xs lg:grid-cols-4">
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Gross tenant payments collected</p><p className="mt-1 text-lg font-bold">{money(revenue.tenant_payments_collected ?? revenue.gross_collected)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Reservation fees collected</p><p className="mt-1 text-lg font-bold">{money(revenue.reservation_fees_collected)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Finder&apos;s fees collected</p><p className="mt-1 text-lg font-bold">{money(revenue.finder_fees_collected)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Finder&apos;s fees earned on success</p><p className="mt-1 text-lg font-bold">{money(revenue.finder_fees_earned)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Listing fees deducted on success</p><p className="mt-1 text-lg font-bold">{money(revenue.listing_fees_deducted)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Landlord payables recorded</p><p className="mt-1 text-lg font-bold">{money(revenue.landlord_payables_recorded)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Landlord payables available</p><p className="mt-1 text-lg font-bold">{money(revenue.landlord_payables_available)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Unearned tenant funds held</p><p className="mt-1 text-lg font-bold">{money(revenue.unearned_tenant_funds_held)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Refunded (processed)</p><p className="mt-1 text-lg font-bold">{money(revenue.refunded_processed)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Net collected</p><p className="mt-1 text-lg font-bold">{money(revenue.net_collected)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Ledger adjustments</p><p className="mt-1 text-lg font-bold">{money(revenue.ledger_adjustments_total)}</p></div>
                <div className="rounded-xl bg-alabaster-50 p-3"><p className="text-navy-500">Pending payment requests</p><p className="mt-1 text-lg font-bold">{money(revenue.pending_payment_requests)}</p></div>
              </div>
              <p className="mt-3 text-[11px] leading-relaxed text-navy-600">
                Tenant fees fund reservation and finder&apos;s fees together. Only the tenant&apos;s confirmed successful
                rental creates landlord settlement balances. Landlord payables are gross tenant payment less the earned
                finder&apos;s fee, listing fee deducted on success and authorised adjustments/refunds. Settlement remains manual.
              </p>
              <p className="mt-3 text-[11px] text-navy-500">{revenue.note}</p>
            </div>
          )}

          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm">
            <h3 className="font-serif text-xl font-semibold text-navy-900">Rental fees</h3>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[760px] text-left text-xs">
                <thead className="border-b border-navy-900/10 text-[10px] uppercase tracking-wider text-navy-500">
                  <tr>
                    <th className="py-2 pr-3">Fee</th><th className="py-2 pr-3">Property / payer</th><th className="py-2 pr-3">Amount</th><th className="py-2 pr-3">Status</th><th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {fees.map((fee) => (
                    <tr key={fee.id} className="border-b border-navy-900/5 text-navy-700">
                      <td className="py-2.5 pr-3"><strong className="text-navy-900">{fee.fee_type_display}</strong><br /><span className="text-[10px]">{fee.description}</span></td>
                      <td className="py-2.5 pr-3">{fee.property_title}<br /><span className="text-[10px] capitalize">{fee.payable_by.toLowerCase()} · {fee.status_display}</span></td>
                      <td className="py-2.5 pr-3 font-semibold">{money(fee.amount, fee.currency)}{Number(fee.refunded_amount) > 0 ? <><br /><span className="text-[10px] font-normal">Refunded {money(fee.refunded_amount, fee.currency)}</span></> : null}</td>
                      <td className="py-2.5 pr-3">{fee.status_display}</td>
                      <td className="py-2.5">
                        {!["PAID", "REFUNDED", "WAIVED"].includes(fee.status) && (
                          <button
                            type="button"
                            onClick={() => {
                              const note = window.prompt("Reason for waiving this fee.", "Waived by ROOMZA admin") || "";
                              void act(`waive-${fee.id}`, () => roomzaApi.waiveAdminRentalFee(fee.id, token, note), "Fee waived.");
                            }}
                            className="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-[11px] font-semibold text-amber-900"
                          >
                            Waive
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm">
            <h3 className="font-serif text-xl font-semibold text-navy-900">Settlement ledgers</h3>
            <p className="mt-1 text-[11px] text-navy-500">
              Created only when the tenant confirms a successful rental. Listing fees are deducted here, never billed
              upfront to the landlord. Pending/disputed/refund-affected balances are held from manual settlement until
              reviewed. Corrections must be posted as adjustments, not by editing or deleting historical ledger entries.
            </p>
            <div className="mt-3 space-y-3">
              {ledgers.length === 0 && <p className="text-sm text-navy-600">No settlement ledgers yet.</p>}
              {ledgers.map((ledger) => (
                <div key={ledger.id} className="rounded-xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="font-semibold text-navy-900">
                        Ledger #{ledger.id} · <span className="font-mono">{ledger.application_reference}</span> · {ledger.property_title}
                      </p>
                      <p className="mt-1 text-navy-600">
                        Tenant {ledger.tenant_name} · Landlord {ledger.landlord_name} · {formatDateTime(ledger.created_at)}
                      </p>
                    </div>
                    <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${statusBadge(ledger.status)}`}>{ledger.status_display}</span>
                  </div>
                  <div className="grid gap-1.5 text-navy-700 sm:grid-cols-3">
                    <p>Gross tenant payment: <strong>{money(ledger.gross_tenant_payment, ledger.currency)}</strong></p>
                    <p>Reservation: <strong>{money(ledger.reservation_fee_collected, ledger.currency)}</strong></p>
                    <p>Finder&apos;s fee collected: <strong>{money(ledger.finder_fee_collected, ledger.currency)}</strong></p>
                    <p>Roomza finder&apos;s fee: <strong>{money(ledger.roomza_finder_fee, ledger.currency)}</strong></p>
                    <p>Listing fee deducted: <strong>{money(ledger.roomza_listing_fee, ledger.currency)}</strong></p>
                    <p>Initial deductions: <strong>{money(ledger.other_initial_deductions, ledger.currency)}</strong></p>
                    <p>Landlord payable: <strong>{money(ledger.landlord_payable, ledger.currency)}</strong></p>
                    <p>Adjustment decreases: <strong>{money(ledger.adjustment_decreases, ledger.currency)}</strong></p>
                    <p>Adjustment increases: <strong>{money(ledger.adjustment_increases, ledger.currency)}</strong></p>
                    <p>Settled: <strong>{money(ledger.settled_total, ledger.currency)}</strong></p>
                    <p>Pending settlements: <strong>{money(ledger.pending_settlements, ledger.currency)}</strong></p>
                    <p className="font-semibold text-emerald-800">Available: {money(ledger.available_balance, ledger.currency)}</p>
                  </div>
                  {ledger.adjustments.length > 0 && (
                    <div className="space-y-1">
                      {ledger.adjustments.map((adjustment) => (
                        <p key={adjustment.id} className="text-[11px] text-navy-600">
                          {formatDateTime(adjustment.created_at)} · {adjustment.direction_display} {money(adjustment.amount, ledger.currency)} · {adjustment.kind_display} · {adjustment.reference} · {adjustment.reason} ({adjustment.created_by_username})
                        </p>
                      ))}
                    </div>
                  )}
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        const amount = window.prompt(`Adjustment amount in ${ledger.currency} (use a positive number; direction is selected next).`);
                        if (!amount) return;
                        const direction = window.confirm("Press OK to DECREASE the landlord payable (e.g. refund/reversal), or Cancel to INCREASE it (correction).") ? "DECREASE" : "INCREASE";
                        const kind = direction === "DECREASE" ? "REFUND" : "OTHER";
                        const reason = window.prompt("Reason for this ledger adjustment (kept in the audit trail).");
                        if (!reason) return;
                        const reference = window.prompt("Supporting reference (refund/manual reference).", `ADJ-${ledger.id}`) || `ADJ-${ledger.id}`;
                        void act(
                          `adjust-ledger-${ledger.id}`,
                          () => roomzaApi.createAdminRentalLedgerAdjustment(ledger.id, { direction, kind, amount, reason, reference }, token),
                          "Ledger adjustment posted."
                        );
                      }}
                      className="rounded-lg border border-navy-900/15 bg-white px-3 py-2 text-[11px] font-semibold text-navy-800"
                    >
                      Post adjustment
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm">
            <h3 className="font-serif text-xl font-semibold text-navy-900">Rental MoMo transactions</h3>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-xs">
                <thead className="border-b border-navy-900/10 text-[10px] uppercase tracking-wider text-navy-500">
                  <tr><th className="py-2 pr-3">Reference</th><th className="py-2 pr-3">Payer</th><th className="py-2 pr-3">Fee purpose</th><th className="py-2 pr-3">Amount</th><th className="py-2 pr-3">Status</th><th className="py-2">Action</th></tr>
                </thead>
                <tbody>
                  {transactions.map((tx) => (
                    <tr key={tx.id} className="border-b border-navy-900/5 text-navy-700">
                      <td className="py-2.5 pr-3 font-mono">{tx.reference}</td>
                      <td className="py-2.5 pr-3">{tx.payer_name}<br /><span className="text-[10px]">{tx.payer_email}</span></td>
                      <td className="py-2.5 pr-3">{tx.purpose_display}<br /><span className="text-[10px]">{tx.property_title}</span></td>
                      <td className="py-2.5 pr-3 font-semibold">{money(tx.amount, tx.currency)}</td>
                      <td className="py-2.5 pr-3"><span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${statusBadge(tx.status)}`}>{tx.status_display}</span>{tx.flagged_for_review && <p className="mt-1 text-[10px] text-amber-700">Review: {tx.review_reason}</p>}</td>
                      <td className="py-2.5">
                        {tx.status !== "SUCCESSFUL" && (
                          <button type="button" onClick={() => void act(`refresh-tx-${tx.id}`, () => roomzaApi.refreshAdminRentalTransaction(tx.id, token), "Transaction refreshed with MTN.")} className="rounded-lg border border-navy-900/15 px-2.5 py-1.5 text-[11px] font-semibold">
                            Refresh
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm">
            <h3 className="font-serif text-xl font-semibold text-navy-900">Refund requests</h3>
            <div className="mt-3 space-y-3">
              {refunds.length === 0 && <p className="text-sm text-navy-600">No refund requests.</p>}
              {refunds.map((refund) => (
                <div key={refund.id} className="rounded-xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="font-semibold text-navy-900">{refund.fee_type_display} · {refund.property_title} <span className="font-mono font-normal">{refund.reference}</span></p>
                      <p className="mt-1 text-navy-600">Requested by {refund.requested_by_name || "customer"} · Requested {money(refund.requested_amount, refund.currency)} · Eligible calculation {money(refund.eligible_amount, refund.currency)} · Approved {money(refund.approved_amount, refund.currency)}</p>
                      <p className="mt-1 text-navy-700">Reason: {refund.reason}</p>
                      {refund.policy_note && <p className="mt-1 text-[11px] text-navy-500">Policy: {refund.policy_note}</p>}
                      {refund.decision_note && <p className="mt-1 text-[11px] text-navy-600">Decision note: {refund.decision_note}</p>}
                    </div>
                    <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${statusBadge(refund.status)}`}>{refund.status_display}</span>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {["REQUESTED", "UNDER_REVIEW"].includes(refund.status) && (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            const amount = window.prompt("Approved refund amount (cannot exceed paid fee).", refund.eligible_amount || refund.requested_amount);
                            if (amount === null) return;
                            const note = window.prompt("Refund decision note.", "Approved under ROOMZA fee policy") || "";
                            void act(`approve-refund-${refund.id}`, () => roomzaApi.decideAdminRentalRefund(refund.id, { decision: "APPROVE", approved_amount: amount, note }, token), "Refund approved (not yet processed).");
                          }}
                          className="rounded-lg bg-emerald-600 px-3 py-2 text-[11px] font-semibold text-white"
                        >
                          Approve refund
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            const note = window.prompt("Reason for rejecting this refund request.", "Not eligible under disclosed fee policy") || "";
                            void act(`reject-refund-${refund.id}`, () => roomzaApi.decideAdminRentalRefund(refund.id, { decision: "REJECT", note }, token), "Refund rejected.");
                          }}
                          className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-[11px] font-semibold text-rose-800"
                        >
                          Reject
                        </button>
                      </>
                    )}
                    {refund.status === "APPROVED" && (
                      <button
                        type="button"
                        onClick={() => {
                          const ref = window.prompt("Manual refund/payout reference after the refund is actually processed.", "MANUAL-REFUND");
                          if (!ref) return;
                          const note = window.prompt("Processing note (optional).", "") || "";
                          void act(`complete-refund-${refund.id}`, () => roomzaApi.completeAdminRentalRefund(refund.id, { manual_reference: ref, note }, token), "Refund marked processed manually.");
                        }}
                        className="rounded-lg bg-navy-900 px-3 py-2 text-[11px] font-semibold text-gold-300"
                      >
                        Mark refund processed
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm space-y-4">
            <div>
              <h3 className="font-serif text-xl font-semibold text-navy-900">Landlord settlements (manual workflow)</h3>
              <p className="mt-1 text-[11px] text-navy-500">
                No automated landlord payout is performed. Create a pending settlement against an available settlement
                ledger (or let an amount-based request select eligible ledgers), approve it, then mark it paid with a
                manual reference only after an actual approved transfer. Pending, disputed/held, refund-affected or
                unconfirmed balances cannot be settled.
              </p>
            </div>
            <div className="grid gap-2 sm:grid-cols-6">
              <input value={settlementForm.ledger_id} onChange={(e) => setSettlementForm((p) => ({ ...p, ledger_id: e.target.value }))} placeholder="Settlement ledger ID" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={settlementForm.landlord_id} onChange={(e) => setSettlementForm((p) => ({ ...p, landlord_id: e.target.value }))} placeholder="Landlord ID (if no ledger ID)" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={settlementForm.rental_property_id} onChange={(e) => setSettlementForm((p) => ({ ...p, rental_property_id: e.target.value }))} placeholder="Property ID (optional)" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={settlementForm.amount} onChange={(e) => setSettlementForm((p) => ({ ...p, amount: e.target.value }))} placeholder="Amount SZL (max available)" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={settlementForm.payout_phone} onChange={(e) => setSettlementForm((p) => ({ ...p, payout_phone: e.target.value }))} placeholder="Payout phone" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={settlementForm.manual_reference} onChange={(e) => setSettlementForm((p) => ({ ...p, manual_reference: e.target.value }))} placeholder="Idempotency key (optional)" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={settlementForm.notes} onChange={(e) => setSettlementForm((p) => ({ ...p, notes: e.target.value }))} placeholder="Notes / agreement reference" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs sm:col-span-2" />
            </div>
            <button
              type="button"
              onClick={() => {
                if ((!settlementForm.ledger_id && !settlementForm.landlord_id) || !settlementForm.amount) return;
                void act(
                  "create-settlement",
                  () => roomzaApi.createAdminRentalSettlement(
                    {
                      ledger_id: settlementForm.ledger_id ? Number(settlementForm.ledger_id) : undefined,
                      landlord_id: settlementForm.landlord_id ? Number(settlementForm.landlord_id) : undefined,
                      rental_property_id: settlementForm.rental_property_id ? Number(settlementForm.rental_property_id) : null,
                      amount: settlementForm.amount,
                      payout_phone: settlementForm.payout_phone,
                      notes: settlementForm.notes,
                      idempotency_key: settlementForm.manual_reference || undefined,
                    },
                    token
                  ),
                  "Settlement record created as PENDING against the available ledger balance."
                );
                setSettlementForm({ ledger_id: "", landlord_id: "", rental_property_id: "", amount: "", payout_phone: "", manual_reference: "", notes: "" });
              }}
              className="rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold text-gold-300"
            >
              Create pending settlement
            </button>
            <div className="space-y-3">
              {settlements.length === 0 && <p className="text-sm text-navy-600">No settlement records yet.</p>}
              {settlements.map((settlement) => (
                <div key={settlement.id} className="rounded-xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div>
                      <p className="font-semibold text-navy-900">{settlement.landlord_name} · {money(settlement.amount, settlement.currency)} <span className="font-mono font-normal">{settlement.reference}</span></p>
                      <p className="mt-1 text-navy-600">
                        {settlement.property_title || "General settlement"}
                        {settlement.ledger_application_reference ? ` · Ledger application ${settlement.ledger_application_reference}` : ""}
                        {" "}· Payout phone {settlement.payout_phone || "not set"} · {settlement.notes}
                      </p>
                      {settlement.manual_reference && <p className="mt-1 text-navy-700">Manual reference: <span className="font-mono">{settlement.manual_reference}</span></p>}
                    </div>
                    <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${statusBadge(settlement.status)}`}>{settlement.status_display}</span>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {settlement.status === "PENDING" && (
                      <>
                        <button type="button" onClick={() => void act(`settle-approve-${settlement.id}`, () => roomzaApi.updateAdminRentalSettlementStatus(settlement.id, { status: "APPROVED", note: "Approved for manual settlement" }, token), "Settlement approved.")} className="rounded-lg bg-emerald-600 px-3 py-2 text-[11px] font-semibold text-white">Approve</button>
                        <button type="button" onClick={() => void act(`settle-cancel-${settlement.id}`, () => roomzaApi.updateAdminRentalSettlementStatus(settlement.id, { status: "CANCELLED", note: "Cancelled by admin" }, token), "Settlement cancelled.")} className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-[11px] font-semibold text-rose-800">Cancel</button>
                      </>
                    )}
                    {["APPROVED", "PROCESSING"].includes(settlement.status) && (
                      <button
                        type="button"
                        onClick={() => {
                          const ref = window.prompt("Manual bank/MoMo payout reference after settlement was actually paid.");
                          if (!ref) return;
                          void act(`settle-paid-${settlement.id}`, () => roomzaApi.updateAdminRentalSettlementStatus(settlement.id, { status: "PAID", manual_reference: ref, note: "Manual settlement completed" }, token), "Settlement marked PAID with manual reference.");
                        }}
                        className="rounded-lg bg-navy-900 px-3 py-2 text-[11px] font-semibold text-gold-300"
                      >
                        Mark paid (manual)
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {!loading && tab === "rules" && (
        <div className="space-y-6">
          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm space-y-4">
            <h3 className="font-serif text-xl font-semibold text-navy-900">Configurable rental fee rules</h3>
            <div className="grid gap-2 sm:grid-cols-4">
              <input value={newRule.name} onChange={(e) => setNewRule((p) => ({ ...p, name: e.target.value }))} placeholder="Rule name" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <select value={newRule.fee_type} onChange={(e) => setNewRule((p) => ({ ...p, fee_type: e.target.value }))} className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs">
                <option value="VIEWING_RESERVATION">Viewing reservation fee</option>
                <option value="TENANT_FINDER">Tenant finder&apos;s fee</option>
                <option value="LANDLORD_LISTING">Landlord listing fee</option>
              </select>
              <select value={newRule.amount_type} onChange={(e) => setNewRule((p) => ({ ...p, amount_type: e.target.value }))} className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs">
                <option value="FIXED">Fixed amount</option>
                <option value="PERCENTAGE">Percentage of monthly rent</option>
              </select>
              <input value={newRule.property} onChange={(e) => setNewRule((p) => ({ ...p, property: e.target.value }))} placeholder="Property ID override (optional)" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={newRule.fixed_amount} onChange={(e) => setNewRule((p) => ({ ...p, fixed_amount: e.target.value }))} placeholder="Fixed SZL" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={newRule.percentage} onChange={(e) => setNewRule((p) => ({ ...p, percentage: e.target.value }))} placeholder="Percentage %" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={newRule.refund_percentage} onChange={(e) => setNewRule((p) => ({ ...p, refund_percentage: e.target.value }))} placeholder="Refund %" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={newRule.refund_window_hours} onChange={(e) => setNewRule((p) => ({ ...p, refund_window_hours: e.target.value }))} placeholder="Refund window hours" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={newRule.refund_policy_note} onChange={(e) => setNewRule((p) => ({ ...p, refund_policy_note: e.target.value }))} placeholder="Refund policy disclosure shown before payment" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs sm:col-span-3" />
              <label className="flex items-center gap-2 px-2 text-xs text-navy-700">
                <input type="checkbox" checked={newRule.refundable} onChange={(e) => setNewRule((p) => ({ ...p, refundable: e.target.checked }))} />
                Refundable per policy
              </label>
            </div>
            <button
              type="button"
              onClick={() => {
                if (!newRule.name.trim()) return;
                void act(
                  "create-fee-rule",
                  () => roomzaApi.createAdminRentalFeeRule(
                    {
                      name: newRule.name.trim(),
                      fee_type: newRule.fee_type,
                      amount_type: newRule.amount_type,
                      fixed_amount: newRule.fixed_amount || "0",
                      percentage: newRule.percentage || "0",
                      property: newRule.property ? Number(newRule.property) : null,
                      refundable: newRule.refundable,
                      refund_percentage: newRule.refund_percentage || "0",
                      refund_window_hours: Number(newRule.refund_window_hours || 0),
                      refund_policy_note: newRule.refund_policy_note,
                      is_active: true,
                    },
                    token
                  ),
                  "Fee rule created."
                );
              }}
              className="rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold text-gold-300"
            >
              Create fee rule
            </button>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-left text-xs">
                <thead className="border-b border-navy-900/10 text-[10px] uppercase tracking-wider text-navy-500">
                  <tr><th className="py-2 pr-3">Rule</th><th className="py-2 pr-3">Fee type</th><th className="py-2 pr-3">Amount</th><th className="py-2 pr-3">Refund policy</th><th className="py-2 pr-3">Scope</th><th className="py-2">Active</th></tr>
                </thead>
                <tbody>
                  {feeRules.map((rule) => (
                    <tr key={rule.id} className="border-b border-navy-900/5 text-navy-700">
                      <td className="py-2.5 pr-3 font-semibold text-navy-900">{rule.name}</td>
                      <td className="py-2.5 pr-3">{rule.fee_type_display}</td>
                      <td className="py-2.5 pr-3">{rule.amount_type === "PERCENTAGE" ? `${rule.percentage}% of monthly rent` : money(rule.fixed_amount, rule.currency)}</td>
                      <td className="py-2.5 pr-3">{rule.refundable ? `${rule.refund_percentage}% eligible${rule.refund_window_hours ? ` within ${rule.refund_window_hours}h` : ""}` : "Non-refundable policy"}<br /><span className="text-[10px] text-navy-500">{rule.refund_policy_note}</span></td>
                      <td className="py-2.5 pr-3">{rule.property ? `Property #${rule.property}` : rule.landlord ? `Landlord #${rule.landlord}` : "Global"}</td>
                      <td className="py-2.5">
                        <button type="button" onClick={() => void act(`toggle-rule-${rule.id}`, () => roomzaApi.updateAdminRentalFeeRule(rule.id, { is_active: !rule.is_active }, token), "Fee rule updated.")} className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${rule.is_active ? statusBadge("APPROVED") : statusBadge("CANCELLED")}`}>
                          {rule.is_active ? "Active" : "Inactive"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm space-y-4">
            <h3 className="font-serif text-xl font-semibold text-navy-900">Landlord penalty rules (configurable, never automatic)</h3>
            <div className="grid gap-2 sm:grid-cols-3">
              <input value={newPenaltyRule.name} onChange={(e) => setNewPenaltyRule((p) => ({ ...p, name: e.target.value }))} placeholder="Penalty rule name" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <select value={newPenaltyRule.incident_type} onChange={(e) => setNewPenaltyRule((p) => ({ ...p, incident_type: e.target.value }))} className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs">
                <option value="MISSED_CONFIRMATION">Missed confirmation</option>
                <option value="CONFIRMED_UNAVAILABLE">Confirmed then unavailable</option>
                <option value="ALREADY_RENTED">Already rented</option>
                <option value="MISREPRESENTATION">Misrepresentation</option>
                <option value="OTHER">Other</option>
              </select>
              <select value={newPenaltyRule.amount_type} onChange={(e) => setNewPenaltyRule((p) => ({ ...p, amount_type: e.target.value }))} className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs">
                <option value="FIXED">Fixed amount</option>
                <option value="PERCENTAGE">% of monthly rent</option>
              </select>
              <input value={newPenaltyRule.fixed_amount} onChange={(e) => setNewPenaltyRule((p) => ({ ...p, fixed_amount: e.target.value }))} placeholder="Fixed SZL" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <input value={newPenaltyRule.percentage} onChange={(e) => setNewPenaltyRule((p) => ({ ...p, percentage: e.target.value }))} placeholder="Percentage %" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs" />
              <label className="flex items-center gap-2 text-xs text-navy-700"><input type="checkbox" checked={newPenaltyRule.requires_contract_confirmation} onChange={(e) => setNewPenaltyRule((p) => ({ ...p, requires_contract_confirmation: e.target.checked }))} /> Requires contract confirmation</label>
              <input value={newPenaltyRule.description} onChange={(e) => setNewPenaltyRule((p) => ({ ...p, description: e.target.value }))} placeholder="Contract/clause description" className="rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs sm:col-span-3" />
            </div>
            <button
              type="button"
              onClick={() => {
                if (!newPenaltyRule.name.trim()) return;
                void act("create-penalty-rule", () => roomzaApi.createAdminRentalPenaltyRule({ ...newPenaltyRule, fixed_amount: newPenaltyRule.fixed_amount || "0", percentage: newPenaltyRule.percentage || "0", is_active: true }, token), "Penalty rule created.");
              }}
              className="rounded-xl bg-navy-900 px-4 py-2.5 text-xs font-semibold text-gold-300"
            >
              Create penalty rule
            </button>
            <div className="space-y-2">
              {penaltyRules.map((rule) => (
                <div key={rule.id} className="rounded-xl border border-navy-900/10 bg-alabaster-50 p-3 text-xs flex flex-wrap items-center justify-between gap-2">
                  <div><strong className="text-navy-900">{rule.name}</strong> · {rule.incident_type_display} · {rule.amount_type === "PERCENTAGE" ? `${rule.percentage}%` : money(rule.fixed_amount)} {rule.description ? `· ${rule.description}` : ""}</div>
                  <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${rule.is_active ? statusBadge("APPROVED") : statusBadge("CANCELLED")}`}>{rule.is_active ? "Active" : "Inactive"}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {!loading && tab === "disputes" && (
        <div className="space-y-6">
          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm space-y-3">
            <h3 className="font-serif text-xl font-semibold text-navy-900">Rental disputes</h3>
            {disputes.length === 0 && <p className="text-sm text-navy-600">No rental disputes recorded.</p>}
            {disputes.map((dispute) => (
              <div key={dispute.id} className="rounded-xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold text-navy-900">{dispute.category_display} · {dispute.property_title} <span className="font-mono font-normal">{dispute.reference}</span></p>
                    <p className="mt-1 text-navy-600">Raised by {dispute.raised_by_name || "customer"} ({dispute.raised_by_role.toLowerCase()}) against landlord {dispute.landlord_name || `#${dispute.landlord}`} · Viewing {dispute.viewing_reference || "—"} · Application {dispute.application_reference || "—"}</p>
                  </div>
                  <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${statusBadge(dispute.status)}`}>{dispute.status_display}</span>
                </div>
                <p className="text-navy-700">{dispute.description}</p>
                {dispute.resolution_note && <p className="text-navy-600">Resolution: {dispute.resolution_note}</p>}
                {["OPEN", "UNDER_REVIEW"].includes(dispute.status) && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    <button type="button" onClick={() => { const note = window.prompt("Resolution note for the audit trail."); if (!note) return; void act(`resolve-dispute-${dispute.id}`, () => roomzaApi.resolveAdminRentalDispute(dispute.id, { decision: "RESOLVE", note }, token), "Dispute resolved."); }} className="rounded-lg bg-emerald-600 px-3 py-2 text-[11px] font-semibold text-white">Resolve</button>
                    <button type="button" onClick={() => { const note = window.prompt("Reason for rejecting this dispute."); if (!note) return; void act(`reject-dispute-${dispute.id}`, () => roomzaApi.resolveAdminRentalDispute(dispute.id, { decision: "REJECT", note }, token), "Dispute rejected."); }} className="rounded-lg border border-rose-300 bg-rose-50 px-3 py-2 text-[11px] font-semibold text-rose-800">Reject</button>
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm space-y-3">
            <h3 className="font-serif text-xl font-semibold text-navy-900">Landlord reliability incidents</h3>
            {incidents.length === 0 && <p className="text-sm text-navy-600">No landlord incidents recorded.</p>}
            {incidents.map((incident) => (
              <div key={incident.id} className="rounded-xl border border-navy-900/10 bg-alabaster-50 p-4 text-xs space-y-2">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold text-navy-900">{incident.incident_type_display} · {incident.landlord_name || incident.landlord_customer_name}</p>
                    <p className="mt-1 text-navy-600">{incident.property_title || "Property record"} · Viewing {incident.viewing_reference || "—"} · Recorded {formatDateTime(incident.created_at)}</p>
                  </div>
                  <span className={`rounded-full border px-2.5 py-1 text-[10px] font-bold uppercase ${statusBadge(incident.status)}`}>{incident.status_display}</span>
                </div>
                <p className="text-navy-700">{incident.description}</p>
                {Number(incident.penalty_amount) > 0 && <p className="text-navy-700">Penalty recorded: {money(incident.penalty_amount, incident.penalty_currency)} {incident.penalty_note}</p>}
                {["OPEN", "UNDER_REVIEW"].includes(incident.status) && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    <button type="button" onClick={() => { const amount = window.prompt("Optional penalty amount (leave blank/0 to uphold with no financial penalty).", "0"); if (amount === null) return; const note = window.prompt("Incident review note / contract clause reference."); if (!note) return; const contract = Number(amount) > 0 ? window.confirm("Confirm the agreed landlord contract authorises this penalty and supporting incident evidence is recorded.") : false; void act(`uphold-incident-${incident.id}`, () => roomzaApi.reviewAdminRentalIncident(incident.id, { decision: "UPHOLD", penalty_amount: amount || "0", note, contract_confirmation: contract }, token), "Incident upheld and audit trail recorded."); }} className="rounded-lg bg-navy-900 px-3 py-2 text-[11px] font-semibold text-gold-300">Uphold / apply penalty</button>
                    <button type="button" onClick={() => { const note = window.prompt("Reason for dismissing this incident."); if (!note) return; void act(`dismiss-incident-${incident.id}`, () => roomzaApi.reviewAdminRentalIncident(incident.id, { decision: "DISMISS", note }, token), "Incident dismissed."); }} className="rounded-lg border border-navy-900/15 bg-white px-3 py-2 text-[11px] font-semibold text-navy-800">Dismiss</button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {!loading && tab === "audit" && (
        <div className="rounded-2xl border border-navy-900/10 bg-white p-5 shadow-sm">
          <h3 className="font-serif text-xl font-semibold text-navy-900">Rental audit trail</h3>
          <p className="mt-1 text-xs text-navy-600">Sensitive rental moderation, landlord, refund, penalty and settlement decisions are recorded here.</p>
          <div className="mt-4 space-y-2">
            {auditLogs.length === 0 && <p className="text-sm text-navy-600">No audit entries recorded yet.</p>}
            {auditLogs.map((log) => (
              <div key={log.id} className="rounded-xl border border-navy-900/10 bg-alabaster-50 p-3.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-navy-900">{log.action}</span>
                  <span className="text-[10px] text-navy-500">{formatDateTime(log.created_at)} · {log.actor_username || "system"}</span>
                </div>
                <p className="mt-1 text-navy-700">{log.message}</p>
                <p className="mt-1 text-[10px] text-navy-500">{log.object_type} #{log.object_id}</p>
                {log.payload && Object.keys(log.payload).length > 0 && (
                  <p className="mt-1 break-all font-mono text-[10px] text-navy-500">{JSON.stringify(log.payload)}</p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
