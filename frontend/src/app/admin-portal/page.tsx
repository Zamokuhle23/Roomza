"use client";

import {
  AlertTriangle,
  Building2,
  CalendarOff,
  CheckCircle2,
  KeyRound,
  LayoutDashboard,
  Loader2,
  LogOut,
  MapPin,
  MessageSquare,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Smartphone,
  Trash2,
  Upload,
  Users,
  Wallet,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { RentalsAdminPanel } from "@/components/admin/RentalsAdminPanel";
import { WhatsAppAdminPanel } from "@/components/admin/WhatsAppAdminPanel";
import { ApiError, roomzaApi } from "@/lib/api";
import { formatDateTimeRange, formatSZL, todayISO } from "@/lib/format";
import type {
  AdminOverview,
  AvailabilityBlock,
  BookingAdmin,
  CustomerRecord,
  Location,
  PaymentAdmin,
  Property,
} from "@/types/roomza";

type AdminTab =
  | "overview"
  | "bookings"
  | "payments"
  | "properties"
  | "availability"
  | "locations"
  | "customers"
  | "whatsapp"
  | "rentals";

export default function AdminPortalPage() {
  const [token, setToken] = useState<string | null>(null);
  const [adminUser, setAdminUser] = useState<{ username: string; full_name: string } | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loggingIn, setLoggingIn] = useState(false);

  const [activeTab, setActiveTab] = useState<AdminTab>("overview");
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [bookings, setBookings] = useState<BookingAdmin[]>([]);
  const [properties, setProperties] = useState<Property[]>([]);
  const [locations, setLocations] = useState<Location[]>([]);
  const [blocks, setBlocks] = useState<AvailabilityBlock[]>([]);
  const [customers, setCustomers] = useState<CustomerRecord[]>([]);
  const [payments, setPayments] = useState<PaymentAdmin[]>([]);
  const [loadingData, setLoadingData] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<string | null>(null);
  const [bannerIsError, setBannerIsError] = useState(false);

  // Filters & modals
  const [bookingStatusFilter, setBookingStatusFilter] = useState("ALL");
  const [bookingSearch, setBookingSearch] = useState("");
  const [pinDrafts, setPinDrafts] = useState<Record<number, string>>({});
  const [instructionDrafts, setInstructionDrafts] = useState<Record<number, string>>({});

  // MTN MoMo payments admin state
  const [paymentStatusFilter, setPaymentStatusFilter] = useState("ALL");
  const [paymentSearch, setPaymentSearch] = useState("");
  const [paymentFlaggedOnly, setPaymentFlaggedOnly] = useState(false);
  const [paymentBusyId, setPaymentBusyId] = useState<number | null>(null);
  const [refundDrafts, setRefundDrafts] = useState<Record<number, string>>({});

  // Property editor state
  const [editingProperty, setEditingProperty] = useState<Partial<Property> & { location_id?: number } | null>(null);
  const [savingProp, setSavingProp] = useState(false);
  const [uploadingImageFor, setUploadingImageFor] = useState<number | null>(null);
  const [propertyImageFile, setPropertyImageFile] = useState<File | null>(null);

  // New location form
  const [newLocName, setNewLocName] = useState("");
  const [newLocRegion, setNewLocRegion] = useState("Manzini Region");
  const [newLocTagline, setNewLocTagline] = useState("");

  // New availability block form
  const [blockPropId, setBlockPropId] = useState<number>(0);
  const [blockStart, setBlockStart] = useState(`${todayISO()}T09:00`);
  const [blockEnd, setBlockEnd] = useState(`${todayISO()}T12:00`);
  const [blockReason, setBlockReason] = useState("Suite maintenance & smart-lock inspection");

  const loadAllData = useCallback(async (authToken: string) => {
    setLoadingData(true);
    try {
      const [ov, bks, props, locs, blks, custs, pays] = await Promise.all([
        roomzaApi.getAdminOverview(authToken),
        roomzaApi.getAdminBookings(authToken),
        roomzaApi.getAdminProperties(authToken),
        roomzaApi.getAdminLocations(authToken),
        roomzaApi.getAvailabilityBlocks(authToken),
        roomzaApi.getAdminCustomers(authToken),
        roomzaApi.getAdminPayments(authToken),
      ]);
      setOverview(ov);
      setBookings(bks);
      setProperties(props);
      setLocations(locs);
      setBlocks(blks);
      setCustomers(custs);
      setPayments(pays);
      if (props.length > 0) {
        setBlockPropId((prev) => prev || props[0].id);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        localStorage.removeItem("roomza_admin_token");
        setToken(null);
      }
    } finally {
      setLoadingData(false);
    }
  }, []);

  useEffect(() => {
    const saved = localStorage.getItem("roomza_admin_token");
    if (!saved) {
      setCheckingAuth(false);
      return;
    }
    roomzaApi
      .adminMe(saved)
      .then((user) => {
        setToken(saved);
        setAdminUser(user);
        loadAllData(saved);
      })
      .catch(() => {
        localStorage.removeItem("roomza_admin_token");
      })
      .finally(() => setCheckingAuth(false));
  }, [loadAllData]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setLoggingIn(true);
    setLoginError(null);
    try {
      const res = await roomzaApi.adminLogin(username, password);
      localStorage.setItem("roomza_admin_token", res.access);
      setToken(res.access);
      setAdminUser(res.user);
      await loadAllData(res.access);
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Invalid administrator credentials.");
    } finally {
      setLoggingIn(false);
    }
  }

  function handleLogout() {
    localStorage.removeItem("roomza_admin_token");
    setToken(null);
    setAdminUser(null);
  }

  function flash(msg: string, isError = false) {
    setBannerMsg(msg);
    setBannerIsError(isError);
    setTimeout(() => setBannerMsg(null), 5000);
  }

  async function handleRefreshPayment(p: PaymentAdmin) {
    if (!token) return;
    setPaymentBusyId(p.id);
    try {
      const updated = await roomzaApi.refreshAdminPayment(token, p.id);
      setPayments((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      flash(`Payment ${p.reference} verified with MTN MoMo: ${updated.status_display}.`);
    } catch (err) {
      flash(err instanceof ApiError ? err.message : "Could not verify payment with MTN MoMo.", true);
    } finally {
      setPaymentBusyId(null);
    }
  }

  async function handleRefundPayment(p: PaymentAdmin) {
    if (!token) return;
    const reason = (refundDrafts[p.id] || "").trim();
    if (!reason) {
      flash("Enter a refund reason before requesting a refund.", true);
      return;
    }
    if (!window.confirm(`Refund ${formatSZL(p.amount)} to ${p.phone} via MTN MoMo?`)) return;
    setPaymentBusyId(p.id);
    try {
      const updated = await roomzaApi.refundAdminPayment(token, p.id, reason);
      setPayments((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      flash(`Refund requested for ${p.reference} (${updated.refund_status || updated.status_display}).`);
    } catch (err) {
      flash(err instanceof ApiError ? err.message : "Could not request refund.", true);
    } finally {
      setPaymentBusyId(null);
    }
  }

  async function handleConfirmBooking(b: BookingAdmin) {
    if (!token) return;
    const pin = pinDrafts[b.id] ?? b.access_password;
    const instructions = instructionDrafts[b.id] ?? b.access_instructions;
    await roomzaApi.confirmAdminBooking(token, b.id, {
      access_password: pin,
      access_instructions: instructions,
    });
    flash(`Reservation ${b.reference} confirmed with access PIN.`);
    await loadAllData(token);
  }

  async function handleGeneratePin(b: BookingAdmin) {
    if (!token) return;
    const updated = await roomzaApi.generateBookingPin(token, b.id);
    setPinDrafts((prev) => ({ ...prev, [b.id]: updated.access_password }));
    flash(`Generated secure PIN ${updated.access_password} for ${b.reference}.`);
    await loadAllData(token);
  }

  async function handleCancelBooking(b: BookingAdmin) {
    if (!token) return;
    await roomzaApi.cancelAdminBooking(token, b.id);
    flash(`Reservation ${b.reference} cancelled and availability freed.`);
    await loadAllData(token);
  }

  async function handleSaveProperty(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !editingProperty) return;
    setSavingProp(true);
    try {
      const locationId =
        editingProperty.location_id || editingProperty.location?.id || locations[0]?.id;
      if (!locationId) {
        flash("No operating location exists yet. Add a location in the Locations tab before saving a suite.", true);
        return;
      }
      const payload = {
        location: locationId,
        title: editingProperty.title,
        tagline: editingProperty.tagline || "",
        description: editingProperty.description || "",
        address_hint: editingProperty.address_hint || "",
        hourly_rate: editingProperty.hourly_rate || "50.00",
        overnight_rate: editingProperty.overnight_rate || "200.00",
        allows_hourly: editingProperty.allows_hourly ?? true,
        allows_overnight: editingProperty.allows_overnight ?? true,
        min_hours: editingProperty.min_hours ?? 1,
        max_hours: editingProperty.max_hours ?? 8,
        max_guests: editingProperty.max_guests ?? 2,
        area_sqm: editingProperty.area_sqm ?? 42,
        featured: editingProperty.featured ?? false,
        is_active: editingProperty.is_active ?? true,
        smart_lock_device_id: editingProperty.smart_lock_device_id || "",
        default_access_instructions: editingProperty.default_access_instructions || "",
      };

      let saved: Property;
      if (editingProperty.id) {
        saved = await roomzaApi.updateAdminProperty(token, editingProperty.id, payload);
      } else {
        saved = await roomzaApi.createAdminProperty(token, payload);
      }
      if (propertyImageFile && saved?.id) {
        setUploadingImageFor(saved.id);
        const fd = new FormData();
        fd.append("image", propertyImageFile);
        fd.append("is_primary", "true");
        await roomzaApi.uploadPropertyImage(token, saved.id, fd);
      }
      flash(
        propertyImageFile
          ? `${editingProperty.id ? "Updated" : "Created"} suite "${editingProperty.title}" and uploaded its photo.`
          : `${editingProperty.id ? "Updated" : "Created"} suite "${editingProperty.title}".`
      );
      setEditingProperty(null);
      setPropertyImageFile(null);
      await loadAllData(token);
    } catch (err) {
      flash(
        err instanceof ApiError
          ? err.message
          : "Could not save this suite. Check the details and try again.",
        true
      );
    } finally {
      setSavingProp(false);
      setUploadingImageFor(null);
    }
  }

  async function handleUploadImage(propertyId: number, file: File) {
    if (!token) return;
    setUploadingImageFor(propertyId);
    try {
      const fd = new FormData();
      fd.append("image", file);
      fd.append("is_primary", "true");
      await roomzaApi.uploadPropertyImage(token, propertyId, fd);
      flash("Uploaded property photograph.");
      await loadAllData(token);
    } finally {
      setUploadingImageFor(null);
    }
  }

  async function handleCreateLocation(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !newLocName.trim()) return;
    await roomzaApi.createAdminLocation(token, {
      name: newLocName.trim(),
      region: newLocRegion.trim(),
      tagline: newLocTagline.trim(),
      is_active: true,
    });
    setNewLocName("");
    setNewLocTagline("");
    flash("Added new Eswatini operating location.");
    await loadAllData(token);
  }

  async function handleCreateBlock(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !blockPropId) return;
    await roomzaApi.createAvailabilityBlock(token, {
      property: blockPropId,
      start_datetime: new Date(blockStart).toISOString(),
      end_datetime: new Date(blockEnd).toISOString(),
      reason: blockReason,
    });
    flash("Created property availability block.");
    await loadAllData(token);
  }

  if (checkingAuth) {
    return (
      <div className="min-h-screen bg-navy-950 flex items-center justify-center text-gold-300 gap-3">
        <Loader2 className="h-5 w-5 animate-spin" />
        Verifying ROOMZA Admin Session...
      </div>
    );
  }

  if (!token) {
    return (
      <div className="min-h-screen bg-navy-950 flex items-center justify-center px-4 py-12 text-white">
        <div className="w-full max-w-md rounded-3xl border border-gold-400/25 bg-navy-900 p-8 shadow-luxury">
          <div className="flex items-center gap-3 mb-6">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-gold-400/40 bg-navy-800 text-gold-400">
              <ShieldCheck className="h-6 w-6" />
            </div>
            <div>
              <p className="font-serif text-2xl font-semibold tracking-wider">ROOMZA Admin</p>
              <p className="text-xs uppercase tracking-[0.2em] text-gold-300">
                Operations & Access Control
              </p>
            </div>
          </div>

          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="text-xs uppercase tracking-wider text-white/65">Username</label>
              <input
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="admin"
                className="mt-1.5 w-full rounded-2xl border border-white/15 bg-navy-950 px-4 py-3 text-sm text-white focus:border-gold-400 focus:outline-none"
              />
            </div>
            <div>
              <label className="text-xs uppercase tracking-wider text-white/65">Password</label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
                className="mt-1.5 w-full rounded-2xl border border-white/15 bg-navy-950 px-4 py-3 text-sm text-white focus:border-gold-400 focus:outline-none"
              />
            </div>

            {loginError && (
              <p className="rounded-xl bg-rose-500/20 border border-rose-400/30 p-3 text-xs text-rose-200">
                {loginError}
              </p>
            )}

            <button
              type="submit"
              disabled={loggingIn}
              className="w-full rounded-2xl bg-gradient-to-r from-gold-400 to-gold-500 py-3.5 text-xs font-bold uppercase tracking-wider text-navy-950 shadow-goldGlow hover:brightness-110 disabled:opacity-50"
            >
              {loggingIn ? "Signing In..." : "Sign In to Command Center"}
            </button>
          </form>

          <div className="mt-6 rounded-2xl border border-white/10 bg-navy-950/70 p-4 text-xs text-white/65">
            <p className="font-semibold text-gold-300">Local Demo Credentials</p>
            <p className="mt-1 font-mono">admin / RoomzaAdmin2026!</p>
          </div>

          <Link
            href="/"
            className="mt-5 block text-center text-xs text-white/60 hover:text-gold-300"
          >
            ← Return to Public Site
          </Link>
        </div>
      </div>
    );
  }

  const filteredBookings = bookings.filter((b) => {
    if (bookingStatusFilter !== "ALL" && b.status !== bookingStatusFilter) return false;
    if (bookingSearch.trim()) {
      const q = bookingSearch.toLowerCase();
      const hay = `${b.reference} ${b.customer_detail.full_name} ${b.customer_detail.phone} ${b.property_title}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const filteredPayments = payments.filter((p) => {
    if (paymentStatusFilter !== "ALL" && p.status !== paymentStatusFilter) return false;
    if (paymentFlaggedOnly && !p.flagged_for_review && p.status !== "LATE_PAYMENT") return false;
    if (paymentSearch.trim()) {
      const q = paymentSearch.toLowerCase();
      const hay = `${p.reference} ${p.booking_reference} ${p.customer_name} ${p.customer_email} ${p.customer_phone} ${p.phone} ${p.property_title} ${p.momo_reference_id} ${p.momo_financial_transaction_id} ${p.status}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const navItems: { id: AdminTab; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
    { id: "overview", label: "Overview", icon: LayoutDashboard },
    { id: "bookings", label: "Reservations & PINs", icon: KeyRound },
    { id: "payments", label: "MTN MoMo Payments", icon: Wallet },
    { id: "properties", label: "Suites & Pricing", icon: Building2 },
    { id: "availability", label: "Availability Blocks", icon: CalendarOff },
    { id: "locations", label: "Locations", icon: MapPin },
    { id: "customers", label: "Customers", icon: Users },
    { id: "whatsapp", label: "WhatsApp & Identity", icon: MessageSquare },
    { id: "rentals", label: "Rentals Marketplace", icon: Building2 },
  ];

  return (
    <div className="min-h-screen bg-alabaster-50 text-navy-900 flex flex-col lg:flex-row">
      {/* Sidebar */}
      <aside className="lg:w-68 bg-navy-950 text-white p-6 flex flex-col justify-between shrink-0">
        <div>
          <div className="flex items-center justify-between lg:block">
            <Link href="/" className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-gold-400/40 bg-navy-800 text-gold-400">
                <Sparkles className="h-5 w-5" />
              </div>
              <div>
                <p className="font-serif text-xl font-semibold tracking-widest">ROOMZA</p>
                <p className="text-[10px] uppercase tracking-[0.22em] text-gold-300">
                  Admin Console
                </p>
              </div>
            </Link>
          </div>

          <nav className="mt-8 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-1 gap-1.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  className={`flex items-center gap-3 rounded-2xl px-4 py-3 text-xs font-semibold transition ${
                    active
                      ? "bg-gold-400 text-navy-950 shadow-goldGlow"
                      : "text-white/75 hover:bg-white/5 hover:text-white"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="mt-8 border-t border-white/10 pt-5 flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="truncate text-xs font-semibold text-white">
              {adminUser?.full_name || "Admin"}
            </p>
            <p className="truncate text-[11px] text-white/50">@{adminUser?.username}</p>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            className="rounded-xl border border-white/15 p-2 text-white/70 hover:border-rose-400 hover:text-rose-300"
            title="Sign out"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 p-5 sm:p-8 lg:p-10 space-y-6 overflow-y-auto">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="font-serif text-3xl font-semibold text-navy-900">
              {navItems.find((n) => n.id === activeTab)?.label}
            </h1>
            <p className="text-xs text-navy-600">
              Manage ROOMZA properties, live availability, reservations, and smart access codes.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="rounded-full border border-navy-900/15 bg-white px-4 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400"
            >
              View Live Site
            </Link>
            <button
              type="button"
              onClick={() => loadAllData(token)}
              className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-4 py-2 text-xs font-semibold text-gold-300"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loadingData ? "animate-spin" : ""}`} />
              Sync
            </button>
          </div>
        </div>

        {bannerMsg && (
          <div
            className={`rounded-2xl border px-5 py-3 text-sm font-medium ${
              bannerIsError
                ? "border-rose-300 bg-rose-50 text-rose-900"
                : "border-emerald-300 bg-emerald-50 text-emerald-900"
            }`}
          >
            {bannerMsg}
          </div>
        )}

        {/* OVERVIEW TAB */}
        {activeTab === "overview" && overview && (
          <div className="space-y-8">
            <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-4">
              <div className="rounded-3xl bg-navy-900 p-6 text-white shadow-luxury">
                <p className="text-xs uppercase tracking-widest text-gold-300">Confirmed Revenue</p>
                <p className="mt-2 font-serif text-4xl font-bold">
                  {formatSZL(overview.total_revenue)}
                </p>
                <p className="mt-1 text-xs text-white/60">
                  +{formatSZL(overview.pending_revenue)} pending confirmation
                </p>
              </div>
              <div className="rounded-3xl border border-navy-900/10 bg-white p-6">
                <p className="text-xs uppercase tracking-widest text-navy-500">Reservations</p>
                <p className="mt-2 font-serif text-4xl font-bold text-navy-900">
                  {overview.bookings.total}
                </p>
                <p className="mt-1 text-xs text-navy-600">
                  {overview.bookings.pending} pending · {overview.bookings.confirmed} confirmed
                </p>
              </div>
              <div className="rounded-3xl border border-navy-900/10 bg-white p-6">
                <p className="text-xs uppercase tracking-widest text-navy-500">Active Suites</p>
                <p className="mt-2 font-serif text-4xl font-bold text-navy-900">
                  {overview.active_properties}
                </p>
                <p className="mt-1 text-xs text-navy-600">
                  Across {overview.active_locations} Eswatini locations
                </p>
              </div>
              <div className="rounded-3xl border border-navy-900/10 bg-white p-6">
                <p className="text-xs uppercase tracking-widest text-navy-500">Guests Directory</p>
                <p className="mt-2 font-serif text-4xl font-bold text-navy-900">
                  {overview.total_customers}
                </p>
                <p className="mt-1 text-xs text-navy-600">
                  {overview.bookings.hourly} hourly · {overview.bookings.overnight} overnight
                </p>
              </div>
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <div className="rounded-3xl border border-navy-900/10 bg-white p-6">
                <h2 className="font-serif text-xl font-semibold text-navy-900">
                  Performance by Location
                </h2>
                <div className="mt-4 divide-y divide-navy-900/10">
                  {overview.location_breakdown.map((loc) => (
                    <div key={loc.id} className="py-3 flex items-center justify-between text-sm">
                      <div>
                        <p className="font-semibold text-navy-900">{loc.name}</p>
                        <p className="text-xs text-navy-500">
                          {loc.property_count} suite(s) · {loc.booking_count} booking(s)
                        </p>
                      </div>
                      <span className="font-mono font-semibold text-navy-900">
                        {formatSZL(loc.revenue)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-3xl border border-navy-900/10 bg-white p-6">
                <h2 className="font-serif text-xl font-semibold text-navy-900">
                  Latest Reservations
                </h2>
                <div className="mt-4 divide-y divide-navy-900/10">
                  {overview.recent_bookings.map((b) => (
                    <div key={b.id} className="py-3 flex items-center justify-between gap-3 text-sm">
                      <div className="min-w-0">
                        <p className="font-semibold text-navy-900 truncate">
                          {b.reference} · {b.customer_detail.full_name}
                        </p>
                        <p className="text-xs text-navy-500 truncate">{b.property_title}</p>
                      </div>
                      <div className="text-right shrink-0">
                        <span className="font-semibold">{formatSZL(b.total_price)}</span>
                        <span className="block text-[10px] font-bold uppercase text-gold-600">
                          {b.status}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* BOOKINGS TAB */}
        {activeTab === "bookings" && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-navy-900/10 bg-white p-4">
              <div className="flex flex-wrap gap-2">
                {["ALL", "HOLD", "PENDING", "CONFIRMED", "CANCELLED", "EXPIRED"].map((st) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => setBookingStatusFilter(st)}
                    className={`rounded-full px-4 py-2 text-xs font-semibold ${
                      bookingStatusFilter === st
                        ? "bg-navy-900 text-gold-300"
                        : "bg-alabaster-100 text-navy-700"
                    }`}
                  >
                    {st}
                  </button>
                ))}
              </div>
              <input
                type="text"
                placeholder="Search ref, guest, suite..."
                value={bookingSearch}
                onChange={(e) => setBookingSearch(e.target.value)}
                className="rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-2 text-xs w-64"
              />
            </div>

            <div className="space-y-4">
              {filteredBookings.map((b) => (
                <div
                  key={b.id}
                  className="rounded-3xl border border-navy-900/10 bg-white p-6 shadow-sm grid gap-5 lg:grid-cols-12 items-center"
                >
                  <div className="lg:col-span-5 space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-sm font-bold text-navy-900">
                        {b.reference}
                      </span>
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                          b.status === "CONFIRMED" || b.status === "COMPLETED"
                            ? "bg-emerald-100 text-emerald-800"
                            : b.status === "CANCELLED" || b.status === "EXPIRED"
                            ? "bg-rose-100 text-rose-800"
                            : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {b.status}
                      </span>
                      <span className="rounded-full bg-alabaster-100 px-2.5 py-0.5 text-[10px] font-semibold text-navy-700">
                        {b.booking_type}
                      </span>
                    </div>
                    <p className="font-serif text-xl font-semibold text-navy-900">
                      {b.property_title}
                    </p>
                    <p className="text-xs text-navy-600">
                      {formatDateTimeRange(b.start_datetime, b.end_datetime)}
                    </p>
                    <p className="text-xs text-navy-700">
                      Guest: <strong>{b.customer_detail.full_name}</strong> · {b.customer_detail.phone} ·{" "}
                      {b.customer_detail.email}
                    </p>
                    <p className="text-xs font-bold text-gold-600">
                      Total: {formatSZL(b.total_price)}
                    </p>
                  </div>

                  {/* Access Password Assignment */}
                  <div className="lg:col-span-4 space-y-2">
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-navy-600">
                      Suite Access Password (PIN)
                    </label>
                    <div className="flex gap-2">
                      <input
                        type="text"
                        value={pinDrafts[b.id] ?? b.access_password ?? ""}
                        onChange={(e) =>
                          setPinDrafts((prev) => ({ ...prev, [b.id]: e.target.value }))
                        }
                        placeholder="Assign PIN (auto if empty)"
                        className="flex-1 rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs font-mono"
                      />
                      <button
                        type="button"
                        onClick={() => handleGeneratePin(b)}
                        className="rounded-xl border border-navy-900/15 px-3 py-2 text-xs font-semibold text-navy-800 hover:bg-alabaster-100"
                      >
                        Gen PIN
                      </button>
                    </div>
                    <input
                      type="text"
                      value={instructionDrafts[b.id] ?? b.access_instructions ?? ""}
                      onChange={(e) =>
                        setInstructionDrafts((prev) => ({ ...prev, [b.id]: e.target.value }))
                      }
                      placeholder="Access instructions for guest..."
                      className="w-full rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs"
                    />
                  </div>

                  <div className="lg:col-span-3 flex flex-wrap lg:justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => handleConfirmBooking(b)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-emerald-700"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {b.status === "CONFIRMED" ? "Save PIN" : "Confirm"}
                    </button>
                    {b.status !== "CANCELLED" && (
                      <button
                        type="button"
                        onClick={() => handleCancelBooking(b)}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-rose-300 bg-rose-50 px-3.5 py-2.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Cancel
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* PAYMENTS TAB */}
        {activeTab === "payments" && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-navy-900/10 bg-white p-4">
              <div className="flex flex-wrap gap-2">
                {[
                  "ALL",
                  "INITIATED",
                  "PENDING",
                  "SUCCESSFUL",
                  "FAILED",
                  "EXPIRED",
                  "LATE_PAYMENT",
                  "REQUIRES_REVIEW",
                  "REFUND_PENDING",
                  "REFUNDED",
                ].map((st) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => setPaymentStatusFilter(st)}
                    className={`rounded-full px-3.5 py-2 text-[11px] font-semibold ${
                      paymentStatusFilter === st
                        ? "bg-navy-900 text-gold-300"
                        : "bg-alabaster-100 text-navy-700"
                    }`}
                  >
                    {st.replace(/_/g, " ")}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => setPaymentFlaggedOnly((v) => !v)}
                  className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-[11px] font-semibold ${
                    paymentFlaggedOnly
                      ? "bg-orange-600 text-white"
                      : "bg-orange-50 text-orange-800 border border-orange-200"
                  }`}
                >
                  <AlertTriangle className="h-3.5 w-3.5" />
                  Flagged Only
                </button>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  placeholder="Search payment, booking, guest, phone..."
                  value={paymentSearch}
                  onChange={(e) => setPaymentSearch(e.target.value)}
                  className="rounded-2xl border border-navy-900/15 bg-alabaster-50 px-4 py-2 text-xs w-72"
                />
                <button
                  type="button"
                  onClick={() => loadAllData(token)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-navy-900/15 bg-white px-3 py-2 text-xs font-semibold text-navy-800 hover:border-gold-400"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${loadingData ? "animate-spin" : ""}`} />
                  Reload
                </button>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-2xl border border-navy-900/10 bg-white p-4">
                <p className="text-[11px] uppercase tracking-wider text-navy-500">Total Transactions</p>
                <p className="mt-1 font-serif text-2xl font-bold text-navy-900">{payments.length}</p>
              </div>
              <div className="rounded-2xl border border-navy-900/10 bg-white p-4">
                <p className="text-[11px] uppercase tracking-wider text-navy-500">Successful Payments</p>
                <p className="mt-1 font-serif text-2xl font-bold text-emerald-700">
                  {
                    payments.filter(
                      (p) => p.status === "SUCCESSFUL" || p.status === "REFUND_PENDING" || p.status === "REFUNDED"
                    ).length
                  }
                </p>
              </div>
              <div className="rounded-2xl border border-orange-200 bg-orange-50 p-4">
                <p className="text-[11px] uppercase tracking-wider text-orange-700">Flagged / Needs Review</p>
                <p className="mt-1 font-serif text-2xl font-bold text-orange-800">
                  {payments.filter((p) => p.flagged_for_review || p.status === "LATE_PAYMENT" || p.status === "REQUIRES_REVIEW").length}
                </p>
              </div>
            </div>

            {filteredPayments.length === 0 ? (
              <div className="rounded-3xl border border-dashed border-navy-900/15 bg-white p-10 text-center text-sm text-navy-600">
                No MTN MoMo payment transactions match these filters.
              </div>
            ) : (
              <div className="space-y-4">
                {filteredPayments.map((p) => {
                  const busy = paymentBusyId === p.id;
                  const needsWarning = p.flagged_for_review || p.status === "LATE_PAYMENT" || p.status === "REQUIRES_REVIEW";
                  const canRefund = p.status === "SUCCESSFUL" && !p.flagged_for_review;
                  const canRefresh = ["INITIATED", "PENDING", "EXPIRED", "REFUND_PENDING", "REQUIRES_REVIEW"].includes(p.status);
                  return (
                    <div
                      key={p.id}
                      className={`rounded-3xl border p-6 shadow-sm space-y-4 ${
                        needsWarning ? "border-orange-300 bg-orange-50/60" : "border-navy-900/10 bg-white"
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-4">
                        <div className="space-y-1 min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-sm font-bold text-navy-900">{p.reference}</span>
                            <span
                              className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold uppercase ${
                                p.status === "SUCCESSFUL"
                                  ? "bg-emerald-100 text-emerald-800"
                                  : ["INITIATED", "PENDING"].includes(p.status)
                                  ? "bg-amber-100 text-amber-800"
                                  : needsWarning || p.status === "REFUND_PENDING"
                                  ? "bg-orange-100 text-orange-800"
                                  : "bg-rose-100 text-rose-800"
                              }`}
                            >
                              {p.status.replace(/_/g, " ")}
                            </span>
                            {p.flagged_for_review && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-orange-600 px-2.5 py-0.5 text-[10px] font-bold uppercase text-white">
                                <AlertTriangle className="h-3 w-3" />
                                Flagged
                              </span>
                            )}
                            <span className="rounded-full bg-alabaster-100 px-2.5 py-0.5 text-[10px] font-semibold text-navy-700">
                              {p.provider} · {p.method}
                            </span>
                          </div>
                          <p className="font-serif text-xl font-semibold text-navy-900">{p.property_title}</p>
                          <p className="text-xs text-navy-600">
                            {p.location_name} · Booking{" "}
                            <span className="font-mono font-semibold">{p.booking_reference}</span> ({p.booking_status} /{" "}
                            {p.booking_payment_status})
                          </p>
                          <p className="text-xs text-navy-700">
                            Guest: <strong>{p.customer_name}</strong> · {p.customer_phone} · {p.customer_email}
                          </p>
                        </div>
                        <div className="text-right shrink-0">
                          <p className="font-serif text-2xl font-bold text-navy-900">
                            {p.currency} {p.amount}
                          </p>
                          <p className="text-[11px] text-navy-500">Booking total {formatSZL(p.booking_total_price)}</p>
                          <p className="text-[11px] text-navy-600 inline-flex items-center gap-1 mt-1">
                            <Smartphone className="h-3 w-3" />
                            <span className="font-mono">{p.phone}</span>
                          </p>
                        </div>
                      </div>

                      {needsWarning && (
                        <div className="rounded-2xl border border-orange-300 bg-orange-100/70 p-3.5 flex items-start gap-2.5 text-xs text-orange-900">
                          <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                          <div>
                            <p className="font-semibold">
                              {p.status === "LATE_PAYMENT"
                                ? "Late payment detected — funds received after hold expired and slot was reallocated."
                                : p.status === "REQUIRES_REVIEW"
                                ? "Payment requires manual review before confirmation."
                                : "Payment flagged for review."}
                            </p>
                            {p.review_reason && <p className="mt-0.5">{p.review_reason}</p>}
                            {p.late_payment_detected_at && (
                              <p className="mt-0.5 text-[11px]">
                                Late payment detected at {new Date(p.late_payment_detected_at).toLocaleString()}
                              </p>
                            )}
                          </div>
                        </div>
                      )}

                      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4 text-[11px] text-navy-700 border-t border-navy-900/10 pt-3">
                        <div>
                          <span className="block uppercase tracking-wider text-navy-500">MoMo Ref ID</span>
                          <span className="font-mono break-all">{p.momo_reference_id || "—"}</span>
                        </div>
                        <div>
                          <span className="block uppercase tracking-wider text-navy-500">Financial Tx ID</span>
                          <span className="font-mono break-all">{p.momo_financial_transaction_id || "—"}</span>
                        </div>
                        <div>
                          <span className="block uppercase tracking-wider text-navy-500">MoMo Status</span>
                          <span className="font-mono">{p.momo_status || "—"}</span>
                        </div>
                        <div>
                          <span className="block uppercase tracking-wider text-navy-500">Timeline</span>
                          <span>
                            Started {p.initiated_at ? new Date(p.initiated_at).toLocaleString() : "—"}
                            {p.completed_at ? ` · Completed ${new Date(p.completed_at).toLocaleString()}` : ""}
                          </span>
                        </div>
                        {p.expires_at && (
                          <div>
                            <span className="block uppercase tracking-wider text-navy-500">Hold Expires</span>
                            <span>{new Date(p.expires_at).toLocaleString()}</span>
                          </div>
                        )}
                        {p.failure_reason && (
                          <div className="sm:col-span-2">
                            <span className="block uppercase tracking-wider text-navy-500">Failure Reason</span>
                            <span className="text-rose-800">{p.failure_reason}</span>
                          </div>
                        )}
                        {(p.refund_status || p.refund_reason || p.refund_reference_id) && (
                          <div className="sm:col-span-2 lg:col-span-4 rounded-xl bg-alabaster-100 p-3">
                            <span className="block uppercase tracking-wider text-navy-500">Refund</span>
                            <span>
                              Status: <strong>{p.refund_status || "—"}</strong>
                              {p.refund_reason ? ` · Reason: ${p.refund_reason}` : ""}
                              {p.refund_reference_id ? (
                                <>
                                  {" "}
                                  · Ref: <span className="font-mono">{p.refund_reference_id}</span>
                                </>
                              ) : null}
                            </span>
                          </div>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-2 border-t border-navy-900/10 pt-3">
                        {canRefresh && (
                          <button
                            type="button"
                            onClick={() => handleRefreshPayment(p)}
                            disabled={busy}
                            className="inline-flex items-center gap-1.5 rounded-xl bg-navy-900 px-4 py-2 text-xs font-semibold text-gold-300 hover:bg-navy-800 disabled:opacity-50"
                          >
                            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                            Check Status
                          </button>
                        )}
                        {canRefund && (
                          <>
                            <input
                              type="text"
                              value={refundDrafts[p.id] || ""}
                              onChange={(e) =>
                                setRefundDrafts((prev) => ({ ...prev, [p.id]: e.target.value }))
                              }
                              placeholder="Refund reason (required)"
                              className="flex-1 min-w-[200px] rounded-xl border border-navy-900/15 bg-alabaster-50 px-3 py-2 text-xs"
                            />
                            <button
                              type="button"
                              onClick={() => handleRefundPayment(p)}
                              disabled={busy}
                              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-300 bg-rose-50 px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                            >
                              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <XCircle className="h-3.5 w-3.5" />}
                              Refund via MoMo
                            </button>
                          </>
                        )}
                        {!canRefresh && !canRefund && (
                          <p className="text-[11px] text-navy-500">
                            {p.status === "REFUND_PENDING"
                              ? "Refund is pending with MTN MoMo — check status to reconcile."
                              : "No further action available for this payment."}
                          </p>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* PROPERTIES TAB */}
        {activeTab === "properties" && (
          <div className="space-y-6">
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => {
                  setPropertyImageFile(null);
                  setEditingProperty({
                    location_id: locations[0]?.id,
                    title: "",
                    tagline: "",
                    description: "",
                    hourly_rate: "50.00",
                    overnight_rate: "200.00",
                    allows_hourly: true,
                    allows_overnight: true,
                    min_hours: 1,
                    max_hours: 8,
                    max_guests: 2,
                    area_sqm: 42,
                    featured: false,
                    is_active: true,
                  });
                }}
                className="inline-flex items-center gap-2 rounded-full bg-navy-900 px-5 py-2.5 text-xs font-semibold uppercase tracking-wider text-gold-300"
              >
                <Plus className="h-4 w-4" />
                Add New Suite
              </button>
            </div>

            {editingProperty && (
              <form
                onSubmit={handleSaveProperty}
                className="rounded-3xl border border-gold-400/40 bg-white p-6 shadow-luxury space-y-4"
              >
                <h2 className="font-serif text-2xl font-semibold text-navy-900">
                  {editingProperty.id ? "Edit Suite" : "Create New Suite"}
                </h2>
                <div className="grid gap-4 sm:grid-cols-2">
                  <input
                    required
                    placeholder="Suite Title *"
                    value={editingProperty.title || ""}
                    onChange={(e) =>
                      setEditingProperty((p) => ({ ...p, title: e.target.value }))
                    }
                    className="rounded-xl border border-navy-900/15 px-3.5 py-2.5 text-sm"
                  />
                  <div>
                    <select
                      required
                      value={editingProperty.location_id || editingProperty.location?.id || ""}
                      onChange={(e) =>
                        setEditingProperty((p) => ({
                          ...p,
                          location_id: Number(e.target.value),
                        }))
                      }
                      className="w-full rounded-xl border border-navy-900/15 px-3.5 py-2.5 text-sm"
                    >
                      {locations.length === 0 && <option value="">No locations yet</option>}
                      {locations.map((l) => (
                        <option key={l.id} value={l.id}>
                          {l.name}
                        </option>
                      ))}
                    </select>
                    {locations.length === 0 && (
                      <p className="mt-1 text-[11px] text-rose-700">
                        Add an operating location in the Locations tab first.
                      </p>
                    )}
                  </div>
                  <input
                    placeholder="Short Tagline"
                    value={editingProperty.tagline || ""}
                    onChange={(e) =>
                      setEditingProperty((p) => ({ ...p, tagline: e.target.value }))
                    }
                    className="sm:col-span-2 rounded-xl border border-navy-900/15 px-3.5 py-2.5 text-sm"
                  />
                  <div>
                    <label className="text-[11px] font-semibold text-navy-600">
                      Hourly Rate (SZL)
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      value={editingProperty.hourly_rate || "50.00"}
                      onChange={(e) =>
                        setEditingProperty((p) => ({ ...p, hourly_rate: e.target.value }))
                      }
                      className="mt-1 w-full rounded-xl border border-navy-900/15 px-3.5 py-2 text-sm"
                    />
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold text-navy-600">
                      Overnight Rate (SZL)
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      value={editingProperty.overnight_rate || "200.00"}
                      onChange={(e) =>
                        setEditingProperty((p) => ({ ...p, overnight_rate: e.target.value }))
                      }
                      className="mt-1 w-full rounded-xl border border-navy-900/15 px-3.5 py-2 text-sm"
                    />
                  </div>
                  <textarea
                    rows={3}
                    required
                    placeholder="Suite description..."
                    value={editingProperty.description || ""}
                    onChange={(e) =>
                      setEditingProperty((p) => ({ ...p, description: e.target.value }))
                    }
                    className="sm:col-span-2 rounded-xl border border-navy-900/15 px-3.5 py-2.5 text-sm"
                  />
                </div>
                <div className="rounded-2xl border border-dashed border-navy-900/20 bg-alabaster-50 p-4">
                  <label className="block text-xs font-semibold uppercase tracking-wider text-navy-700">
                    Property Photo {editingProperty.id ? "(optional replacement)" : "(optional)"}
                  </label>
                  <p className="mt-1 text-[11px] text-navy-500">
                    Upload a JPG, PNG or WebP image. It is saved as the primary suite photo when you save this form.
                  </p>
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    onChange={(e) => setPropertyImageFile(e.target.files?.[0] || null)}
                    className="mt-2 block w-full cursor-pointer rounded-xl border border-navy-900/15 bg-white px-3 py-2 text-xs text-navy-800 file:mr-3 file:rounded-lg file:border-0 file:bg-navy-900 file:px-3 file:py-1.5 file:text-[11px] file:font-semibold file:text-gold-300"
                  />
                  {propertyImageFile && (
                    <p className="mt-2 text-xs font-medium text-emerald-800">
                      Selected: {propertyImageFile.name}
                    </p>
                  )}
                </div>
                <div className="flex flex-wrap gap-5 text-xs font-medium">
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={editingProperty.featured ?? false}
                      onChange={(e) =>
                        setEditingProperty((p) => ({ ...p, featured: e.target.checked }))
                      }
                    />
                    Featured on Homepage
                  </label>
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={editingProperty.is_active ?? true}
                      onChange={(e) =>
                        setEditingProperty((p) => ({ ...p, is_active: e.target.checked }))
                      }
                    />
                    Active for Booking
                  </label>
                </div>
                <div className="flex gap-3">
                  <button
                    type="submit"
                    disabled={savingProp}
                    className="rounded-xl bg-navy-900 px-5 py-2.5 text-xs font-semibold text-gold-300"
                  >
                    {savingProp ? "Saving..." : "Save Suite"}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setEditingProperty(null);
                      setPropertyImageFile(null);
                    }}
                    className="rounded-xl border border-navy-900/15 px-5 py-2.5 text-xs font-semibold"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            )}

            <div className="grid gap-6 md:grid-cols-2">
              {properties.map((prop) => (
                <div
                  key={prop.id}
                  className="rounded-3xl border border-navy-900/10 bg-white p-6 space-y-4"
                >
                  <div className="flex gap-4">
                    <img
                      src={prop.primary_image || "/images/prop-ngwane-park.jpg"}
                      alt={prop.title}
                      className="h-24 w-32 rounded-2xl object-cover bg-navy-900 shrink-0"
                    />
                    <div className="min-w-0 flex-1">
                      <span className="text-[10px] font-bold uppercase tracking-widest text-gold-600">
                        {prop.location_detail?.name || prop.location?.name}
                      </span>
                      <h3 className="font-serif text-xl font-semibold text-navy-900 truncate">
                        {prop.title}
                      </h3>
                      <p className="mt-1 text-xs font-semibold text-navy-800">
                        {formatSZL(prop.hourly_rate)}/hr · {formatSZL(prop.overnight_rate)}/night
                      </p>
                      <p className="mt-1 text-[11px] text-navy-500">
                        Lock ID: {prop.smart_lock_device_id || "Manual PIN"} ·{" "}
                        {prop.is_active ? "Active" : "Paused"}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-navy-900/10">
                    <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-navy-900/15 px-3 py-2 text-xs font-semibold text-navy-800 hover:bg-alabaster-100">
                      <Upload className="h-3.5 w-3.5 text-gold-600" />
                      {uploadingImageFor === prop.id ? "Uploading..." : "Upload Photo"}
                      <input
                        type="file"
                        accept="image/*"
                        className="hidden"
                        onChange={(e) => {
                          const file = e.target.files?.[0];
                          if (file) handleUploadImage(prop.id, file);
                        }}
                      />
                    </label>
                    <button
                      type="button"
                      onClick={() => {
                        setPropertyImageFile(null);
                        setEditingProperty({
                          ...prop,
                          location_id:
                            typeof prop.location === "number"
                              ? prop.location
                              : prop.location?.id,
                        });
                      }}
                      className="rounded-xl bg-navy-900 px-4 py-2 text-xs font-semibold text-gold-300"
                    >
                      Edit Pricing & Details
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* AVAILABILITY BLOCKS TAB */}
        {activeTab === "availability" && (
          <div className="grid gap-6 lg:grid-cols-12">
            <form
              onSubmit={handleCreateBlock}
              className="lg:col-span-5 rounded-3xl border border-navy-900/10 bg-white p-6 space-y-4 h-fit"
            >
              <h2 className="font-serif text-xl font-semibold text-navy-900">
                Block Suite Availability
              </h2>
              <select
                value={blockPropId}
                onChange={(e) => setBlockPropId(Number(e.target.value))}
                className="w-full rounded-xl border border-navy-900/15 px-3.5 py-2.5 text-sm"
              >
                {properties.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
              <div>
                <label className="text-xs text-navy-600">From</label>
                <input
                  type="datetime-local"
                  value={blockStart}
                  onChange={(e) => setBlockStart(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-navy-900/15 px-3.5 py-2 text-sm"
                />
              </div>
              <div>
                <label className="text-xs text-navy-600">Until</label>
                <input
                  type="datetime-local"
                  value={blockEnd}
                  onChange={(e) => setBlockEnd(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-navy-900/15 px-3.5 py-2 text-sm"
                />
              </div>
              <input
                type="text"
                value={blockReason}
                onChange={(e) => setBlockReason(e.target.value)}
                placeholder="Reason (e.g. maintenance)"
                className="w-full rounded-xl border border-navy-900/15 px-3.5 py-2.5 text-sm"
              />
              <button
                type="submit"
                className="w-full rounded-xl bg-navy-900 py-3 text-xs font-semibold uppercase tracking-wider text-gold-300"
              >
                Add Block
              </button>
            </form>

            <div className="lg:col-span-7 space-y-3">
              {blocks.map((blk) => (
                <div
                  key={blk.id}
                  className="rounded-2xl border border-navy-900/10 bg-white p-5 flex items-center justify-between gap-4"
                >
                  <div>
                    <p className="font-semibold text-navy-900">{blk.property_title}</p>
                    <p className="text-xs text-navy-600">
                      {formatDateTimeRange(blk.start_datetime, blk.end_datetime)}
                    </p>
                    <p className="mt-1 text-xs text-gold-600">{blk.reason}</p>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      await roomzaApi.deleteAvailabilityBlock(token, blk.id);
                      flash("Removed availability block.");
                      await loadAllData(token);
                    }}
                    className="rounded-xl p-2 text-rose-600 hover:bg-rose-50"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* LOCATIONS TAB */}
        {activeTab === "locations" && (
          <div className="grid gap-6 lg:grid-cols-12">
            <form
              onSubmit={handleCreateLocation}
              className="lg:col-span-5 rounded-3xl border border-navy-900/10 bg-white p-6 space-y-4 h-fit"
            >
              <h2 className="font-serif text-xl font-semibold text-navy-900">
                Add Operating Area
              </h2>
              <input
                required
                placeholder="Area Name (e.g. Ezulwini Valley)"
                value={newLocName}
                onChange={(e) => setNewLocName(e.target.value)}
                className="w-full rounded-xl border border-navy-900/15 px-3.5 py-2.5 text-sm"
              />
              <input
                placeholder="Region (e.g. Hhohho Corridor)"
                value={newLocRegion}
                onChange={(e) => setNewLocRegion(e.target.value)}
                className="w-full rounded-xl border border-navy-900/15 px-3.5 py-2.5 text-sm"
              />
              <input
                placeholder="Short Tagline"
                value={newLocTagline}
                onChange={(e) => setNewLocTagline(e.target.value)}
                className="w-full rounded-xl border border-navy-900/15 px-3.5 py-2.5 text-sm"
              />
              <button
                type="submit"
                className="w-full rounded-xl bg-navy-900 py-3 text-xs font-semibold uppercase tracking-wider text-gold-300"
              >
                Create Location
              </button>
            </form>

            <div className="lg:col-span-7 space-y-3">
              {locations.map((loc) => (
                <div
                  key={loc.id}
                  className="rounded-2xl border border-navy-900/10 bg-white p-5 flex items-center justify-between"
                >
                  <div>
                    <p className="font-serif text-xl font-semibold text-navy-900">{loc.name}</p>
                    <p className="text-xs text-navy-500">
                      {loc.region} · {loc.property_count} active suite(s)
                    </p>
                  </div>
                  <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-800">
                    {loc.is_active ? "Active" : "Inactive"}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* WHATSAPP & IDENTITY TAB */}
        {activeTab === "whatsapp" && token && <WhatsAppAdminPanel token={token} />}

        {activeTab === "rentals" && token && <RentalsAdminPanel token={token} />}

        {/* CUSTOMERS TAB */}
        {activeTab === "customers" && (
          <div className="rounded-3xl border border-navy-900/10 bg-white overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-alabaster-100 text-xs uppercase tracking-wider text-navy-600">
                  <tr>
                    <th className="px-6 py-4">Guest Name</th>
                    <th className="px-6 py-4">Email</th>
                    <th className="px-6 py-4">Phone</th>
                    <th className="px-6 py-4">Bookings</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-navy-900/10">
                  {customers.map((c) => (
                    <tr key={c.id} className="hover:bg-alabaster-50">
                      <td className="px-6 py-4 font-semibold text-navy-900">{c.full_name}</td>
                      <td className="px-6 py-4 text-navy-700">{c.email}</td>
                      <td className="px-6 py-4 font-mono text-xs text-navy-700">{c.phone}</td>
                      <td className="px-6 py-4 font-semibold">{c.bookings_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
