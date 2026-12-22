import type {
  AdminOverview,
  AvailabilityBlock,
  BookingAdmin,
  BookingCreatePayload,
  BookingPublic,
  CustomerAuthResponse,
  CustomerProfile,
  CustomerRecord,
  CustomerRegisterResponse,
  IdentityRegistrationAdmin,
  IdentityRegistrationPublic,
  LandlordDashboardData,
  LandlordIncident,
  LandlordProfile,
  LandlordProfileResponse,
  LandlordSettlement,
  Location,
  PaymentAdmin,
  PaymentInitiateResponse,
  PaymentStatusResponse,
  Property,
  PropertyAvailabilityResponse,
  RentalAdminOverview,
  RentalAdminProperty,
  RentalAdminTransaction,
  RentalApplication,
  RentalAuditLogEntry,
  RentalDispute,
  RentalFee,
  RentalFeeQuote,
  RentalFeeRule,
  RentalLandlordProperty,
  RentalLedgerAdjustment,
  RentalPaymentInitiateResponse,
  RentalPaymentStatusResponse,
  RentalPenaltyRule,
  RentalPropertyPublic,
  RentalRefund,
  RentalRevenueReport,
  RentalSettlementLedger,
  RentalViewingRequest,
  SupportEscalationAdmin,
  WhatsAppConversationAdmin,
  WhatsAppMessageAdmin,
  WhatsAppStats,
} from "@/types/roomza";

const configuredApiBase = process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "");
const defaultApiBase =
  process.env.NODE_ENV === "production"
    ? "https://roomza-api.145.241.187.64.sslip.io/api"
    : "http://127.0.0.1:8000/api";

export const API_BASE = configuredApiBase || defaultApiBase;

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(message: string, status: number, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(
  path: string,
  options: RequestInit & { token?: string } = {}
): Promise<T> {
  const { token, headers, ...rest } = options;
  const isFormData = typeof FormData !== "undefined" && rest.body instanceof FormData;
  const mergedHeaders: Record<string, string> = {
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...(headers as Record<string, string> | undefined),
  };
  if (token) {
    mergedHeaders.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: mergedHeaders,
    cache: "no-store",
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg =
      data?.detail ||
      (typeof data === "object"
        ? Object.values(data).flat().join(" ")
        : "Unexpected API error");
    throw new ApiError(msg || `Request failed (${res.status})`, res.status, data?.code);
  }
  return data as T;
}

export const roomzaApi = {
  // Public
  getLocations: () => request<Location[]>("/locations/"),
  getProperties: (params?: {
    location?: string;
    featured?: boolean;
    booking_type?: string;
    search?: string;
  }) => {
    const sp = new URLSearchParams();
    if (params?.location && params.location !== "all") sp.set("location", params.location);
    if (params?.featured) sp.set("featured", "true");
    if (params?.booking_type) sp.set("booking_type", params.booking_type);
    if (params?.search) sp.set("search", params.search);
    const q = sp.toString();
    return request<Property[]>(`/properties/${q ? `?${q}` : ""}`);
  },
  getProperty: (slug: string) => request<Property>(`/properties/${slug}/`),
  getAvailability: (slug: string, date: string, month?: string) => {
    const sp = new URLSearchParams({ date });
    if (month) sp.set("month", month);
    return request<PropertyAvailabilityResponse>(
      `/properties/${slug}/availability/?${sp.toString()}`
    );
  },
  createBooking: (payload: BookingCreatePayload, token: string) =>
    request<BookingPublic>("/bookings/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  lookupBooking: (params: { token?: string; reference?: string }, authToken: string) => {
    const sp = new URLSearchParams();
    if (params.token) sp.set("token", params.token);
    if (params.reference) sp.set("reference", params.reference);
    return request<BookingPublic>(`/bookings/lookup/?${sp.toString()}`, { token: authToken });
  },

  // MTN MoMo Payments (authenticated customer checkout)
  initiateMomoPayment: (
    payload: {
      access_token?: string;
      booking_token?: string;
      booking_reference?: string;
      phone: string;
      idempotency_key?: string;
    },
    token: string
  ) =>
    request<PaymentInitiateResponse>("/payments/momo/initiate/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getPaymentStatus: (
    params: {
      payment_reference?: string;
      access_token?: string;
      booking_reference?: string;
    },
    token: string
  ) => {
    const sp = new URLSearchParams();
    if (params.payment_reference) sp.set("payment_reference", params.payment_reference);
    if (params.access_token) sp.set("access_token", params.access_token);
    if (params.booking_reference) sp.set("booking_reference", params.booking_reference);
    return request<PaymentStatusResponse>(`/payments/momo/status/?${sp.toString()}`, { token });
  },

  // Customer Auth
  customerRegister: (formData: FormData) =>
    request<CustomerRegisterResponse>("/auth/customer/register/", {
      method: "POST",
      body: formData,
    }),
  customerLogin: (identifier: string, password: string) =>
    request<CustomerAuthResponse>("/auth/customer/login/", {
      method: "POST",
      body: JSON.stringify({ identifier, password }),
    }),
  customerRequestEmailCode: (email: string) =>
    request<{ detail: string; expires_in_minutes: number }>("/auth/customer/email/request-code/", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  customerVerifyEmailCode: (email: string, code: string) =>
    request<CustomerAuthResponse>("/auth/customer/email/verify-code/", {
      method: "POST",
      body: JSON.stringify({ email, code }),
    }),
  customerMe: (token: string) => request<CustomerProfile>("/auth/customer/me/", { token }),
  refreshToken: (refresh: string) =>
    request<{ access: string }>("/auth/refresh/", {
      method: "POST",
      body: JSON.stringify({ refresh }),
    }),

  // Admin Auth
  adminLogin: (username: string, password: string) =>
    request<{
      access: string;
      refresh: string;
      user: { id: number; username: string; email: string; full_name: string };
    }>("/auth/login/", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  adminMe: (token: string) =>
    request<{ id: number; username: string; email: string; full_name: string }>(
      "/auth/me/",
      { token }
    ),

  // Admin Resources
  getAdminOverview: (token: string) =>
    request<AdminOverview>("/admin/overview/", { token }),
  getAdminProperties: (token: string) =>
    request<Property[]>("/admin/properties/", { token }),
  createAdminProperty: (token: string, payload: Record<string, unknown>) =>
    request<Property>("/admin/properties/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  updateAdminProperty: (token: string, id: number, payload: Record<string, unknown>) =>
    request<Property>(`/admin/properties/${id}/`, {
      method: "PATCH",
      token,
      body: JSON.stringify(payload),
    }),
  deleteAdminProperty: (token: string, id: number) =>
    request<void>(`/admin/properties/${id}/`, { method: "DELETE", token }),
  uploadPropertyImage: (token: string, id: number, formData: FormData) =>
    request<{ id: number; url: string }>(`/admin/properties/${id}/upload-image/`, {
      method: "POST",
      token,
      body: formData,
    }),
  deletePropertyImage: (token: string, propertyId: number, imageId: number) =>
    request<void>(`/admin/properties/${propertyId}/images/${imageId}/`, {
      method: "DELETE",
      token,
    }),

  getAdminLocations: (token: string) =>
    request<Location[]>("/admin/locations/", { token }),
  createAdminLocation: (token: string, payload: Partial<Location>) =>
    request<Location>("/admin/locations/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  updateAdminLocation: (token: string, id: number, payload: Partial<Location>) =>
    request<Location>(`/admin/locations/${id}/`, {
      method: "PATCH",
      token,
      body: JSON.stringify(payload),
    }),
  deleteAdminLocation: (token: string, id: number) =>
    request<void>(`/admin/locations/${id}/`, { method: "DELETE", token }),

  getAdminBookings: (token: string, status?: string, search?: string) => {
    const sp = new URLSearchParams();
    if (status && status !== "ALL") sp.set("status", status);
    if (search) sp.set("search", search);
    const q = sp.toString();
    return request<BookingAdmin[]>(`/admin/bookings/${q ? `?${q}` : ""}`, { token });
  },
  updateAdminBooking: (token: string, id: number, payload: Record<string, unknown>) =>
    request<BookingAdmin>(`/admin/bookings/${id}/`, {
      method: "PATCH",
      token,
      body: JSON.stringify(payload),
    }),
  confirmAdminBooking: (
    token: string,
    id: number,
    payload: { access_password?: string; access_instructions?: string; payment_status?: string }
  ) =>
    request<BookingAdmin>(`/admin/bookings/${id}/confirm/`, {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  cancelAdminBooking: (token: string, id: number) =>
    request<BookingAdmin>(`/admin/bookings/${id}/cancel/`, {
      method: "POST",
      token,
    }),
  generateBookingPin: (token: string, id: number) =>
    request<BookingAdmin>(`/admin/bookings/${id}/generate-pin/`, {
      method: "POST",
      token,
    }),

  getAvailabilityBlocks: (token: string) =>
    request<AvailabilityBlock[]>("/admin/availability-blocks/", { token }),
  createAvailabilityBlock: (
    token: string,
    payload: { property: number; start_datetime: string; end_datetime: string; reason: string }
  ) =>
    request<AvailabilityBlock>("/admin/availability-blocks/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  deleteAvailabilityBlock: (token: string, id: number) =>
    request<void>(`/admin/availability-blocks/${id}/`, { method: "DELETE", token }),

  getAdminCustomers: (token: string) =>
    request<CustomerRecord[]>("/admin/customers/", { token }),

  // Admin MTN MoMo Payments
  getAdminPayments: (token: string, params?: { status?: string; search?: string; flagged?: boolean }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.search) sp.set("search", params.search);
    if (params?.flagged) sp.set("flagged", "true");
    const q = sp.toString();
    return request<PaymentAdmin[]>(`/admin/payments/${q ? `?${q}` : ""}`, { token });
  },
  refreshAdminPayment: (token: string, id: number) =>
    request<PaymentAdmin>(`/admin/payments/${id}/refresh/`, {
      method: "POST",
      token,
      body: JSON.stringify({}),
    }),
  refundAdminPayment: (token: string, id: number, reason: string) =>
    request<PaymentAdmin>(`/admin/payments/${id}/refund/`, {
      method: "POST",
      token,
      body: JSON.stringify({ reason }),
    }),

  // WhatsApp browser registration / identity verification (public secure link)
  getIdentityRegistration: (token: string) =>
    request<IdentityRegistrationPublic>(`/identity/registration/${encodeURIComponent(token)}/`),
  submitIdentityRegistration: (token: string, formData: FormData) =>
    request<IdentityRegistrationPublic>(`/identity/registration/${encodeURIComponent(token)}/submit/`, {
      method: "POST",
      body: formData,
    }),
  loginIdentityRegistration: (token: string, identifier: string, password: string) =>
    request<IdentityRegistrationPublic>(`/identity/registration/${encodeURIComponent(token)}/login/`, {
      method: "POST",
      body: JSON.stringify({ identifier, password }),
    }),

  // Admin WhatsApp conversations, escalations and identity review
  getWhatsAppStats: (token: string) =>
    request<WhatsAppStats>("/admin/whatsapp/stats/", { token }),
  getWhatsAppConversations: (
    token: string,
    params?: { search?: string; human_takeover?: "true" | "false" }
  ) => {
    const sp = new URLSearchParams();
    if (params?.search) sp.set("search", params.search);
    if (params?.human_takeover) sp.set("human_takeover", params.human_takeover);
    const q = sp.toString();
    return request<WhatsAppConversationAdmin[]>(`/admin/whatsapp/conversations/${q ? `?${q}` : ""}`, { token });
  },
  getWhatsAppMessages: (token: string, conversationId: number) =>
    request<WhatsAppMessageAdmin[]>(`/admin/whatsapp/conversations/${conversationId}/messages/`, { token }),
  takeoverWhatsAppConversation: (token: string, conversationId: number) =>
    request<WhatsAppConversationAdmin>(`/admin/whatsapp/conversations/${conversationId}/takeover/`, {
      method: "POST",
      token,
      body: JSON.stringify({}),
    }),
  releaseWhatsAppConversation: (token: string, conversationId: number) =>
    request<WhatsAppConversationAdmin>(`/admin/whatsapp/conversations/${conversationId}/release/`, {
      method: "POST",
      token,
      body: JSON.stringify({}),
    }),
  replyWhatsAppConversation: (token: string, conversationId: number, body: string) =>
    request<WhatsAppMessageAdmin>(`/admin/whatsapp/conversations/${conversationId}/reply/`, {
      method: "POST",
      token,
      body: JSON.stringify({ body }),
    }),
  getWhatsAppEscalations: (
    token: string,
    params?: { status?: string; search?: string }
  ) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.search) sp.set("search", params.search);
    const q = sp.toString();
    return request<SupportEscalationAdmin[]>(`/admin/whatsapp/escalations/${q ? `?${q}` : ""}`, { token });
  },
  assignWhatsAppEscalation: (token: string, id: number) =>
    request<SupportEscalationAdmin>(`/admin/whatsapp/escalations/${id}/assign/`, {
      method: "POST",
      token,
      body: JSON.stringify({}),
    }),
  resolveWhatsAppEscalation: (token: string, id: number, note: string) =>
    request<SupportEscalationAdmin>(`/admin/whatsapp/escalations/${id}/resolve/`, {
      method: "POST",
      token,
      body: JSON.stringify({ note }),
    }),
  getIdentityRegistrations: (
    token: string,
    params?: { status?: string; search?: string }
  ) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.search) sp.set("search", params.search);
    const q = sp.toString();
    return request<IdentityRegistrationAdmin[]>(`/admin/identity/registrations/${q ? `?${q}` : ""}`, { token });
  },
  reviewIdentityRegistration: (
    token: string,
    id: number,
    decision: "VERIFIED" | "FAILED",
    note: string
  ) =>
    request<IdentityRegistrationAdmin>(`/admin/identity/registrations/${id}/review/`, {
      method: "POST",
      token,
      body: JSON.stringify({ decision, note }),
    }),
  getIdentityDocumentBlob: async (
    token: string,
    id: number,
    kind: "id_document" | "selfie"
  ): Promise<Blob> => {
    const res = await fetch(`${API_BASE}/admin/identity/registrations/${id}/documents/?kind=${kind}`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new ApiError(data?.detail || "Could not open the private document.", res.status);
    }
    return res.blob();
  },

  // Rentals - public marketplace
  getRentalProperties: (params?: {
    location?: string;
    property_type?: string;
    furnished?: string;
    min_bedrooms?: number;
    min_bathrooms?: number;
    min_rent?: number;
    max_rent?: number;
    budget?: number;
    search?: string;
    featured?: boolean;
    availability_status?: string;
  }) => {
    const sp = new URLSearchParams();
    if (params?.location && params.location !== "all") sp.set("location", params.location);
    if (params?.property_type && params.property_type !== "ALL") sp.set("property_type", params.property_type);
    if (params?.furnished && params.furnished !== "ALL") sp.set("furnished", params.furnished);
    if (params?.min_bedrooms !== undefined) sp.set("min_bedrooms", String(params.min_bedrooms));
    if (params?.min_bathrooms !== undefined) sp.set("min_bathrooms", String(params.min_bathrooms));
    if (params?.min_rent !== undefined) sp.set("min_rent", String(params.min_rent));
    if (params?.max_rent !== undefined) sp.set("max_rent", String(params.max_rent));
    if (params?.budget !== undefined) sp.set("max_rent", String(params.budget));
    if (params?.availability_status) sp.set("availability_status", params.availability_status);
    if (params?.featured) sp.set("featured", "true");
    if (params?.search) sp.set("search", params.search);
    const q = sp.toString();
    return request<RentalPropertyPublic[]>(`/rentals/properties/${q ? `?${q}` : ""}`);
  },
  getRentalProperty: (slug: string) =>
    request<RentalPropertyPublic>(`/rentals/properties/${encodeURIComponent(slug)}/`),
  getRentalFeeQuote: (slug: string, feeTypes?: string[]) => {
    const sp = new URLSearchParams();
    if (feeTypes?.length) sp.set("fee_types", feeTypes.join(","));
    const q = sp.toString();
    return request<{
      property_slug: string;
      property_title: string;
      monthly_rent: string;
      currency: string;
      fees: RentalFeeQuote[];
      note: string;
    }>(`/rentals/properties/${encodeURIComponent(slug)}/fee-quote/${q ? `?${q}` : ""}`);
  },

  // Rentals - tenant viewing/application/payment/dispute
  createRentalViewingRequest: (
    slug: string,
    payload: { preferred_datetime: string; note?: string },
    token: string
  ) =>
    request<RentalViewingRequest>(`/rentals/properties/${encodeURIComponent(slug)}/viewing-requests/`, {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getMyRentalViewings: (token: string, status?: string) => {
    const q = status && status !== "ALL" ? `?status=${encodeURIComponent(status)}` : "";
    return request<RentalViewingRequest[]>(`/rentals/viewing-requests/${q}`, { token });
  },
  getRentalViewing: (reference: string, token: string) =>
    request<RentalViewingRequest>(`/rentals/viewing-requests/${encodeURIComponent(reference)}/`, { token }),
  cancelRentalViewing: (reference: string, token: string, reason = "") =>
    request<RentalViewingRequest>(`/rentals/viewing-requests/${encodeURIComponent(reference)}/cancel/`, {
      method: "POST",
      token,
      body: JSON.stringify({ reason }),
    }),
  submitRentalFeedback: (
    reference: string,
    token: string,
    feedback: "INTERESTED" | "NOT_INTERESTED" | "MORE_INFO",
    note = ""
  ) =>
    request<RentalViewingRequest>(`/rentals/viewing-requests/${encodeURIComponent(reference)}/feedback/`, {
      method: "POST",
      token,
      body: JSON.stringify({ feedback, note }),
    }),
  createRentalApplication: (
    payload: { viewing_reference: string; message?: string; move_in_date?: string | null },
    token: string
  ) =>
    request<RentalApplication>("/rentals/applications/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getMyRentalApplications: (token: string) =>
    request<RentalApplication[]>("/rentals/applications/mine/", { token }),
  getRentalApplication: (id: number, token: string) =>
    request<RentalApplication>(`/rentals/applications/${id}/`, { token }),
  confirmRentalApplicationCompletion: (id: number, token: string, note = "") =>
    request<RentalApplication>(`/rentals/applications/${id}/confirm-completion/`, {
      method: "POST",
      token,
      body: JSON.stringify({ note }),
    }),
  cancelRentalApplication: (id: number, token: string, reason = "") =>
    request<RentalApplication>(`/rentals/applications/${id}/cancel/`, {
      method: "POST",
      token,
      body: JSON.stringify({ reason }),
    }),
  initiateRentalMomoPayment: (
    payload: { fee_id: number; phone: string; idempotency_key?: string },
    token: string
  ) =>
    request<RentalPaymentInitiateResponse>("/rentals/payments/momo/initiate/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getRentalPaymentStatus: (
    params: { payment_reference?: string; fee_id?: number },
    token: string
  ) => {
    const sp = new URLSearchParams();
    if (params.payment_reference) sp.set("payment_reference", params.payment_reference);
    if (params.fee_id !== undefined) sp.set("fee_id", String(params.fee_id));
    return request<RentalPaymentStatusResponse>(`/rentals/payments/momo/status/?${sp.toString()}`, { token });
  },
  createRentalRefundRequest: (payload: { fee_id: number; reason: string }, token: string) =>
    request<RentalRefund>("/rentals/refunds/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getMyRentalRefunds: (token: string) => request<RentalRefund[]>("/rentals/refunds/mine/", { token }),
  getMyRentalDisputes: (token: string) => request<RentalDispute[]>("/rentals/disputes/", { token }),
  createRentalDispute: (
    payload: {
      category: string;
      description: string;
      rental_property_id?: number;
      viewing_request_id?: number;
      rental_application_id?: number;
    },
    token: string
  ) =>
    request<RentalDispute>("/rentals/disputes/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),

  // Rentals - landlord
  getLandlordProfile: (token: string) => request<LandlordProfileResponse>("/rentals/landlord/profile/", { token }),
  registerLandlord: (
    payload: {
      business_name?: string;
      contact_phone?: string;
      preferred_contact?: string;
      terms_accepted: boolean;
      terms_version?: string;
    },
    token: string
  ) =>
    request<LandlordProfile>("/rentals/landlord/profile/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getLandlordDashboard: (token: string) =>
    request<LandlordDashboardData>("/rentals/landlord/dashboard/", { token }),
  getLandlordProperties: (token: string) =>
    request<RentalLandlordProperty[]>("/rentals/landlord/properties/", { token }),
  createLandlordProperty: (payload: Record<string, unknown>, token: string) =>
    request<RentalLandlordProperty>("/rentals/landlord/properties/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  updateLandlordProperty: (id: number, payload: Record<string, unknown>, token: string) =>
    request<RentalLandlordProperty>(`/rentals/landlord/properties/${id}/`, {
      method: "PATCH",
      token,
      body: JSON.stringify(payload),
    }),
  archiveLandlordProperty: (id: number, token: string) =>
    request<void>(`/rentals/landlord/properties/${id}/`, { method: "DELETE", token }),
  submitLandlordProperty: (id: number, token: string) =>
    request<RentalLandlordProperty>(`/rentals/landlord/properties/${id}/submit/`, {
      method: "POST",
      token,
      body: JSON.stringify({}),
    }),
  updateLandlordPropertyAvailability: (id: number, availability_status: string, token: string) =>
    request<RentalLandlordProperty>(`/rentals/landlord/properties/${id}/availability/`, {
      method: "POST",
      token,
      body: JSON.stringify({ availability_status }),
    }),
  reportLandlordPropertyUnavailable: (id: number, note: string, viewingReference: string, token: string) =>
    request<{ detail: string; incident_id: number; incident_type: string }>(
      `/rentals/landlord/properties/${id}/report-unavailable/`,
      {
        method: "POST",
        token,
        body: JSON.stringify({ note, viewing_reference: viewingReference }),
      }
    ),
  uploadLandlordPropertyPhotos: (id: number, formData: FormData, token: string) =>
    request<{ property: RentalLandlordProperty; uploaded: import("@/types/roomza").RentalPropertyPhoto[] }>(
      `/rentals/landlord/properties/${id}/photos/`,
      { method: "POST", token, body: formData }
    ),
  deleteLandlordPropertyPhoto: (id: number, photoId: number, token: string) =>
    request<void>(`/rentals/landlord/properties/${id}/photos/${photoId}/`, { method: "DELETE", token }),
  getLandlordFees: (token: string, status?: string) => {
    const q = status && status !== "ALL" ? `?status=${encodeURIComponent(status)}` : "";
    return request<RentalFee[]>(`/rentals/landlord/fees/${q}`, { token });
  },
  getLandlordRefunds: (token: string) => request<RentalRefund[]>("/rentals/landlord/refunds/", { token }),
  getLandlordViewings: (token: string, status?: string) => {
    const q = status && status !== "ALL" ? `?status=${encodeURIComponent(status)}` : "";
    return request<RentalViewingRequest[]>(`/rentals/landlord/viewings/${q}`, { token });
  },
  respondLandlordViewing: (reference: string, response: "AVAILABLE" | "UNAVAILABLE" | "CONTACT_ME", token: string, note = "") =>
    request<{ outcome: string; viewing_request: RentalViewingRequest; detail?: string }>(
      `/rentals/landlord/viewings/${encodeURIComponent(reference)}/respond/`,
      { method: "POST", token, body: JSON.stringify({ response, note }) }
    ),
  getLandlordApplications: (token: string) =>
    request<RentalApplication[]>("/rentals/landlord/applications/", { token }),
  confirmLandlordApplicationCompletion: (id: number, token: string, note = "") =>
    request<RentalApplication>(`/rentals/landlord/applications/${id}/confirm-completion/`, {
      method: "POST",
      token,
      body: JSON.stringify({ note }),
    }),
  cancelLandlordApplication: (id: number, token: string, reason = "") =>
    request<RentalApplication>(`/rentals/landlord/applications/${id}/cancel/`, {
      method: "POST",
      token,
      body: JSON.stringify({ reason }),
    }),
  getLandlordSettlements: (token: string) =>
    request<LandlordSettlement[]>("/rentals/landlord/settlements/", { token }),
  getLandlordLedgers: (token: string) =>
    request<RentalSettlementLedger[]>("/rentals/landlord/ledgers/", { token }),

  // Rentals - admin
  getAdminRentalOverview: (token: string) =>
    request<RentalAdminOverview>("/admin/rentals/overview/", { token }),
  getAdminRentalProperties: (token: string, params?: { moderation_status?: string; availability_status?: string; search?: string; landlord?: number }) => {
    const sp = new URLSearchParams();
    if (params?.moderation_status && params.moderation_status !== "ALL") sp.set("moderation_status", params.moderation_status);
    if (params?.availability_status && params.availability_status !== "ALL") sp.set("availability_status", params.availability_status);
    if (params?.search) sp.set("search", params.search);
    if (params?.landlord) sp.set("landlord", String(params.landlord));
    const q = sp.toString();
    return request<RentalAdminProperty[]>(`/admin/rentals/properties/${q ? `?${q}` : ""}`, { token });
  },
  getAdminRentalProperty: (id: number, token: string) =>
    request<RentalAdminProperty>(`/admin/rentals/properties/${id}/`, { token }),
  updateAdminRentalProperty: (id: number, payload: Record<string, unknown>, token: string) =>
    request<RentalAdminProperty>(`/admin/rentals/properties/${id}/`, {
      method: "PATCH",
      token,
      body: JSON.stringify(payload),
    }),
  approveAdminRentalProperty: (id: number, token: string, payload?: { note?: string; featured?: boolean }) =>
    request<{ property: RentalAdminProperty }>(`/admin/rentals/properties/${id}/approve/`, {
      method: "POST",
      token,
      body: JSON.stringify(payload || {}),
    }),
  requestAdminRentalEvidence: (id: number, token: string, note: string) =>
    request<RentalAdminProperty>(`/admin/rentals/properties/${id}/request-evidence/`, {
      method: "POST",
      token,
      body: JSON.stringify({ note }),
    }),
  rejectAdminRentalProperty: (id: number, reason: string, token: string) =>
    request<RentalAdminProperty>(`/admin/rentals/properties/${id}/reject/`, {
      method: "POST",
      token,
      body: JSON.stringify({ reason }),
    }),
  getAdminRentalLandlords: (token: string, params?: { status?: string; search?: string }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.search) sp.set("search", params.search);
    const q = sp.toString();
    return request<LandlordProfile[]>(`/admin/rentals/landlords/${q ? `?${q}` : ""}`, { token });
  },
  getAdminRentalLandlord: (id: number, token: string) =>
    request<{ landlord: LandlordProfile; incidents: LandlordIncident[]; settlements: LandlordSettlement[] }>(
      `/admin/rentals/landlords/${id}/`,
      { token }
    ),
  verifyAdminRentalLandlord: (id: number, token: string, note = "") =>
    request<LandlordProfile>(`/admin/rentals/landlords/${id}/verify/`, {
      method: "POST",
      token,
      body: JSON.stringify({ note }),
    }),
  suspendAdminRentalLandlord: (id: number, reason: string, token: string) =>
    request<LandlordProfile>(`/admin/rentals/landlords/${id}/suspend/`, {
      method: "POST",
      token,
      body: JSON.stringify({ reason }),
    }),
  reinstateAdminRentalLandlord: (id: number, token: string, note = "") =>
    request<LandlordProfile>(`/admin/rentals/landlords/${id}/reinstate/`, {
      method: "POST",
      token,
      body: JSON.stringify({ note }),
    }),
  getAdminRentalViewings: (token: string, params?: { status?: string; landlord?: number; search?: string }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.landlord) sp.set("landlord", String(params.landlord));
    if (params?.search) sp.set("search", params.search);
    const q = sp.toString();
    return request<RentalViewingRequest[]>(`/admin/rentals/viewings/${q ? `?${q}` : ""}`, { token });
  },
  expireAdminRentalViewings: (token: string) =>
    request<{ expired: number }>("/admin/rentals/viewings/expire-overdue/", {
      method: "POST",
      token,
      body: JSON.stringify({}),
    }),
  getAdminRentalFeeRules: (token: string) =>
    request<RentalFeeRule[]>("/admin/rentals/fee-rules/", { token }),
  createAdminRentalFeeRule: (payload: Record<string, unknown>, token: string) =>
    request<RentalFeeRule>("/admin/rentals/fee-rules/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  updateAdminRentalFeeRule: (id: number, payload: Record<string, unknown>, token: string) =>
    request<RentalFeeRule>(`/admin/rentals/fee-rules/${id}/`, {
      method: "PATCH",
      token,
      body: JSON.stringify(payload),
    }),
  deleteAdminRentalFeeRule: (id: number, token: string) =>
    request<void>(`/admin/rentals/fee-rules/${id}/`, { method: "DELETE", token }),
  getAdminRentalPenaltyRules: (token: string) =>
    request<RentalPenaltyRule[]>("/admin/rentals/penalty-rules/", { token }),
  createAdminRentalPenaltyRule: (payload: Record<string, unknown>, token: string) =>
    request<RentalPenaltyRule>("/admin/rentals/penalty-rules/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getAdminRentalFees: (token: string, params?: { status?: string; fee_type?: string; payable_by?: string; outstanding?: boolean }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.fee_type && params.fee_type !== "ALL") sp.set("fee_type", params.fee_type);
    if (params?.payable_by && params.payable_by !== "ALL") sp.set("payable_by", params.payable_by);
    if (params?.outstanding) sp.set("outstanding", "true");
    const q = sp.toString();
    return request<RentalFee[]>(`/admin/rentals/fees/${q ? `?${q}` : ""}`, { token });
  },
  waiveAdminRentalFee: (id: number, token: string, note = "") =>
    request<RentalFee>(`/admin/rentals/fees/${id}/waive/`, {
      method: "POST",
      token,
      body: JSON.stringify({ note }),
    }),
  getAdminRentalTransactions: (token: string, params?: { status?: string; purpose?: string; flagged?: boolean }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.purpose && params.purpose !== "ALL") sp.set("purpose", params.purpose);
    if (params?.flagged) sp.set("flagged", "true");
    const q = sp.toString();
    return request<RentalAdminTransaction[]>(`/admin/rentals/transactions/${q ? `?${q}` : ""}`, { token });
  },
  refreshAdminRentalTransaction: (id: number, token: string) =>
    request<RentalAdminTransaction>(`/admin/rentals/transactions/${id}/refresh/`, {
      method: "POST",
      token,
      body: JSON.stringify({}),
    }),
  getAdminRentalRefunds: (token: string, status?: string) => {
    const q = status && status !== "ALL" ? `?status=${encodeURIComponent(status)}` : "";
    return request<RentalRefund[]>(`/admin/rentals/refunds/${q}`, { token });
  },
  decideAdminRentalRefund: (
    id: number,
    payload: { decision: "APPROVE" | "REJECT"; approved_amount?: string | number; note?: string },
    token: string
  ) =>
    request<RentalRefund>(`/admin/rentals/refunds/${id}/decide/`, {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  completeAdminRentalRefund: (
    id: number,
    payload: { manual_reference?: string; provider_reference?: string; note?: string },
    token: string
  ) =>
    request<RentalRefund>(`/admin/rentals/refunds/${id}/complete/`, {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getAdminRentalLedgers: (token: string, params?: { status?: string; landlord_id?: number }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.landlord_id) sp.set("landlord", String(params.landlord_id));
    const q = sp.toString();
    return request<RentalSettlementLedger[]>(`/admin/rentals/ledgers/${q ? `?${q}` : ""}`, { token });
  },
  createAdminRentalLedgerAdjustment: (
    ledgerId: number,
    payload: { direction: "DECREASE" | "INCREASE"; kind: string; amount: string; reason: string; reference?: string },
    token: string
  ) =>
    request<{ adjustment: RentalLedgerAdjustment; ledger: RentalSettlementLedger }>(
      `/admin/rentals/ledgers/${ledgerId}/adjustments/`,
      { method: "POST", token, body: JSON.stringify(payload) }
    ),
  getAdminRentalSettlements: (token: string, status?: string) => {
    const q = status && status !== "ALL" ? `?status=${encodeURIComponent(status)}` : "";
    return request<LandlordSettlement[]>(`/admin/rentals/settlements/${q}`, { token });
  },
  createAdminRentalSettlement: (payload: Record<string, unknown>, token: string) =>
    request<LandlordSettlement>("/admin/rentals/settlements/", {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  updateAdminRentalSettlementStatus: (
    id: number,
    payload: { status: string; manual_reference?: string; note?: string },
    token: string
  ) =>
    request<LandlordSettlement>(`/admin/rentals/settlements/${id}/status/`, {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getAdminRentalIncidents: (token: string, params?: { status?: string; incident_type?: string }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.incident_type && params.incident_type !== "ALL") sp.set("incident_type", params.incident_type);
    const q = sp.toString();
    return request<LandlordIncident[]>(`/admin/rentals/incidents/${q ? `?${q}` : ""}`, { token });
  },
  reviewAdminRentalIncident: (
    id: number,
    payload: {
      decision: "UPHOLD" | "DISMISS";
      rule_id?: number | null;
      penalty_amount?: string | number;
      note?: string;
      contract_confirmation?: boolean;
    },
    token: string
  ) =>
    request<LandlordIncident>(`/admin/rentals/incidents/${id}/review/`, {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getAdminRentalDisputes: (token: string, params?: { status?: string; category?: string }) => {
    const sp = new URLSearchParams();
    if (params?.status && params.status !== "ALL") sp.set("status", params.status);
    if (params?.category && params.category !== "ALL") sp.set("category", params.category);
    const q = sp.toString();
    return request<RentalDispute[]>(`/admin/rentals/disputes/${q ? `?${q}` : ""}`, { token });
  },
  resolveAdminRentalDispute: (
    id: number,
    payload: { decision: "RESOLVE" | "REJECT"; note: string; refund_id?: number | null; incident_id?: number | null },
    token: string
  ) =>
    request<RentalDispute>(`/admin/rentals/disputes/${id}/resolve/`, {
      method: "POST",
      token,
      body: JSON.stringify(payload),
    }),
  getAdminRentalRevenue: (token: string) =>
    request<RentalRevenueReport>("/admin/rentals/revenue/", { token }),
  getAdminRentalAuditLogs: (token: string, params?: { action?: string; object_type?: string; limit?: number }) => {
    const sp = new URLSearchParams();
    if (params?.action) sp.set("action", params.action);
    if (params?.object_type) sp.set("object_type", params.object_type);
    if (params?.limit) sp.set("limit", String(params.limit));
    const q = sp.toString();
    return request<RentalAuditLogEntry[]>(`/admin/rentals/audit-logs/${q ? `?${q}` : ""}`, { token });
  },
};
