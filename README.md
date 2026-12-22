# ROOMZA — Premium Accommodation Booking Platform (Eswatini)

> **Your Space. Your Time.**  
> Luxury short-stay accommodation platform offering flexible **hourly (E50/hr)** and **overnight (E200/night)** reservations across Eswatini with live availability synchronization, 3D architectural visuals, and verified smart-access PIN delivery.

---

## Architecture Overview

- **Frontend (`frontend/`)**: Next.js 15 (App Router), TypeScript, Tailwind CSS, React Three Fiber + Three.js, GSAP + ScrollTrigger, Framer Motion.
- **Backend (`backend/`)**: Python Django 5, Django REST Framework, SimpleJWT authentication, atomic overlap-safe availability engine, dedicated long-term rentals domain (`apps.rentals`), PostgreSQL + Redis ready (defaults to SQLite + LocMemCache in local development).
- **Orchestration (`docker-compose.yml`)**: Optional PostgreSQL 16 + Redis 7 services for production-grade persistence & caching.

---

## Local Development Quick Start

### 1. Backend (Django + DRF)
```powershell
cd backend
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py seed_roomza
.\venv\Scripts\python.exe manage.py runserver 8000
```
- API Root: `http://127.0.0.1:8000/api/`
- Health Check: `http://127.0.0.1:8000/api/health/`

### 2. Frontend (Next.js)
```powershell
cd frontend
npm run dev
```
- Public Web App (Bookings is the default **Bookings** tab): `http://localhost:3000`
- Properties & Live Short-Stay Booking: `http://localhost:3000/properties`
- Guest Booking & Access Vault: `http://localhost:3000/bookings/lookup`
- Long-Term Rentals Marketplace (**Rentals** tab): `http://localhost:3000/rentals`
- My Rentals (tenant viewings, applications, refunds, disputes): `http://localhost:3000/account/rentals`
- Landlord Dashboard: `http://localhost:3000/landlord`
- Admin Command Center: `http://localhost:3000/admin-portal`

---

## Demonstration Data & Credentials (Development Only)

The `seed_roomza` command creates realistic **demonstration data** for Eswatini:
- **Locations**: Ngwane Park, Fairview, Kwaluseni, Mhlaleni, Mbikwakhe
- **Suites**: 5 curated suites configured at **E50/hour** and **E200/night**
- **Demo Reservations**:
  - `RMZ-DEMO01` (`sipho.dlamini@example.sz`) — Confirmed, unlocked PIN `482910`
  - `RMZ-DEMO02` (`nomcebo.nkosi@example.sz`) — Confirmed, unlocked PIN `739154`
  - `RMZ-DEMO03` (`thandeka.mamba@example.sz`) — Pending confirmation (PIN concealed until confirmed)
- **Demo Admin Login**: `admin` / `RoomzaAdmin2026!` *(Change immediately in production)*
- **Demo Guest Accounts**: sign in at `/login` with `sipho.dlamini@example.sz`, `nomcebo.nkosi@example.sz`, or `thandeka.mamba@example.sz` — password `RoomzaGuest2026!` *(development demo accounts; change or remove in production). Signing in lets you open `RMZ-DEMO01`, `RMZ-DEMO02`, and `RMZ-DEMO03` in the Booking Vault.*
- **Demo Landlord Account**: `landlord@roomza.sz` / `RoomzaLandlord2026!` — seeded verified landlord with two published demo rental properties (`Ngwane Park Family House`, `Fairview Modern Apartment`) and default rental fee rules.

---

## Customer Accounts & Booking Policy

ROOMZA uses one shared customer account for the website and WhatsApp:

- **Browse anonymously**: visitors can search suites, view photos/amenities/prices, check live availability, and chat with the WhatsApp assistant without an account.
- **Authenticate to book**: creating or holding a reservation, initiating MTN MoMo payment, looking up personal bookings/access PINs, and viewing conversations require a signed-in customer account linked to a verified identity.
- **Website flow**: click **Sign In** / **Create Account** in the Navbar, or start a booking and use **Sign In / Create Account** in the booking form. The selected suite, date, time, duration, guests and notes are saved and resume automatically after authentication. New accounts submit identity documents at `/register` or through WhatsApp's secure link.
- **WhatsApp flow**: the assistant can still answer questions and check availability anonymously. Before holding a room it sends a secure, time-limited `/register/<token>` link. Existing customers can use **Sign In & link** on that page to attach their account to the WhatsApp number; new customers create an account and verify identity there. The pending booking then resumes automatically when they return to WhatsApp.
- **Enforcement**: `POST /api/bookings/` and all `/api/payments/momo/*` customer actions require JWT authentication plus a linked, identity-verified customer. Booking lookup and payment status only return records owned by the authenticated customer. Admin endpoints remain staff/admin-only.
- **Customer auth endpoints**:
  - `POST /api/auth/customer/register/` — multipart registration: `full_name`, `email`, `whatsapp_number`, `password`, `residential_address`, `consent`, `id_document`, `selfie`. Returns JWT `access`/`refresh`, `customer`, and `registration` status.
  - `POST /api/auth/customer/login/` — `{ identifier: "email-or-phone", password }` returns JWT `access`/`refresh` and `customer`.
  - `POST /api/auth/customer/email/request-code/` — `{ email }` sends a 6-digit one-time email sign-in code via configured SMTP (generic response for unknown emails; 60-second resend cooldown; codes are HMAC-hashed, expire in 10 minutes and allow 5 attempts).
  - `POST /api/auth/customer/email/verify-code/` — `{ email, code }` verifies the code, marks the customer email verified (`email_verified_at`) and returns JWT `access`/`refresh` + `customer`.
  - `GET /api/auth/customer/me/` — Bearer JWT; returns the linked customer profile (`identity_status`, `email_verified`, `can_book`).
  - Email login is available from the **Email code** tab on `/login`; password login remains available. Configure Gmail SMTP with `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` (Gmail App Password) and `DEFAULT_FROM_EMAIL`; never commit real credentials to `.env.example`.
  - `POST /api/identity/registration/<token>/login/` — `{ identifier, password }` signs in an existing account and links it to the WhatsApp number on the registration token.
  - `POST /api/auth/refresh/` — refresh customer access tokens.

Customer JWT lifetime is configured in `SIMPLE_JWT` (default: 8-hour access, 7-day refresh).

---

## Long-Term Rentals Marketplace

ROOMZA remains **one platform with two distinct services**. The Navbar has prominent **Bookings** and **Rentals** tabs; Bookings is active by default at `/`. Short-stay booking records (`Booking`, `PaymentTransaction`) remain completely separate from the rental ledger.

### Rental architecture (`apps.rentals`)

- Separate models: `LandlordProfile`, `RentalProperty`, `RentalPropertyPhoto`, `RentalFeeRule`, `RentalFee`, `ViewingRequest`, `ViewingAppointment`, `RentalApplication`, `RentalTransaction`, `RentalTransactionAllocation`, `RentalTransactionLog`, `RentalRefund`, `RentalSettlementLedger`, `RentalLedgerAdjustment`, `LandlordSettlement`, `LandlordPenaltyRule`, `LandlordIncident`, `RentalDispute`, `RentalAuditLog`.
- Customer accounts, JWT auth, `Customer`, notifications and the existing MTN MoMo client are reused; rental payments use their own `RentalTransaction` ledger and separate MoMo callback.
- An admin-approved listing (`moderation_status=APPROVED`, not archived) is published while availability is `AVAILABLE`/`RESERVED` — there is no upfront landlord listing-fee gate. New/edited listings go through moderation. Property photographs are stored in `PRIVATE_MEDIA_ROOT` and served only through an authorisation-aware photo endpoint.
- Private fields such as ownership/authorisation notes and landlord contact numbers are not returned by the public property serializer. Only authorised owners/admins can access unpublished media.
- Database constraints enforce positive rent, valid amounts and one active confirmation request per tenant/property (different tenants may request the same property concurrently); transactions use `select_for_update` and idempotency keys.
- **Landlord verification gate**: a landlord profile must be in `VERIFIED` status (admin review) before an administrator can approve their listing; suspended landlords cannot have listings approved and their active listings are made unavailable.
- **Revised tenant fee/contact model**: no upfront landlord listing fee. After the landlord confirms availability, the tenant pays the viewing reservation fee and finder's fee together in one verified MoMo checkout (`RentalTransactionAllocation` rows). Landlord phone/WhatsApp contact is hidden in public, account, landlord/admin and WhatsApp/AI outputs until both tenant fees are verified paid (or waived) with no pending/review transaction or refund; only that paying tenant receives the contact. Pending, failed, review-required, reversed/refunded/cancelled states never unlock it.
- **Tenant-only success & settlement ledger**: only the tenant can confirm a successful rental in My Rentals after verified payment. Landlord confirmation is recorded only (and reminds the tenant) and can never mark success or release funds. Tenant confirmation creates one `RentalSettlementLedger`: `landlord payable = gross tenant payment - Roomza finder's fee - Roomza listing fee - authorised deductions`. The finder's fee is marked `earned_at` only then; failed viewing outcomes/cancellations follow configured refund rules and never earn it by viewing alone.
- **Manual settlement & adjustments**: `LandlordSettlement` remains an admin manual workflow (`PENDING -> APPROVED -> PROCESSING/PAID`) with an actual manual payout reference required for `PAID`. Over-balance/duplicate settlements are blocked; balances on hold (open dispute/refund) cannot be approved or paid; approved adjustments/refunds are posted as `RentalLedgerAdjustment` entries (no editing/deleting history). No automatic landlord payout or escrow is implemented.
- **Evidence requests & public listings**: admin approval no longer creates a listing fee. Admins may request additional ownership/authorisation evidence with a note; this notifies the landlord and is audited without auto-charging or silently archiving the listing. Deactivation/archival remains a separate explicit action.
- **Messaging delivery protection**: a viewing request where the landlord availability prompt was never delivered or Meta confirms a failed delivery expires without a missed-response incident/reliability penalty. If a failed delivery is confirmed after expiry, the penalty is reversed and audited. The 5-minute boundary is inclusive: responses at `deadline` are accepted; only strictly later responses expire.
- **Payment safety**: a grouped checkout sets `REQUIRES_REVIEW` for amount/currency/payer/reference mismatch, late success, closed viewing or unavailable property; a fee/group under review blocks new payment initiation until admin reconciliation. Pending/failed/expired callbacks never unlock contact or create appointments; duplicate callbacks and idempotency keys never double-charge or duplicate appointments.

### Public + tenant rental APIs

- `GET /api/rentals/properties/` — public browse/search by location, type, furnished status, bedrooms, monthly rent and keywords.
- `GET /api/rentals/properties/<slug>/` — public detail; tracks view count.
- `GET /api/rentals/properties/<slug>/fee-quote/` — public configured fee disclosure (viewing reservation, finder's and listing fees).
- `GET /api/rentals/photos/<id>/image/` — serves public photos of approved listings; unpublished uploads require landlord owner or admin auth.
- `POST /api/rentals/properties/<slug>/viewing-requests/` — authenticated + identity-verified tenant creates a viewing request.
- `GET /api/rentals/viewing-requests/`, `GET /api/rentals/viewing-requests/<reference>/`, `POST .../cancel/`, `POST .../feedback/` — tenant-owned viewing status, cancellation and post-viewing feedback (`INTERESTED`, `NOT_INTERESTED`, `MORE_INFO`).
- `POST /api/rentals/applications/`, `GET /api/rentals/applications/mine/`, `GET /api/rentals/applications/<id>/`, `POST .../<id>/confirm-completion/`, `POST .../<id>/cancel/` — rental application lifecycle.
- `POST /api/rentals/payments/momo/initiate/`, `GET /api/rentals/payments/momo/status/`, `POST|PUT /api/rentals/payments/momo/callback/` — separate rental MoMo flow. Paying either tenant viewing fee initiates/returns the grouped transaction covering all payable reservation + finder fees; callbacks are verified against MTN amount/currency/reference/payer, never trusted from body, and unlock contact only for the paying tenant after full verified payment.
- `POST /api/rentals/refunds/`, `GET /api/rentals/refunds/mine/`, `GET|POST /api/rentals/disputes/` — tenant refund requests and disputes. Refund processing posts an adjustment against a successful rental's ledger; approved refunds/disputes place the ledger on hold.

### Landlord APIs + dashboard

Landlords use the existing verified ROOMZA customer account (no separate login system). `/landlord` provides landlord registration, overview counts, response history/reliability, property management, photo uploads, viewing responses, applications, settlement-ledger payable/available status and manual settlement records. There is no upfront landlord listing fee.

- `GET|POST /api/rentals/landlord/profile/` — registration/update after accepting landlord terms.
- `GET /api/rentals/landlord/dashboard/` — active/pending/rented properties, viewing counts, confirmed viewings, successful rentals, reliability score, response history, property performance and `settlement_ledgers` (gross/finder/listing/payable/settled/pending/available, adjustments).
- `GET /api/rentals/landlord/ledgers/` — own settlement ledgers and balances; `GET /api/rentals/landlord/refunds/`, `GET /api/rentals/landlord/settlements/` — refund/settlement visibility. Evidence requests appear on the property with timestamp and note.
- `GET|POST /api/rentals/landlord/properties/`, `GET|PATCH|DELETE /api/rentals/landlord/properties/<id>/` — own listings; edits to content/price on an approved listing return it to moderation; DELETE archives.
- `POST .../properties/<id>/submit/` — requires a description, photo, and ownership/authorisation info.
- `POST .../properties/<id>/availability/` — `AVAILABLE`, `UNAVAILABLE` or `RENTED`.
- `POST .../properties/<id>/photos/` (multiple files), `DELETE .../photos/<photo_id>/` — private secure photo uploads.
- `POST .../properties/<id>/report-unavailable/` — landlord reports later unavailability; marks property unavailable, records a `CONFIRMED_UNAVAILABLE` incident and notifies linked tenant.
- `GET /api/rentals/landlord/viewings/`, `POST /api/rentals/landlord/viewings/<reference>/respond/` — respond `AVAILABLE`, `UNAVAILABLE` or `CONTACT_ME` from the dashboard.
- `GET /api/rentals/landlord/applications/`, `POST .../<id>/confirm-completion/`, `POST .../<id>/cancel/` — landlord rental completion confirmation/cancellation.
- Admin: `GET /api/admin/rentals/ledgers/`, `POST /api/admin/rentals/ledgers/<id>/adjustments/` (audited corrections), `POST /api/admin/rentals/properties/<id>/request-evidence/`, revised `GET /api/admin/rentals/revenue/` with tenant payments/reservation/finder collected, finder earned, listing deducted, unearned held, landlord payable recorded/available, adjustments, manual settlements and ledger rows.

### Viewing workflow and five-minute deadline

1. Tenant chooses a date/time and clicks **Request a Viewing**. Anonymous visitors select date/time; after role-based verification/login the draft resumes automatically.
2. Backend creates `ViewingRequest` with `landlord_response_deadline = now + RENTAL_VIEWING_RESPONSE_TIMEOUT_SECONDS` (default 300s) and sends the landlord an interactive WhatsApp message: **Yes, available / No, already rented / Contact me**.
3. If the tenant is not authenticated, the page redirects through `/login` or `/register` preserving the selected property/date/time and viewing reference in draft/session state.
4. Landlord response is accepted only if `now <= deadline` inside a locked transaction (all channels share `services.respond_to_viewing_request`). Available activates the reservation fee and notifies the tenant. Unavailable marks the request declined and property unavailable (unless rented). Contact me records a contact request without confirming the viewing. If multiple requests await a text response, the landlord must use the specific button or include the `RMZV-...` reference; the system will not guess which request a text reply belongs to.
5. If no response occurs strictly after the deadline, `expire_overdue_viewing_requests()` marks the request `EXPIRED_NO_RESPONSE`, creates a `LandlordIncident(MISSED_CONFIRMATION)`, increments missed-response/reliability data, and notifies the tenant **only when the landlord prompt was confirmed delivered**. Undelivered/failed prompts expire without penalty; late-confirmed Meta delivery failures reverse an earlier penalty with audit history. Expiry runs lazily on API/tool access and via `manage.py expire_rental_viewings` (schedule every minute). A late response hits the same locked check and cannot revive an expired request.
6. After landlord `AVAILABLE`, both reservation and finder's fees are payable. The tenant pays them together through the normal rental MoMo checkout (initiating either fee groups both; already waived fees are excluded). Only independent MTN verification of the grouped total with matching amount/currency/reference/payer marks all grouped fees `PAID`, sets viewing `VIEWING_RESERVED`, creates a `ViewingAppointment` and unlocks landlord contact for that paying tenant. Duplicate callbacks/idempotency do not create duplicate appointments/transactions; failures stay hidden and allow a safe retry.
7. After the viewing, tenant feedback (`INTERESTED`/`NOT_INTERESTED`/`MORE_INFO`) and applications drive the lifecycle. A viewing/application is not a successful rental. Only the tenant can confirm a successful completed rental after verified paid/waived fees; landlord confirmation is recorded only and reminds the tenant. Tenant confirmation marks `RENTAL_SUCCESSFUL`, property rented status and creates the one settlement ledger. Duplicate/landlord-only confirmations cannot create success or release funds.

### Rental fees, payments, refunds and settlements

- Defaults come from `RENTAL_VIEWING_RESERVATION_FEE=E100`, `RENTAL_TENANT_FINDER_FEE=E500`, `RENTAL_LANDLORD_LISTING_FEE=E100`, and may be overridden per fee type, landlord or property via `RentalFeeRule` in the Admin Portal (**Rentals → Fee & Penalty Rules**). Rules support fixed or percentage-of-monthly-rent amounts and refund policy terms; do not hardcode amounts in business logic.
- Fee streams are `VIEWING_RESERVATION`, `TENANT_FINDER`, `LANDLORD_LISTING`. Reservation + finder fees are tenant-payable after landlord confirmation; listing fee is never billed upfront and is calculated/deducted only when the tenant confirms a successful rental. Archived/unavailable/deactivated listings expose no contact and cannot accept new viewing payments.
- `RentalTransaction` is separate from `PaymentTransaction`; `RentalTransactionAllocation` records each grouped fee covered. Statuses are independently verified; pending payments are never represented as paid. Reconciliation of a requirement: gross tenant payment = reservation fee + finder's fee; finder's fee earned = collected finder's fee on tenant-confirmed success; landlord payable = gross tenant payment − Roomza finder's fee − Roomza listing fee − authorised deductions (initial refunds/adjustments).
- Refund calculation uses the configured rule (`refundable`, `refund_percentage`, `refund_window_hours`, `refund_policy_note`) and staff review. `NOT_INTERESTED` viewing feedback and post-reservation cancellation auto-create refund requests for paid tenant fees under policy; admin approves/rejects and processes with an explicit manual/provider reference. A processed refund updates `refunded_amount`/status and posts a `DECREASE` `RentalLedgerAdjustment` against a successful rental ledger; approved/refund requests place the ledger on hold.
- `RentalSettlementLedger` statuses track `ELIGIBLE`, `PARTIALLY_SETTLED`, `SETTLEMENT_PENDING`, `ON_HOLD`, `SETTLED`; `RentalLedgerAdjustment` records `DECREASE`/`INCREASE` corrections and refunds for audit. Ledger balances exclude pending settlements and clamp available balance at zero; over-refunds show on hold rather than negative availability.
- `LandlordSettlement` is a manual admin workflow (`PENDING -> APPROVED -> PROCESSING/PAID`) requiring a manual payout reference to mark `PAID`; creating requests reserves available ledger balance, idempotency keys prevent duplicates, and pending/held/over-balance requests are rejected. **No automatic landlord payouts or third-party escrow are implemented** until legal/regulatory and payment-provider approvals exist.
- Admin **Rentals** section (`GET /api/admin/rentals/overview/` etc.) provides moderation, request-evidence, landlords, viewing deadlines, fee rules, fee waivers, rental transactions/refresh, refunds/decide/complete, ledger adjustments/manual settlements, incident penalty review, disputes resolution, revenue reporting and audit logs. Every sensitive action writes `RentalAuditLog`.

### WhatsApp AI rental workflows

The assistant now handles Bookings and Rentals, identifies tenant/landlord/admin role from backend account/profile data, and calls only controlled tools.

- Tenant/public tools: `search_rental_properties`, `get_rental_property_details`, `calculate_rental_fees`, `request_property_viewing`, `check_viewing_status`, `get_customer_rental_requests`, `initiate_rental_payment`, `check_rental_payment_status`, `cancel_eligible_reservation`, plus existing short-stay tools (`search_rooms`, `get_room_details`, `calculate_booking_price`, `create_booking`, `check_payment_status`, `initiate_payment`, `cancel_booking`, etc.).
- Landlord tools: `register_landlord_profile`, `create_property_listing`, `update_property_listing`, `upload_property_photos`, `get_landlord_properties`, `update_property_availability`, `report_property_unavailable`, `get_landlord_viewing_requests`, `confirm_property_availability`, `reject_viewing_request`, `get_landlord_rental_activity`, `confirm_rental_completion`, `contact_support`.
- Property listings via WhatsApp: assistant extracts only landlord-supplied fields, asks for missing details/photos, returns an extraction preview unless `confirm_details=true`, creates only an unpublished DRAFT, attaches latest inbound landlord image to private photo storage, then requires explicit confirmation before `submit_for_moderation=true`. AI cannot approve/publish listings, invent property details, confirm payments or impose penalties.
- Inbound landlord WhatsApp images are accepted and stored in private media only for registered, non-suspended landlords; normal customer images/screenshots still get the payment-safety response.
- Landlord button/text replies are intercepted before AI routing; `rental_viewing:<id>:AVAILABLE|UNAVAILABLE|CONTACT_ME` (or text Yes/No/Contact me) call the same deadline-enforcing backend service. Late replies receive an expiry notice and cannot approve.
- AI prompt and local fallback updated for rental search, tenant viewed/application lifecycle and landlord workflows. The deterministic local fallback remains development/test only.

### Rental scheduled commands

```powershell
cd backend
.\venv\Scripts\python.exe manage.py expire_rental_viewings      # recommended every minute (or faster)
.\venv\Scripts\python.exe manage.py send_viewing_reminders      # per-channel retry until sent (tenant/landlord)
.\venv\Scripts\python.exe manage.py poll_rental_payments --limit 100  # reconcile active payments + expire overdue
```

- `expire_rental_viewings` is idempotent; response APIs enforce the deadline even if the scheduler is down, so late replies still cannot approve expired requests. If the command stops for hours, expiry notifications/incidents are delayed until the next command or relevant API/tool access.
- `send_viewing_reminders` tracks tenant and landlord delivery separately. A channel that fails to send is retried on the next run; duplicate runs do not resend already-recorded channels.
- `poll_rental_payments` is an idempotent recovery loop for missed callbacks and overdue pending payments; duplicate execution/retries cannot confirm twice because reconciliation checks transaction/fee state and uses idempotent notifications. Reconciliation failures are logged as `verification.error`/`poll.error` and leave the fee unpaid/pending for review.
- No upfront landlord listing fee: admin approval publishes an available listing immediately. Listing fees are calculated/deducted only on tenant-confirmed rental success; pending/held/disputed balances and duplicate or over-available manual settlements are blocked with ledger audit entries.

### Rental environment variables

See `backend/.env.example` for the complete list. Rental-specific settings include `RENTAL_MOMO_CALLBACK_URL`, `RENTAL_MOMO_CALLBACK_SECRET`, `RENTAL_VIEWING_RESPONSE_TIMEOUT_SECONDS` (default 300), `RENTAL_PAYMENT_WINDOW_MINUTES` (default 30), `RENTAL_VIEWING_RESERVATION_FEE`, `RENTAL_TENANT_FINDER_FEE`, `RENTAL_LANDLORD_LISTING_FEE`, `RENTAL_FINDER_FEE_PERCENTAGE`, `RENTAL_LISTING_FEE_PERCENTAGE`, `RENTAL_MARK_PROPERTY_RENTED_ON_SUCCESS`, `RENTAL_LANDLORD_TERMS_VERSION`, `RENTAL_PHOTO_MAX_MB`, `RENTAL_MAX_PHOTOS_PER_PROPERTY`. No upfront listing fee flag or separate both-confirmations success flag is used in the revised model.

### Rental production/approval caveats

- Real landlord settlements/escrow/automatic payouts are **not** enabled. They require approved payment-provider/bank arrangements and legal/regulatory advice (including whether ROOMZA may hold or settle third-party funds).
- Landlord penalty rules are recorded only with explicit admin review and contract confirmation; automatic arbitrary penalties are intentionally not implemented. Legal review of the landlord contract/terms is required.
- WhatsApp interactive availability buttons outside the 24-hour service window may require Meta-approved templates; current implementation sends interactive button messages and has the existing Meta approval caveat.
- Production rental listings and ownership/authorisation review need a documented verification policy. Demo rental properties use external placeholder image paths; uploaded rental photos are private-storage streams and should be moved to encrypted object storage in production.

---

## MTN Mobile Money (MoMo) Payments

ROOMZA uses the MTN MoMo **Collections API** (Request to Pay) with temporary booking holds:

1. An authenticated, identity-verified customer calls `POST /api/bookings/` to create a booking with `status="HOLD"`, `payment_status="UNPAID"`, and a `hold_expires_at` (default 10 minutes via `MOMO_HOLD_MINUTES`). The slot is held, not confirmed.
2. The guest enters their MTN MoMo phone number and the frontend calls `POST /api/payments/momo/initiate/` with the customer Bearer token, the booking `access_token` and `phone`.
3. ROOMZA requests a MoMo payment (`POST /collection/v1_0/requesttopay`) and shows the pending panel. The guest approves the prompt on their phone.
4. MTN sends a callback to `POST/PUT /api/payments/momo/callback/` (optionally protected with `MOMO_CALLBACK_SECRET`). Callbacks are only treated as a signal: ROOMZA always re-fetches the transaction status from MTN and verifies amount, currency, external reference and payer MSISDN before confirming.
5. On verified success the booking becomes `CONFIRMED`, `payment_status="PAID"`, and the guest receives their 6-digit smart-access PIN. Failed/expired payments release the hold. Late successful payments are flagged for admin review (or accepted if the slot is still free).

If callbacks cannot reach the server, run the fallback polling command periodically (e.g. every 1–2 minutes via cron or Task Scheduler):
```powershell
cd backend
.\venv\Scripts\python.exe manage.py poll_momo_payments --limit 100
```
`expire_momo_holds` can also be run on its own to release expired holds.

### Payment API Endpoints
- `POST /api/payments/momo/initiate/` — requires customer Bearer auth and a verified linked customer; body `{ access_token, phone, idempotency_key? }` (or `booking_reference`; must belong to the authenticated customer).
- `GET /api/payments/momo/status/?access_token=...` — requires customer Bearer auth; refreshes and returns `{ payment, booking }` for the authenticated customer only. Supports `payment_reference`, `access_token` or `booking_reference` (owned bookings only).
- `POST|PUT /api/payments/momo/callback/` and `/api/payments/momo/callback/<reference_id>/` — MTN callback receiver (public, verified independently against MTN).
- `GET /api/admin/payments/` — admin list with `status`, `flagged`, `booking`, `search` filters.
- `POST /api/admin/payments/<id>/refresh/` — re-verify a transaction with MTN.
- `POST /api/admin/payments/<id>/refund/` — `{ reason }` requests a MoMo refund.
- Admin UI: **MTN MoMo Payments** tab in `/admin-portal` shows statuses, callbacks/raw payload data, late-payment warnings, refresh and refund actions.

### Environment Configuration
Copy `backend/.env.example` to `backend/.env` and configure:
```env
MOMO_ENV=sandbox                         # use "production" only when approved
MOMO_BASE_URL=https://sandbox.momodeveloper.mtn.com
MOMO_API_USER=...                        # API user UUID
MOMO_API_KEY=...                         # API credential token
MOMO_SUBSCRIPTION_KEY=...                # Collections primary subscription key
MOMO_TARGET_ENVIRONMENT=sandbox          # production: mtnswaziland
MOMO_CURRENCY=EUR                        # sandbox default EUR; production SZL
MOMO_COUNTRY_CODE=268
MOMO_CALLBACK_URL=https://your-domain.com/api/payments/momo/callback/
MOMO_CALLBACK_SECRET=change-me
MOMO_HOLD_MINUTES=10
MOMO_REQUEST_TIMEOUT_SECONDS=25
# Refunds (disbursement product)
MOMO_DISBURSEMENT_SUBSCRIPTION_KEY=...
MOMO_DISBURSEMENT_API_USER=...
MOMO_DISBURSEMENT_API_KEY=...
```
Production MTN base URL is `https://momoapi.momo.africa`. Never expose MTN credentials to the frontend.

> **Verification note:** Integration tests use mocked MTN responses (`backend/apps/payments/tests.py`). Live production verification requires real MTN MoMo API credentials, an approved production callback URL and a real MoMo wallet.

Run backend tests with:
```powershell
cd backend
.\venv\Scripts\python.exe manage.py test apps -v 1
```

---

## AI WhatsApp Assistant, Customer Registration & Identity Verification

ROOMZA includes a WhatsApp Business assistant and secure customer onboarding built on the existing booking, customer and payment services:

- **Inbound WhatsApp (`apps/whatsapp/`)**: Meta Cloud API webhook at `GET|POST /api/whatsapp/webhook/`. The `GET` request answers Meta verification using `WHATSAPP_VERIFY_TOKEN`; `POST` requests require a valid `X-Hub-Signature-256` computed with `META_APP_SECRET`. When either secret is missing the webhook is closed, not bypassed. Inbound messages are deduplicated by `wa_message_id`, rate-limited, and tracked as `INBOUND`/`OUTBOUND` messages with sent/delivered/read/failed statuses.
- **AI agent (`apps/whatsapp/ai.py`, `tools.py`)**: OpenAI-compatible Chat Completions tool calling uses only controlled backend tools for property search, availability, quotes, booking holds, payment initiation/verification, registration, escalation and conversation state. Customer identity for tools is derived from the WhatsApp sender and matching phone; the model cannot pass arbitrary customer IDs. `create_booking` is idempotent and reuses an active same-slot booking.
- **Payments reuse**: AI tools call the same `initiate_momo_payment` / `refresh_payment_transaction` services used by the website. Booking creation still produces an unpaid `HOLD`; only independently verified MTN status confirms the booking and releases the 6-digit access PIN. The AI never marks a booking paid from a statement, screenshot or callback signal. `apps/payments/services.py` queues best-effort WhatsApp payment notifications on verified status transitions.
- **Human support**: conversations can be taken over by an admin (AI replies pause), released back to AI, and escalated. Admin replies are sent through the official Cloud API and recorded in the conversation.
- **Media**: inbound images/voice notes are downloaded from Meta into private storage (`PRIVATE_MEDIA_ROOT`, never under public `/media/`). Image/screenshot messages get a payment-safety reply and never confirm payment. Voice transcription uses `OPENAI_TRANSCRIBE_MODEL` when an OpenAI key is configured; otherwise the assistant asks the customer to type.
- **Customer registration & identity (`apps/identity/`, `apps/accounts/`)**: the assistant can create a unique, time-limited registration link (`ROOMZA_PUBLIC_BASE_URL/register/<token>`), invalidating the customer's previous unsubmitted link. The public page at `/register/[token]` offers **Create account** (password, details, consent, national ID document and selfie) and **Sign in & link** for existing website customers. The same account works on the website (`/register` creates an account and submits identity documents) and WhatsApp. Private documents are stored outside public media and details such as residential address are encrypted at rest. The default `IDENTITY_PROVIDER=manual` routes submissions to `MANUAL_REVIEW` for admin verification. **Bookings and payments require both a linked customer account and `VERIFIED` identity**; pending accounts can sign in and check status, and pending WhatsApp booking requests resume automatically once verification completes. `phone/email` login matching prefers the linked account and merges safe unlinked duplicate customer records when linking a WhatsApp number.
- **Admin UI**: **WhatsApp & Identity** tab in `/admin-portal` shows conversation/escalation stats, chat history, escalation assignment/resolution, and the identity verification queue with private document access and manual review decisions.

### WhatsApp & Identity Endpoints
- `GET|POST /api/whatsapp/webhook/` — Meta verification and inbound webhook (signature validated).
- `GET /api/admin/whatsapp/stats/` — queue and delivery counters.
- `GET /api/admin/whatsapp/conversations/` and `GET /api/admin/whatsapp/conversations/<id>/messages/` — conversation list and history (`search`, `human_takeover` filters).
- `POST /api/admin/whatsapp/conversations/<id>/takeover/` | `release/` | `reply/` — human takeover controls and reply `{ "body": "..." }`.
- `GET /api/admin/whatsapp/escalations/` — list; `POST .../escalations/<id>/assign/` and `.../resolve/` (`{ "note": "..." }`).
- `GET /api/identity/registration/<token>/` and `POST /api/identity/registration/<token>/submit/` — public registration session and submission (submission requires `password` and linked account creation; returns JWT + customer details).
- `POST /api/identity/registration/<token>/login/` — existing account login and WhatsApp number linking for a registration token.
- `POST /api/identity/webhook/<provider>/` — optional identity-provider callback (signature validated when `IDENTITY_WEBHOOK_SECRET` is set).
- `GET /api/admin/identity/registrations/` — admin queue (`status`, `search` filters); `GET .../<id>/documents/` streams private documents; `POST .../<id>/review/` records `{ "decision": "VERIFIED"|"FAILED", "note": "..." }`.

### Identity Retention & Scheduling
Expired or completed identity documents are deleted after `IDENTITY_RETENTION_DAYS`:
```powershell
cd backend
.\venv\Scripts\python.exe manage.py purge_identity_documents
```
Schedule this command (cron/Task Scheduler) alongside `poll_momo_payments` and `expire_momo_holds`.

### Environment Configuration
The full list is in `backend/.env.example`. Key settings:
```env
ROOMZA_PUBLIC_BASE_URL=https://your-domain.example
PRIVATE_MEDIA_ROOT=C:/roomza/private_media

# Meta WhatsApp Cloud API
WHATSAPP_ACCESS_TOKEN=...
WHATSAPP_PHONE_NUMBER_ID=...
WHATSAPP_BUSINESS_ACCOUNT_ID=...
WHATSAPP_VERIFY_TOKEN=...
META_APP_SECRET=...
WHATSAPP_BUSINESS_PHONE=+268...

# AI assistant (production requires a real provider)
AI_PROVIDER=openai
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o-mini
AI_LOCAL_FALLBACK=false

# Identity verification
IDENTITY_PROVIDER=manual
IDENTITY_API_KEY=
IDENTITY_WEBHOOK_SECRET=
IDENTITY_ENCRYPTION_KEY=...
IDENTITY_RETENTION_DAYS=30
```

### Verification Status & Production Blockers
- **Implemented and tested locally**: shared customer registration/login/me, JWT authentication, website/WhatsApp account linking and duplicate-account merge, pending booking resume after verification, inbound signature verification, dedupe, statuses, media handling, AI tool loop, authorization/ownership checks, unverified-booking denial, local fallback, payment confirmation through MTN service with access PIN delivery, payment/identity notifications and dedupe, manual identity registration/review, document encryption/private access, purge behavior, escalation/human-takeover APIs, and admin/registration UI build. Backend suite: **93 tests passing** (`manage.py test apps -v 1`), including revised rentals (no upfront listing fee, grouped tenant checkout/allocations, strict contact unlock/privacy, tenant-only confirmation, ledger formula/adjustments, manual settlement guards, evidence requests), email OTP login/verification (hashed one-time codes, resend cooldown, expiry, attempt limits, delivery failure handling, generic unknown-email response), concurrent viewing requests, five-minute deadlines/delivery-failure protection, duplicate/late/mismatched payment callbacks, partial/full refunds and reconciliation, reminder retries, ownership-document/photo access controls, admin permissions, WhatsApp rental tools/buttons and booking regressions; frontend `npx tsc --noEmit`, `npm run test:ui` and `npm run build` pass with `/rentals`, `/rentals/[slug]`, `/account/rentals`, `/landlord` and admin Rentals routes.
- **AI fallback caveat**: `AI_LOCAL_FALLBACK` is a deterministic development/test path only, enabled automatically only when `DEBUG=True`. In production without a configured AI provider, the assistant escalates to a human rather than pretending to be AI. This is not a substitute for a live OpenAI test.
- **Identity caveat**: `manual` review records a human decision, not an automated biometric match. Provider adapters for Smile ID / Didit / Sumsub are placeholders/disabled until credentials, Eswatini national-ID coverage and consent/regulatory sign-off are confirmed. `mock` is permitted only with `DEBUG=True` and `IDENTITY_ALLOW_MOCK=True` and is labelled simulated. Do not present manual or mock results as automated biometric verification.
- **WhatsApp caveat**: interactive replies use Cloud API text/buttons/lists; WhatsApp Flows are not implemented. Proactive payment/identity notifications currently send free-form text. Meta only allows business-initiated free-form messages inside the 24-hour customer service window, so notifications outside that window require pre-approved message templates and a template-sender update. HTTPS, a Meta-approved WhatsApp Business account, a production webhook URL and a real business phone number are required before live messaging works.
- **Customer data migration note**: existing unlinked `Customer` and `Booking` rows are preserved by the nullable `Customer.user` field. Existing customers can sign in/register to verify and link; unlinked duplicate records are merged safely during WhatsApp linking. Run `manage.py migrate` before starting the updated backend.
- **External verification pending**: live Meta, OpenAI, identity-provider and production MTN calls cannot be verified without real credentials. Production activation also requires Meta Business/WhatsApp approval, MTN merchant/API approval, Eswatini Data Protection Act 2022 review, and a real payment/identity test plan.

---

## Production Deployment (Ubuntu backend + Vercel frontend)

- **Backend API:** `https://roomza-api.145.241.187.64.sslip.io` (HTTPS via Let's Encrypt/Nginx). Gunicorn listens internally on the new port `127.0.0.1:8010`, service `roomza-backend.service`.
- **Repository checkout on Ubuntu:** `/home/ubuntu/Roomza` (app at `/home/ubuntu/Roomza/backend`), pulled from `https://github.com/Zamokuhle23/Roomza.git` branch `main`. Runtime `.env` (chmod `600`) is untracked on the server.
- **Persistent storage:** `/var/www/roomza-media` (public property photos served by Nginx `/media/`, group-readable by `www-data`), `/home/ubuntu/roomza-shared/{private_media,staticfiles}` (private media is `700`). PostgreSQL database `roomza` uses a dedicated role; Redis uses cache DB `3`.
- **Reverse proxy:** Nginx config in `deploy/ubuntu/roomza-api.conf`, bootstrap ACME config `roomza-api.bootstrap.conf`. Let's Encrypt renewal is handled by Certbot.
- **Hardening:** `DJANGO_DEBUG=False`, strong secret key, host/CORS restrictions, HTTPS redirect, secure cookies, HSTS preload, WhiteNoise static serving, reverse-proxy SSL header, deploy check passes with no warnings. Identity remains `manual` review; MoMo and WhatsApp credentials remain unset.
- **Email login:** Gmail SMTP is configured server-side (`EMAIL_HOST_USER=roomzateam@gmail.com`, `DEFAULT_FROM_EMAIL=roomzateam@gmail.com`; Gmail App Password stored only in untracked `/home/ubuntu/Roomza/backend/.env`). `/login` exposes Email code verification and marks `email_verified_at` on success.
- **Scheduled systemd timers:** `roomza-expire-viewings.timer` (every minute), `roomza-reminders.timer` (every 5 minutes), `roomza-poll-payments.timer` (every 2 minutes), `roomza-purge-documents.timer` (daily), `roomza-backup.timer` (daily `pg_dump` to `/home/ubuntu/roomza-backups`, 14-day retention; verify/off-site copies still recommended).
- **Deploy/update on Ubuntu:**
  ```bash
  cd /home/ubuntu/Roomza
  git pull --ff-only origin main
  cd backend
  ./venv/bin/pip install -r requirements.txt
  ./venv/bin/python manage.py migrate --noinput
  ./venv/bin/python manage.py collectstatic --noinput
  ./venv/bin/python manage.py check --deploy
  sudo systemctl restart roomza-backend.service
  sudo systemctl status roomza-backend.service --no-pager
  sudo journalctl -u roomza-backend.service -n 50 --no-pager
  ```
- **Vercel frontend:** production custom domain is `https://www.roomza.site`; set project root to `frontend`, environment variable `NEXT_PUBLIC_API_URL=https://roomza-api.145.241.187.64.sslip.io/api` (include `/api`), then redeploy. Backend CORS/CSRF/public base URL are configured for `https://www.roomza.site` and `https://roomza.site`; restart `roomza-backend` after changing them.
- **Admin:** `https://roomza-api.145.241.187.64.sslip.io/django-admin/`. Create a new admin with `createsuperuser`; do not run `seed_roomza` in production.
- **Still intentionally disabled:** MTN MoMo, WhatsApp/Meta, external AI/identity providers. Payment endpoints return a controlled not-configured error until credentials and callback URLs are added. Legal/regulatory review and off-site backup/monitoring remain operational/account-owner tasks.

---

## Production Notes (PostgreSQL, Redis & Smart Locks)

1. Use the deployed Ubuntu PostgreSQL/Redis setup or set `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, and `REDIS_URL` in `backend/.env` (see `.env.production.example` and `deploy/ubuntu/`).
2. Smart-lock integration hooks are abstracted in `backend/apps/core/providers.py` (`BaseSmartLockProvider`), ready for TTLock/August/Yale/MQTT adapters.
3. MTN MoMo payments are implemented in `backend/apps/payments/` (see the section above) but production credentials are not configured yet.
4. WhatsApp, AI assistant and identity verification are implemented in `backend/apps/whatsapp/` and `backend/apps/identity/` (see the section above); schedule `purge_identity_documents` and configure private media storage and backups using the systemd timers in `deploy/ubuntu/`.
