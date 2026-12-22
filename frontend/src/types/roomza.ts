export interface Location {
  id: number;
  name: string;
  slug: string;
  region: string;
  tagline: string;
  description: string;
  highlights: string[];
  latitude: string | null;
  longitude: string | null;
  is_active: boolean;
  display_order: number;
  property_count: number;
}

export interface PropertyImage {
  id: number;
  url: string;
  external_url: string;
  caption: string;
  is_primary: boolean;
  sort_order: number;
}

export interface Property {
  id: number;
  title: string;
  slug: string;
  tagline: string;
  description: string;
  address_hint: string;
  location: Location;
  location_detail?: Location;
  hourly_rate: string;
  overnight_rate: string;
  allows_hourly: boolean;
  allows_overnight: boolean;
  min_hours: number;
  max_hours: number;
  max_guests: number;
  bedrooms: number;
  bathrooms: number;
  area_sqm: number;
  amenities: string[];
  featured: boolean;
  is_active: boolean;
  images: PropertyImage[];
  primary_image: string;
  available_durations: string[];
  // Admin fields
  turnaround_minutes?: number;
  smart_lock_provider?: "manual" | "smart_lock_api";
  smart_lock_device_id?: string;
  default_access_instructions?: string;
}

export interface MonthDayAvailability {
  date: string;
  day: number;
  is_past: boolean;
  overnight_available: boolean;
  available_hourly_slots: number;
  hourly_available: boolean;
  status: "available" | "partial" | "booked" | "past";
}

export interface HourlySlot {
  hour: number;
  label: string;
  end_label: string;
  start_iso: string;
  available: boolean;
  reason: string | null;
  max_consecutive_hours: number;
}

export interface PropertyAvailabilityResponse {
  property_slug: string;
  hourly_rate: string;
  overnight_rate: string;
  allows_hourly: boolean;
  allows_overnight: boolean;
  min_hours: number;
  max_hours: number;
  selected_date: string;
  month: string;
  month_days: MonthDayAvailability[];
  hourly_slots: HourlySlot[];
}

export type BookingType = "HOURLY" | "OVERNIGHT";
export type BookingStatus = "HOLD" | "PENDING" | "CONFIRMED" | "CANCELLED" | "EXPIRED" | "COMPLETED";
export type PaymentStatus = "UNPAID" | "PENDING" | "PAID" | "FAILED" | "REFUNDED";

export type PaymentTransactionStatus =
  | "INITIATED"
  | "PENDING"
  | "SUCCESSFUL"
  | "FAILED"
  | "EXPIRED"
  | "LATE_PAYMENT"
  | "REQUIRES_REVIEW"
  | "CANCELLED"
  | "REFUND_PENDING"
  | "REFUNDED"
  | "REFUND_FAILED";

export interface PaymentPublic {
  id: number;
  reference: string;
  booking_reference: string;
  property_title: string;
  booking_status: BookingStatus;
  booking_payment_status: PaymentStatus;
  provider: string;
  method: string;
  amount: string;
  currency: string;
  phone: string;
  status: PaymentTransactionStatus;
  status_display: string;
  momo_status: string;
  momo_reference_id: string;
  financial_transaction_id: string;
  failure_reason: string;
  flagged_for_review: boolean;
  review_reason: string;
  expires_at: string | null;
  initiated_at: string | null;
  completed_at: string | null;
  verified_at: string | null;
  refund_status: string;
  refund_reference_id: string | null;
  refund_reason: string;
  refund_requested_at: string | null;
  refund_completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaymentInitiateResponse {
  message: string;
  payment: PaymentPublic;
  booking: BookingPublic;
}

export interface PaymentStatusResponse {
  payment: PaymentPublic;
  booking: BookingPublic;
}

export interface PaymentLogEntry {
  id: number;
  level: string;
  event: string;
  message: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface PaymentAdmin extends Omit<PaymentPublic, "financial_transaction_id"> {
  booking: number;
  momo_financial_transaction_id: string;
  location_name: string;
  customer_name: string;
  customer_email: string;
  customer_phone: string;
  booking_total_price: string;
  booking_currency: string;
  booking_start_datetime: string;
  booking_end_datetime: string;
  booking_booking_type: BookingType;
  booking_duration_hours: number | null;
  booking_nights: number | null;
  external_id: string;
  idempotency_key: string | null;
  request_payload: Record<string, unknown>;
  response_payload: Record<string, unknown>;
  raw_status_payload: Record<string, unknown>;
  callback_payload: Record<string, unknown>;
  late_payment_detected_at: string | null;
  refund_payload: Record<string, unknown>;
  logs: PaymentLogEntry[];
}

export interface CustomerProfile {
  id: number;
  full_name: string;
  email: string;
  phone: string;
  whatsapp_number: string;
  identity_status: IdentityStatus;
  identity_verified: boolean;
  identity_verified_at: string | null;
  email_verified?: boolean;
  email_verified_at?: string | null;
  has_account: boolean;
  account_linked: boolean;
  can_book: boolean;
}

export interface CustomerAuthResponse {
  access: string;
  refresh: string;
  customer: CustomerProfile;
}

export interface CustomerRegisterResponse extends CustomerAuthResponse {
  registration: IdentityRegistrationPublic;
}

export interface BookingCreatePayload {
  property_slug: string;
  booking_type: BookingType;
  date: string;
  start_hour?: number;
  duration_hours?: number;
  nights?: number;
  guests_count: number;
  special_requests?: string;
}

export interface BookingPublic {
  id: number;
  reference: string;
  access_token: string;
  property: Property;
  customer_name: string;
  customer_email: string;
  customer_phone: string;
  booking_type: BookingType;
  start_datetime: string;
  end_datetime: string;
  duration_hours: number | null;
  nights: number | null;
  guests_count: number;
  unit_price: string;
  total_price: string;
  currency: string;
  status: BookingStatus;
  hold_expires_at: string | null;
  payment_status: PaymentStatus;
  special_requests: string;
  access_unlocked: boolean;
  access_password: string | null;
  access_instructions: string | null;
  created_at: string;
}

export interface CustomerRecord {
  id: number;
  full_name: string;
  email: string;
  phone: string;
  notes: string;
  has_account?: boolean;
  bookings_count: number;
  created_at: string;
}

export interface BookingAdmin {
  id: number;
  reference: string;
  access_token: string;
  property: number;
  property_title: string;
  location_name: string;
  customer: number;
  customer_detail: CustomerRecord;
  booking_type: BookingType;
  start_datetime: string;
  end_datetime: string;
  duration_hours: number | null;
  nights: number | null;
  guests_count: number;
  unit_price: string;
  total_price: string;
  currency: string;
  status: BookingStatus;
  payment_status: PaymentStatus;
  payment_reference: string;
  access_password: string;
  access_instructions: string;
  special_requests: string;
  created_at: string;
  updated_at: string;
}

export interface AvailabilityBlock {
  id: number;
  property: number;
  property_title: string;
  start_datetime: string;
  end_datetime: string;
  reason: string;
  created_at: string;
}

export type IdentityStatus = "NOT_STARTED" | "PENDING" | "VERIFIED" | "FAILED" | "MANUAL_REVIEW";

export interface IdentityRegistrationPublic {
  status: IdentityStatus;
  expired: boolean;
  expires_at: string;
  submitted: boolean;
  full_name: string;
  email: string;
  whatsapp_number_masked: string;
  provider: string;
  result_summary: Record<string, unknown>;
  consent_version: string;
  business_phone: string;
  retention_days: number;
  account_linked?: boolean;
  has_account?: boolean;
  account_exists?: boolean;
  access?: string;
  refresh?: string;
  customer?: CustomerProfile;
}

export interface IdentityRegistrationAdmin {
  id: number;
  token?: string;
  whatsapp_number: string;
  full_name: string;
  email: string;
  residential_address?: string;
  consent_at?: string | null;
  status: IdentityStatus;
  provider: string;
  provider_reference: string;
  result_summary: Record<string, unknown>;
  has_id_document: boolean;
  has_selfie: boolean;
  id_document_content_type?: string;
  selfie_content_type?: string;
  documents_purged_at: string | null;
  customer: number | null;
  customer_name: string;
  customer_identity_status?: string;
  expires_at: string;
  submitted_at: string | null;
  completed_at: string | null;
  verified_at: string | null;
  created_at: string;
  updated_at: string;
  audit_logs?: {
    id: number;
    action: string;
    message: string;
    payload: Record<string, unknown>;
    created_at: string;
  }[];
}

export interface WhatsAppStats {
  open_escalations: number;
  in_progress_escalations: number;
  human_takeover_conversations: number;
  conversations_today: number;
  failed_outbound_last_24h: number;
  whatsapp_configured: boolean;
}

export interface WhatsAppConversationAdmin {
  id: number;
  phone_number: string;
  profile_name: string;
  customer: number | null;
  customer_name: string;
  state: Record<string, unknown>;
  last_message_at: string | null;
  expires_at: string | null;
  is_expired: boolean;
  human_takeover: boolean;
  takeover_at: string | null;
  assigned_admin: number | null;
  assigned_admin_username: string;
  last_message_body: string;
  last_message_direction: "INBOUND" | "OUTBOUND" | "";
  open_escalations_count: number;
  created_at: string;
  updated_at: string;
}

export interface WhatsAppMessageAdmin {
  id: number;
  conversation: number;
  wa_message_id: string | null;
  direction: "INBOUND" | "OUTBOUND";
  message_type: string;
  body: string;
  media_id: string;
  media_mime_type: string;
  media_available: boolean;
  status: string;
  error: string;
  created_at: string;
  updated_at: string;
}

export interface SupportEscalationAdmin {
  id: number;
  conversation: number;
  conversation_phone: string;
  conversation_profile_name: string;
  customer: number | null;
  customer_name: string;
  booking_reference: string;
  reason: string;
  details: string;
  status: "OPEN" | "IN_PROGRESS" | "RESOLVED";
  assigned_admin: number | null;
  assigned_admin_username: string;
  resolution_note: string;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export type RentalModerationStatus = "DRAFT" | "PENDING" | "APPROVED" | "REJECTED" | "ARCHIVED";
export type RentalAvailabilityStatus = "AVAILABLE" | "RESERVED" | "RENTED" | "UNAVAILABLE";
export type RentalPropertyType = "HOUSE" | "APARTMENT" | "TOWNHOUSE" | "ROOM" | "COTTAGE" | "OTHER";
export type RentalFurnishedStatus = "FURNISHED" | "SEMI_FURNISHED" | "UNFURNISHED";
export type RentalFeeType = "VIEWING_RESERVATION" | "TENANT_FINDER" | "LANDLORD_LISTING";
export type RentalFeeStatus = "QUOTED" | "PAYABLE" | "PAID" | "WAIVED" | "REFUNDED" | "CANCELLED" | "FAILED";

export interface RentalPropertyPhoto {
  id: number;
  url: string;
  caption: string;
  is_primary: boolean;
  sort_order: number;
  content_type?: string;
  file_size?: number;
  has_image?: boolean;
  created_at?: string;
}

export interface RentalPropertyPublic {
  id: number;
  title: string;
  slug: string;
  description: string;
  town: string;
  neighbourhood: string;
  address_hint: string;
  location: Location;
  property_type: RentalPropertyType;
  property_type_display: string;
  monthly_rent: string;
  currency: string;
  bedrooms: number;
  bathrooms: string;
  furnished: RentalFurnishedStatus;
  furnished_display: string;
  amenities: string[];
  photos: RentalPropertyPhoto[];
  primary_image: string;
  availability_status: RentalAvailabilityStatus;
  availability_display: string;
  featured: boolean;
  landlord_business_name: string;
  landlord_verified: boolean;
  created_at: string;
  updated_at: string;
}

export interface LandlordContact {
  name: string;
  phone: string;
  whatsapp_number: string;
  whatsapp_url: string;
}

export interface RentalLedgerAdjustment {
  id: number;
  ledger: number;
  source_refund: number | null;
  source_refund_reference?: string | null;
  direction: "DECREASE" | "INCREASE";
  direction_display: string;
  kind: "REFUND" | "REVERSAL" | "PENALTY" | "OTHER";
  kind_display: string;
  amount: string;
  reason: string;
  reference: string;
  created_by: number | null;
  created_by_username: string;
  created_at: string;
}

export interface RentalSettlementSummary {
  id: number;
  status: string;
  status_display: string;
  tenant_confirmed_at?: string;
  eligible_at?: string;
  gross_tenant_payment: string;
  reservation_fee_collected?: string;
  finder_fee_collected?: string;
  roomza_finder_fee: string;
  roomza_listing_fee: string;
  landlord_payable: string;
  net_landlord_payable?: string;
  settled_total?: string;
  pending_settlements?: string;
  available_balance: string;
  adjustment_decreases?: string;
  adjustment_increases?: string;
  currency: string;
  pending_tenant_confirmation?: boolean;
}

export interface RentalSettlementLedger extends RentalSettlementSummary {
  rental_application: number;
  application_reference: string;
  viewing_request: number;
  viewing_reference: string;
  tenant: number;
  tenant_name: string;
  landlord: number;
  landlord_name: string;
  rental_property: number;
  property_title: string;
  reservation_fee_collected: string;
  finder_fee_collected: string;
  other_initial_deductions: string;
  net_landlord_payable: string;
  adjustment_decreases: string;
  adjustment_increases: string;
  settled_total: string;
  pending_settlements: string;
  tenant_completion_note: string;
  landlord_completion_note: string;
  pending_tenant_confirmation: boolean;
  calculation_payload: Record<string, unknown>;
  adjustments: RentalLedgerAdjustment[];
  settlements: {
    id: number;
    reference: string;
    amount: string;
    currency: string;
    status: string;
    status_display: string;
    manual_reference: string;
    created_at: string;
    processed_at: string | null;
  }[];
  created_at: string;
  updated_at: string;
}

export interface RentalFeeQuote {
  fee_type: RentalFeeType;
  label: string;
  amount: string;
  currency: string;
  amount_type: "FIXED" | "PERCENTAGE";
  fixed_amount: string;
  percentage: string;
  description: string;
  rule_id: number | null;
  rule_name: string;
  refundable: boolean;
  refund_percentage: string;
  refund_window_hours: number;
  refund_policy_note: string;
}

export interface RentalFee {
  id: number;
  fee_type: RentalFeeType;
  fee_type_display: string;
  payable_by: "TENANT" | "LANDLORD";
  rental_property: number;
  property_title: string;
  property_slug: string;
  landlord: number;
  landlord_name: string;
  tenant: number | null;
  viewing_request: number | null;
  viewing_reference: string | null;
  rental_application: number | null;
  application_reference: string | null;
  fee_rule: number | null;
  description: string;
  amount: string;
  currency: string;
  status: RentalFeeStatus;
  status_display: string;
  payable_at: string | null;
  paid_at: string | null;
  earned_at?: string | null;
  waived_at: string | null;
  refunded_amount: string;
  transaction_count: number;
  created_at: string;
  updated_at: string;
}

export interface RentalTransaction {
  id: number;
  reference: string;
  momo_reference_id: string;
  rental_fee: number;
  fee_type: RentalFeeType;
  fee_status: RentalFeeStatus;
  fee_description: string;
  purpose: RentalFeeType;
  purpose_display: string;
  property_title: string;
  property_slug: string;
  provider: string;
  method: string;
  amount: string;
  currency: string;
  phone: string;
  status: "INITIATED" | "PENDING" | "SUCCESSFUL" | "FAILED" | "EXPIRED" | "REQUIRES_REVIEW" | "CANCELLED";
  status_display: string;
  momo_status: string;
  failure_reason: string;
  flagged_for_review: boolean;
  review_reason: string;
  expires_at: string | null;
  initiated_at: string | null;
  completed_at: string | null;
  verified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RentalAppointment {
  id: number;
  scheduled_for: string;
  status: string;
  status_display: string;
  confirmed_at: string;
  reminder_due_at: string | null;
  reminder_sent_at: string | null;
  completed_at: string | null;
  cancelled_at: string | null;
  notes: string;
}

export interface RentalApplicationSummaryFee {
  id?: number;
  fee_id?: number;
  fee_type: RentalFeeType;
  fee_type_display?: string;
  amount: string;
  currency: string;
  status: RentalFeeStatus;
  status_display?: string;
  payable_by?: "TENANT" | "LANDLORD";
  description: string;
  fee_rule?: number | null;
}

export interface RentalApplication {
  id: number;
  reference: string;
  viewing_request: number;
  viewing_reference: string;
  rental_property: number;
  property_title: string;
  property_slug: string;
  landlord_id: number;
  landlord_name: string;
  tenant: number;
  tenant_name: string;
  tenant_email: string;
  tenant_phone: string;
  status: "APPLICATION_SUBMITTED" | "AGREEMENT_PENDING" | "RENTAL_SUCCESSFUL" | "RENTAL_CANCELLED" | "DISPUTED";
  status_display: string;
  message: string;
  move_in_date: string | null;
  tenant_interested_at: string | null;
  landlord_completion_confirmed_at: string | null;
  tenant_completion_confirmed_at: string | null;
  landlord_completion_note?: string;
  tenant_completion_note?: string;
  completed_at: string | null;
  cancelled_at: string | null;
  disputed_at: string | null;
  finder_fee_due: boolean;
  fees: RentalApplicationSummaryFee[];
  settlement?: RentalSettlementSummary | null;
  contact_unlocked?: boolean;
  landlord_contact?: LandlordContact | null;
  created_at: string;
  updated_at: string;
}

export interface RentalViewingRequest {
  id: number;
  reference: string;
  property: RentalPropertyPublic;
  rental_property: number;
  preferred_datetime: string;
  status: string;
  status_display: string;
  landlord_response_deadline: string;
  landlord_notified_at: string | null;
  landlord_responded_at: string | null;
  landlord_response: string;
  landlord_response_channel: string;
  landlord_notification_error: string;
  reservation_fee_id: number | null;
  fee_rule: number | null;
  reservation_fee_amount: string;
  reservation_fee_currency: string;
  reservation_fee_status: string;
  reservation_fee_description: string;
  fee_refundable: boolean | null;
  fee_refund_policy: string;
  fee_refund_percentage: string | null;
  fee_refund_window_hours: number | null;
  finder_fee_id: number | null;
  finder_fee_amount: string;
  finder_fee_currency: string;
  finder_fee_status: string;
  finder_fee_description: string;
  finder_fee_refundable: boolean | null;
  finder_fee_refund_policy: string;
  finder_fee_refund_percentage: string | null;
  finder_fee_refund_window_hours: number | null;
  tenant_payment_total_amount: string;
  tenant_payment_due_amount: string;
  tenant_payment_paid_amount: string;
  tenant_payment_status: string;
  contact_unlocked: boolean;
  landlord_contact: LandlordContact | null;
  payment_expires_at: string | null;
  expired_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string;
  completed_at: string | null;
  tenant_feedback: string;
  tenant_feedback_note: string;
  tenant_feedback_at: string | null;
  appointment: RentalAppointment | null;
  application_reference: string;
  application_status: string;
  latest_payment: RentalTransaction | null;
  created_at: string;
  updated_at: string;
  tenant_name?: string;
}

export interface RentalRefund {
  id: number;
  reference: string;
  rental_fee: number;
  fee_type: RentalFeeType;
  fee_type_display: string;
  property_title: string;
  property_slug: string;
  rental_transaction: number | null;
  requested_by: number | null;
  requested_by_name: string;
  reason: string;
  status: string;
  status_display: string;
  requested_amount: string;
  eligible_amount: string;
  approved_amount: string;
  currency: string;
  policy_note: string;
  reviewed_by: number | null;
  reviewed_by_username: string;
  reviewed_at: string | null;
  decision_note: string;
  processed_by: number | null;
  processed_by_username: string;
  processed_at: string | null;
  provider_reference: string;
  manual_reference: string;
  created_at: string;
  updated_at: string;
}

export interface RentalDispute {
  id: number;
  reference: string;
  raised_by: number | null;
  raised_by_name: string;
  raised_by_role: string;
  landlord: number;
  landlord_name: string;
  rental_property: number;
  property_title: string;
  property_slug: string;
  viewing_request: number | null;
  viewing_reference: string | null;
  rental_application: number | null;
  application_reference: string | null;
  category: string;
  category_display: string;
  description: string;
  status: string;
  status_display: string;
  resolution_note: string;
  resolved_by_username: string;
  resolved_at: string | null;
  refund: number | null;
  refund_reference: string | null;
  incident: number | null;
  incident_summary: { id: number; incident_type: string; status: string; penalty_amount: string } | null;
  created_at: string;
  updated_at: string;
}

export interface LandlordProfile {
  id: number;
  customer: number;
  customer_name: string;
  customer_email: string;
  customer_phone: string;
  business_name: string;
  contact_phone: string;
  preferred_contact: string;
  status: "PENDING" | "VERIFIED" | "SUSPENDED";
  terms_version: string;
  terms_accepted_at: string | null;
  verification_note: string;
  verified_at: string | null;
  suspended_at: string | null;
  suspended_reason: string;
  reinstated_at: string | null;
  total_viewing_requests: number;
  responded_viewing_requests: number;
  missed_viewing_responses: number;
  successful_rentals: number;
  reliability_score: string;
  response_rate: string;
  property_count: number;
  active_property_count: number;
  created_at: string;
  updated_at: string;
}

export interface LandlordProfileResponse {
  registered: boolean;
  profile: LandlordProfile | null;
  terms_version: string;
}

export interface RentalLandlordProperty {
  id: number;
  landlord: number;
  location: Location;
  title: string;
  slug: string;
  description: string;
  town: string;
  neighbourhood: string;
  address_hint: string;
  property_type: RentalPropertyType;
  property_type_display: string;
  monthly_rent: string;
  currency: string;
  bedrooms: number;
  bathrooms: string;
  furnished: RentalFurnishedStatus;
  furnished_display: string;
  amenities: string[];
  landlord_contact_phone: string;
  landlord_contact_whatsapp: string;
  ownership_authorization: string;
  has_ownership_document: boolean;
  ownership_document_url?: string | null;
  is_public: boolean;
  evidence_requested_at?: string | null;
  evidence_request_note?: string;
  featured: boolean;
  moderation_status: RentalModerationStatus;
  moderation_display: string;
  availability_status: RentalAvailabilityStatus;
  availability_display: string;
  rejection_reason: string;
  submitted_at: string | null;
  approved_at: string | null;
  archived_at: string | null;
  view_count: number;
  viewing_request_count: number;
  successful_rental_count: number;
  photos: RentalPropertyPhoto[];
  primary_image: string;
  created_at: string;
  updated_at: string;
}

export interface RentalAdminProperty extends RentalLandlordProperty {
  approved_by: number | null;
  landlord_name: string;
  landlord_customer_name: string;
  landlord_customer_email: string;
  landlord_status: string;
  approved_by_username: string;
}

export interface LandlordDashboardData {
  landlord: LandlordProfile;
  counts: {
    total_properties: number;
    active_properties: number;
    pending_listings: number;
    rented_properties: number;
    viewing_requests: number;
    pending_viewing_requests: number;
    confirmed_viewings: number;
    successful_rentals: number;
    outstanding_fees: string;
  };
  response_history: {
    total_requested: number;
    responded: number;
    missed: number;
    response_rate: string;
    reliability_score: string;
  };
  property_performance: {
    property_id: number;
    title: string;
    slug: string;
    moderation_status: string;
    availability_status: string;
    is_public?: boolean;
    view_count: number;
    viewing_request_count: number;
    successful_rental_count: number;
    fee_quotes: RentalFeeQuote[];
  }[];
  settlement_ledgers?: RentalSettlementLedger[];
}

export interface RentalAdminOverview {
  properties: Record<string, number>;
  landlords: Record<string, number>;
  viewings: Record<string, number>;
  applications: Record<string, number>;
  viewing_outcomes?: Record<string, number>;
  finance: Record<string, string | number>;
  revenue: RentalRevenueReport;
}

export interface RentalRevenueReport {
  gross_collected: string;
  refunded_processed: string;
  net_collected: string;
  tenant_payments_collected?: string;
  reservation_fees_collected?: string;
  finder_fees_collected?: string;
  finder_fees_earned?: string;
  listing_fees_deducted?: string;
  unearned_tenant_funds_held?: string;
  landlord_payables_recorded?: string;
  landlord_payables_available?: string;
  ledger_adjustments_total?: string;
  ledgers?: {
    id: number;
    application_reference: string;
    landlord_id: number;
    gross_tenant_payment: string;
    roomza_finder_fee: string;
    roomza_listing_fee: string;
    landlord_payable: string;
    status: string;
    available_balance: string;
    settled_total: string;
    pending_settlements: string;
    currency: string;
  }[];
  outstanding_fees: string;
  pending_payment_requests: string;
  settlements_paid: string;
  settlements_pending: string;
  by_fee_type: {
    fee_type: RentalFeeType;
    label: string;
    gross_collected: string;
    refunded: string;
    net_collected: string;
    paid_count: number;
    outstanding: string;
  }[];
  refund_requests: Record<string, number>;
  note: string;
}

export interface RentalFeeRule {
  id: number;
  name: string;
  fee_type: RentalFeeType;
  fee_type_display: string;
  property: number | null;
  property_title: string;
  landlord: number | null;
  landlord_name: string;
  amount_type: "FIXED" | "PERCENTAGE";
  amount_type_display: string;
  fixed_amount: string;
  percentage: string;
  basis: string;
  currency: string;
  is_active: boolean;
  priority: number;
  refundable: boolean;
  refund_percentage: string;
  refund_window_hours: number;
  refund_policy_note: string;
  description: string;
  created_at: string;
  updated_at: string;
}

export interface RentalPenaltyRule {
  id: number;
  name: string;
  incident_type: string;
  incident_type_display: string;
  amount_type: "FIXED" | "PERCENTAGE";
  fixed_amount: string;
  percentage: string;
  is_active: boolean;
  requires_contract_confirmation: boolean;
  description: string;
}

export interface LandlordIncident {
  id: number;
  landlord: number;
  landlord_name: string;
  landlord_customer_name: string;
  rental_property: number | null;
  property_title: string;
  viewing_request: number | null;
  viewing_reference: string;
  incident_type: string;
  incident_type_display: string;
  description: string;
  status: string;
  status_display: string;
  penalty_rule: number | null;
  rule_name: string;
  penalty_amount: string;
  penalty_currency: string;
  penalty_note: string;
  resolved_by_username: string;
  resolved_at: string | null;
  created_at: string;
}

export interface LandlordSettlement {
  id: number;
  reference: string;
  ledger?: number | null;
  ledger_application_reference?: string | null;
  idempotency_key?: string | null;
  landlord: number;
  landlord_name: string;
  landlord_customer_name: string;
  rental_property: number | null;
  property_title: string;
  rental_fee: number | null;
  fee_type: string;
  amount: string;
  currency: string;
  status: string;
  status_display: string;
  period_start: string | null;
  period_end: string | null;
  payout_phone: string;
  manual_reference: string;
  notes: string;
  created_by_username: string;
  approved_by_username: string;
  approved_at: string | null;
  processed_by_username: string;
  processed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RentalAdminTransaction extends RentalTransaction {
  payer_customer: number;
  payer_name: string;
  payer_email: string;
  payer_phone: string;
  external_id: string;
  momo_financial_transaction_id: string;
  idempotency_key: string | null;
  request_payload: Record<string, unknown>;
  response_payload: Record<string, unknown>;
  raw_status_payload: Record<string, unknown>;
  callback_payload: Record<string, unknown>;
  logs: { id: number; level: string; event: string; message: string; payload: Record<string, unknown>; created_at: string }[];
}

export interface RentalAuditLogEntry {
  id: number;
  actor: number | null;
  actor_username: string;
  action: string;
  object_type: string;
  object_id: string;
  message: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface RentalPaymentInitiateResponse {
  message: string;
  payment: RentalTransaction;
  fee: RentalFee;
  viewing_request?: RentalViewingRequest;
  rental_application?: RentalApplication;
}

export interface RentalPaymentStatusResponse {
  payment: RentalTransaction;
  fee: RentalFee;
  viewing_request?: RentalViewingRequest;
  rental_application?: RentalApplication;
}

export interface AdminOverview {
  currency: string;
  currency_symbol: string;
  total_revenue: string;
  pending_revenue: string;
  bookings: {
    total: number;
    pending: number;
    confirmed: number;
    completed: number;
    cancelled: number;
    hourly: number;
    overnight: number;
  };
  active_properties: number;
  total_properties: number;
  active_locations: number;
  total_customers: number;
  location_breakdown: {
    id: number;
    name: string;
    slug: string;
    property_count: number;
    booking_count: number;
    revenue: string;
  }[];
  recent_bookings: BookingAdmin[];
}
