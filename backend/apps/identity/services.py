"""Registration and identity verification services."""

from __future__ import annotations

import json
import logging
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import get_random_string

from apps.accounts.services import (
    CustomerAccountError,
    authenticate_customer,
    link_whatsapp_number,
    register_user_for_customer,
)
from apps.bookings.models import Customer
from apps.core.crypto import encrypt_text
from apps.core.phone import normalize_phone

from .models import IdentityAuditLog, RegistrationSession
from .providers import (
    IdentityProviderError,
    IdentityProviderNotConfigured,
    get_active_provider,
    get_identity_provider,
)

logger = logging.getLogger("roomza.identity")

ALLOWED_ID_TYPES = {"image/jpeg", "image/png", "image/webp", "application/pdf"}
ALLOWED_SELFIE_TYPES = {"image/jpeg", "image/png", "image/webp"}
VALID_STATUSES = {"NOT_STARTED", "PENDING", "VERIFIED", "FAILED", "MANUAL_REVIEW"}


class RegistrationError(Exception):
    def __init__(self, message: str, *, code: str = "registration_error", status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class RegistrationNotFound(RegistrationError):
    def __init__(self, message: str = "Registration link not found."):
        super().__init__(message, code="not_found", status_code=404)


class RegistrationAlreadySubmitted(RegistrationError):
    def __init__(self, message: str = "This registration has already been submitted."):
        super().__init__(message, code="already_submitted", status_code=409)


def log_identity(session: RegistrationSession | None, action: str, message: str = "", payload: dict | None = None) -> None:
    try:
        IdentityAuditLog.objects.create(
            session=session,
            action=action,
            message=message[:2000],
            payload=payload or {},
        )
    except Exception:
        logger.exception("Failed to persist identity audit log action=%s", action)


def _sniff_content_type(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"%PDF":
        return "application/pdf"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _validate_upload(uploaded_file, *, field: str, allowed: set[str]) -> str:
    if not uploaded_file:
        raise RegistrationError(f"{field} is required.", code="missing_file")
    max_bytes = max(int(getattr(settings, "IDENTITY_DOCUMENT_MAX_MB", 10) or 10), 1) * 1024 * 1024
    if uploaded_file.size <= 0:
        raise RegistrationError(f"{field} is empty.", code="empty_file")
    if uploaded_file.size > max_bytes:
        raise RegistrationError(
            f"{field} exceeds the maximum size of {max_bytes // (1024 * 1024)}MB.",
            code="file_too_large",
            status_code=413,
        )
    head = uploaded_file.read(32)
    uploaded_file.seek(0)
    sniffed = _sniff_content_type(head)
    declared = str(getattr(uploaded_file, "content_type", "") or "").lower()
    resolved = sniffed or declared
    if resolved not in allowed:
        raise RegistrationError(
            f"{field} must be one of: {', '.join(sorted(allowed))}.",
            code="invalid_file_type",
        )
    return resolved


def create_registration_session(whatsapp_number: str, *, full_name: str = "", email: str = "") -> RegistrationSession:
    normalized = normalize_phone(whatsapp_number)
    if not normalized:
        raise RegistrationError("A valid WhatsApp number is required.", code="invalid_phone")
    ttl_minutes = max(int(getattr(settings, "IDENTITY_SESSION_TTL_MINUTES", 30) or 30), 5)
    provider, _fallback_reason = get_active_provider()
    now = timezone.now()
    # Invalidate previous unsubmitted links for this phone number.
    RegistrationSession.objects.filter(
        whatsapp_number=normalized,
        status="NOT_STARTED",
        expires_at__gt=now,
    ).update(expires_at=now, updated_at=now)

    session = RegistrationSession.objects.create(
        token=get_random_string(64, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"),
        whatsapp_number=normalized,
        full_name=full_name.strip()[:160],
        email=email.strip().lower()[:254],
        provider=provider.name,
        expires_at=now + timedelta(minutes=ttl_minutes),
    )
    log_identity(session, "session.created", "Registration session created from WhatsApp.")
    return session


def build_registration_url(session: RegistrationSession) -> str:
    base = str(getattr(settings, "ROOMZA_PUBLIC_BASE_URL", "http://localhost:3000") or "").rstrip("/")
    return f"{base}/register/{session.token}"


def public_session_payload(session: RegistrationSession) -> dict:
    customer = getattr(session, "customer", None)
    linked = bool(customer and customer.user_id)
    existing = _find_customer_for_registration(session.whatsapp_number, session.email)
    account_exists = (
        linked
        or bool(existing and existing.user_id)
        or bool(
            session.email
            and Customer.objects.filter(email__iexact=session.email, user__isnull=False).exists()
        )
    )
    return {
        "status": session.status,
        "expired": session.is_expired and session.status == "NOT_STARTED",
        "expires_at": session.expires_at,
        "submitted": bool(session.submitted_at),
        "full_name": session.full_name,
        "email": session.email,
        "whatsapp_number_masked": (
            f"{'*' * max(len(session.whatsapp_number) - 3, 1)}{session.whatsapp_number[-3:]}"
            if session.whatsapp_number
            else ""
        ),
        "provider": session.provider,
        "result_summary": session.result_summary if session.status in ("MANUAL_REVIEW", "VERIFIED", "FAILED") else {},
        "consent_version": getattr(settings, "IDENTITY_CONSENT_VERSION", "2026-01"),
        "business_phone": getattr(settings, "WHATSAPP_BUSINESS_PHONE", ""),
        "retention_days": getattr(settings, "IDENTITY_RETENTION_DAYS", 30),
        "account_linked": linked,
        "has_account": linked,
        "account_exists": account_exists,
    }


def get_open_session_by_token(token: str) -> RegistrationSession:
    session = (
        RegistrationSession.objects.select_related("customer")
        .filter(token=token)
        .first()
    )
    if not session:
        raise RegistrationNotFound()
    return session


def _find_customer_for_registration(normalized: str, email: str) -> Customer | None:
    last8 = normalized[-8:]
    qs = Customer.objects.all()
    direct = qs.filter(Q(whatsapp_number=normalized) | Q(phone__endswith=last8)).first()
    if direct:
        return direct
    if email:
        by_email = qs.filter(email__iexact=email).first()
        if by_email:
            return by_email
    for candidate in qs.only("id", "phone"):
        candidate_digits = normalize_phone(candidate.phone)
        if candidate_digits and (candidate_digits == normalized or candidate_digits.endswith(last8)):
            return candidate
    return None


def _account_conflict_error() -> RegistrationError:
    return RegistrationError(
        "A ROOMZA account already exists for this phone number or email. Please log in to link it.",
        code="account_exists",
        status_code=409,
    )


def _ensure_account_available(normalized: str, email: str) -> Customer | None:
    existing = _find_customer_for_registration(normalized, email)
    if existing and existing.user_id:
        raise _account_conflict_error()
    if email:
        other_account = (
            Customer.objects.filter(email__iexact=email, user__isnull=False)
            .exclude(pk=existing.pk if existing else 0)
            .exists()
        )
        if other_account:
            raise _account_conflict_error()
    return existing


def _upsert_customer(
    session: RegistrationSession,
    *,
    full_name: str,
    email: str,
    address: str,
    password: str,
) -> Customer:
    normalized = session.whatsapp_number
    customer = _find_customer_for_registration(normalized, email)
    if customer and customer.user_id:
        raise _account_conflict_error()
    now = timezone.now()
    if not customer:
        customer = Customer(
            full_name=full_name,
            email=email,
            phone=normalized,
        )
    else:
        if full_name:
            customer.full_name = full_name
        if email:
            customer.email = email
    customer.whatsapp_number = normalized
    if not customer.phone:
        customer.phone = normalized
    customer.residential_address_encrypted = encrypt_text(address)
    customer.identity_consent_at = now
    customer.identity_status = "PENDING"
    customer.identity_provider = session.provider
    customer.identity_reference = session.provider_reference
    customer.save()
    try:
        register_user_for_customer(customer, email=email, password=password, full_name=full_name)
    except CustomerAccountError as exc:
        raise RegistrationError(str(exc), code=exc.code, status_code=exc.status_code) from exc
    return customer


def submit_registration(
    session: RegistrationSession,
    *,
    data: dict,
    files: dict,
    notify: bool = True,
) -> RegistrationSession:
    full_name = str(data.get("full_name") or "").strip()
    address = str(data.get("residential_address") or "").strip()
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")
    password_confirm = data.get("password_confirm")
    consent = str(data.get("consent") or "").strip().lower() in ("1", "true", "yes", "on")

    if not full_name or len(full_name) < 2:
        raise RegistrationError("Full legal name is required.", code="invalid_name")
    if not address or len(address) < 5:
        raise RegistrationError("Residential address is required.", code="invalid_address")
    if len(address) > 500:
        raise RegistrationError("Residential address is too long.", code="invalid_address")
    if not email:
        raise RegistrationError("Email is required for your ROOMZA account.", code="invalid_email")
    try:
        validate_email(email)
    except DjangoValidationError as exc:
        raise RegistrationError("Enter a valid email address.", code="invalid_email") from exc
    if not consent:
        raise RegistrationError(
            "Consent to process your identity information is required.",
            code="consent_required",
        )
    if not password:
        raise RegistrationError("Create a password for your ROOMZA account.", code="password_required")
    if password_confirm is not None and str(password_confirm) != password:
        raise RegistrationError("Passwords do not match.", code="password_mismatch")
    id_content_type = _validate_upload(files.get("id_document"), field="National ID document", allowed=ALLOWED_ID_TYPES)
    selfie_content_type = _validate_upload(files.get("selfie"), field="Live selfie", allowed=ALLOWED_SELFIE_TYPES)

    now = timezone.now()
    with transaction.atomic():
        locked = RegistrationSession.objects.select_for_update().select_related("customer").get(pk=session.pk)
        if locked.submitted_at or locked.status != "NOT_STARTED":
            raise RegistrationAlreadySubmitted()
        if locked.expires_at <= now:
            raise RegistrationError(
                "This registration link has expired. Ask ROOMZA on WhatsApp for a new link.",
                code="link_expired",
                status_code=410,
            )
        _ensure_account_available(locked.whatsapp_number, email)

        locked.full_name = full_name[:160]
        locked.email = email[:254]
        locked.residential_address_encrypted = encrypt_text(address)
        locked.consent_at = now
        locked.id_document = files["id_document"]
        locked.id_document_content_type = id_content_type
        locked.selfie = files["selfie"]
        locked.selfie_content_type = selfie_content_type
        locked.submitted_at = now
        locked.status = "PENDING"

        provider, fallback_reason = get_active_provider()
        locked.provider = provider.name
        try:
            result = provider.start_verification(locked)
            locked.provider_reference = result.reference
            locked.result_summary = result.summary or {}
            locked.status = result.status if result.status in VALID_STATUSES else "MANUAL_REVIEW"
        except IdentityProviderError as exc:
            fallback_reason = str(exc)
            manual_provider = get_identity_provider("manual")
            result = manual_provider.start_verification(locked)
            locked.provider = "manual"
            locked.provider_reference = result.reference
            locked.result_summary = {**(result.summary or {}), "fallback_reason": fallback_reason}
            locked.status = "MANUAL_REVIEW"
        except Exception as exc:  # Provider failure must not lose the submission.
            logger.exception("Identity provider start failed")
            manual_provider = get_identity_provider("manual")
            result = manual_provider.start_verification(locked)
            locked.provider = "manual"
            locked.provider_reference = result.reference
            locked.result_summary = {
                **(result.summary or {}),
                "fallback_reason": f"Provider error: {str(exc)[:200]}",
            }
            locked.status = "MANUAL_REVIEW"

        customer = _upsert_customer(
            locked,
            full_name=full_name,
            email=email,
            address=address,
            password=password,
        )
        locked.customer = customer
        customer.identity_provider = locked.provider
        customer.identity_reference = locked.provider_reference
        customer.save(update_fields=["identity_provider", "identity_reference", "updated_at"])
        locked.save()
        log_identity(
            locked,
            "session.submitted",
            "Account created, identity documents submitted and encrypted address stored.",
            payload={"provider": locked.provider, "status": locked.status, "fallback_reason": fallback_reason or ""},
        )
        if locked.status in ("MANUAL_REVIEW", "VERIFIED", "FAILED"):
            _apply_status_to_customer(locked, locked.status, now=now)

    session = RegistrationSession.objects.select_related("customer", "customer__user").get(pk=session.pk)
    if notify:
        _notify_whatsapp(session)
    return session


def register_customer_account(*, data: dict, files: dict) -> RegistrationSession:
    full_name = str(data.get("full_name") or "").strip()
    address = str(data.get("residential_address") or "").strip()
    email = str(data.get("email") or "").strip().lower()
    phone_raw = data.get("whatsapp_number") or data.get("phone")
    normalized = normalize_phone(phone_raw)
    password = str(data.get("password") or "")
    password_confirm = data.get("password_confirm")

    if not normalized:
        raise RegistrationError("Enter a valid phone or WhatsApp number.", code="invalid_phone")
    if not email:
        raise RegistrationError("Email is required for your ROOMZA account.", code="invalid_email")
    try:
        validate_email(email)
    except DjangoValidationError as exc:
        raise RegistrationError("Enter a valid email address.", code="invalid_email") from exc
    if not password:
        raise RegistrationError("Create a password for your ROOMZA account.", code="password_required")
    if password_confirm is not None and str(password_confirm) != password:
        raise RegistrationError("Passwords do not match.", code="password_mismatch")
    if not full_name or len(full_name) < 2:
        raise RegistrationError("Full legal name is required.", code="invalid_name")
    if not address or len(address) < 5:
        raise RegistrationError("Residential address is required.", code="invalid_address")
    _ensure_account_available(normalized, email)

    session = create_registration_session(normalized, full_name=full_name, email=email)
    payload = {
        "full_name": full_name,
        "email": email,
        "residential_address": address,
        "consent": data.get("consent"),
        "password": password,
        "password_confirm": password_confirm,
    }
    try:
        return submit_registration(session, data=payload, files=files, notify=False)
    except Exception:
        RegistrationSession.objects.filter(pk=session.pk, status="NOT_STARTED").update(
            expires_at=timezone.now(),
            updated_at=timezone.now(),
        )
        raise


def login_and_link_registration(
    session: RegistrationSession,
    *,
    identifier: str,
    password: str,
) -> RegistrationSession:
    if session.submitted_at:
        existing_customer = getattr(session, "customer", None)
        if existing_customer and existing_customer.user_id:
            try:
                customer = authenticate_customer(identifier, password)
            except CustomerAccountError as exc:
                raise RegistrationError(str(exc), code=exc.code, status_code=exc.status_code) from exc
            if customer.pk == existing_customer.pk:
                return session
        raise RegistrationAlreadySubmitted("This registration link has already been used. Request a new link on WhatsApp.")
    if session.is_expired:
        raise RegistrationError(
            "This registration link has expired. Ask ROOMZA on WhatsApp for a new link.",
            code="link_expired",
            status_code=410,
        )
    try:
        customer = authenticate_customer(identifier, password)
    except CustomerAccountError as exc:
        raise RegistrationError(str(exc), code=exc.code, status_code=exc.status_code) from exc

    now = timezone.now()
    with transaction.atomic():
        locked = RegistrationSession.objects.select_for_update().select_related("customer").get(pk=session.pk)
        if locked.submitted_at:
            raise RegistrationAlreadySubmitted(
                "This registration link has already been used. Request a new link on WhatsApp."
            )
        if locked.expires_at <= now:
            raise RegistrationError(
                "This registration link has expired. Ask ROOMZA on WhatsApp for a new link.",
                code="link_expired",
                status_code=410,
            )
        customer = Customer.objects.select_related("user").get(pk=customer.pk)
        if not customer.user_id:
            raise RegistrationError("No ROOMZA account is linked to those login details.", code="account_not_linked")
        try:
            customer = link_whatsapp_number(customer, locked.whatsapp_number)
        except CustomerAccountError as exc:
            raise RegistrationError(str(exc), code=exc.code, status_code=exc.status_code) from exc
        locked.full_name = locked.full_name or customer.full_name
        locked.email = locked.email or customer.email
        locked.consent_at = locked.consent_at or customer.identity_consent_at
        locked.customer = customer
        locked.submitted_at = now
        locked.completed_at = now
        locked.status = customer.identity_status
        locked.provider = customer.identity_provider or locked.provider
        locked.provider_reference = customer.identity_reference or locked.provider_reference
        locked.result_summary = {**(locked.result_summary or {}), "linked_via_login": True}
        if customer.identity_verified:
            locked.verified_at = locked.verified_at or customer.identity_verified_at or now
        locked.save()
        log_identity(
            locked,
            "account.linked",
            "Existing customer account linked to this WhatsApp number by secure login.",
            payload={"customer_id": customer.pk},
        )

    session = RegistrationSession.objects.select_related("customer", "customer__user").get(pk=session.pk)
    _notify_whatsapp(session)
    return session


def _apply_status_to_customer(session: RegistrationSession, status: str, *, now) -> None:
    customer = session.customer
    if not customer:
        return
    customer.identity_status = status
    customer.identity_provider = session.provider
    customer.identity_reference = session.provider_reference
    customer.identity_result = {
        "status": status,
        "provider": session.provider,
        "summary": session.result_summary,
    }
    if status == "VERIFIED":
        customer.identity_verified_at = session.verified_at or now
    customer.save(
        update_fields=[
            "identity_status",
            "identity_provider",
            "identity_reference",
            "identity_result",
            "identity_verified_at",
            "updated_at",
        ]
    )


def apply_verification_result(
    session: RegistrationSession,
    status: str,
    *,
    reason: str = "",
    summary: dict | None = None,
    provider_reference: str | None = None,
    notify: bool = True,
) -> RegistrationSession:
    status = str(status or "").upper()
    if status not in VALID_STATUSES or status == "NOT_STARTED":
        raise RegistrationError(f"Unsupported verification status: {status}", code="invalid_status")
    now = timezone.now()
    changed = False
    with transaction.atomic():
        locked = (
            RegistrationSession.objects.select_for_update()
            .select_related("customer")
            .get(pk=session.pk)
        )
        if locked.status == status and (not provider_reference or locked.provider_reference == provider_reference):
            return locked
        if locked.status == "VERIFIED" and status != "VERIFIED":
            # Never downgrade an already verified session from a duplicate/out-of-order callback.
            return locked
        if provider_reference and locked.provider_reference and locked.provider_reference != provider_reference:
            raise RegistrationError("Verification reference does not match this registration.", code="reference_mismatch")

        locked.status = status
        if provider_reference:
            locked.provider_reference = provider_reference
        merged_summary = {**(locked.result_summary or {}), **(summary or {})}
        if reason:
            merged_summary["reason"] = reason[:500]
        locked.result_summary = merged_summary
        if status in ("VERIFIED", "FAILED", "MANUAL_REVIEW"):
            locked.completed_at = locked.completed_at or now
        if status == "VERIFIED":
            locked.verified_at = locked.verified_at or now
        locked.save()
        _apply_status_to_customer(locked, status, now=now)
        log_identity(
            locked,
            "verification.result",
            f"Verification status updated to {status}.",
            payload={"status": status, "reason": reason[:300], "summary": merged_summary},
        )
        changed = True

    session = RegistrationSession.objects.select_related("customer").get(pk=session.pk)
    if changed and notify and status in ("VERIFIED", "FAILED", "MANUAL_REVIEW"):
        _notify_whatsapp(session)
    return session


def process_verification_webhook(provider_name: str, raw_body: bytes, headers) -> RegistrationSession:
    provider = get_identity_provider(provider_name)
    if provider.name == "manual":
        raise IdentityProviderError("Manual review does not accept public webhook callbacks.")
    if not provider.verify_webhook_signature(raw_body, headers):
        raise IdentityProviderError("Invalid or missing identity webhook signature.")
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except Exception as exc:
        raise RegistrationError("Invalid JSON webhook payload.", code="invalid_payload") from exc
    if not isinstance(payload, dict):
        raise RegistrationError("Webhook payload must be a JSON object.", code="invalid_payload")
    normalized = provider.normalize_callback(payload)
    reference = normalized["reference"]
    if not reference:
        raise RegistrationError("Webhook payload is missing a verification reference.", code="missing_reference")
    session = (
        RegistrationSession.objects.select_related("customer")
        .filter(provider_reference=reference)
        .first()
    )
    if not session:
        session = (
            RegistrationSession.objects.select_related("customer")
            .filter(token=reference, provider=provider.name)
            .first()
        )
    if not session:
        raise RegistrationNotFound("No registration matches this verification reference.")
    if session.provider not in (provider.name, "manual"):
        raise RegistrationError("Verification provider does not match the registration session.", code="provider_mismatch")
    return apply_verification_result(
        session,
        normalized["status"],
        reason=normalized.get("reason", ""),
        summary=normalized.get("summary") or {},
        provider_reference=reference if session.provider == provider.name else None,
    )


def review_registration(session: RegistrationSession, *, decision: str, note: str, admin_user=None) -> RegistrationSession:
    decision = str(decision or "").upper()
    if decision not in ("VERIFIED", "FAILED"):
        raise RegistrationError("Review decision must be VERIFIED or FAILED.", code="invalid_decision")
    if session.status not in ("MANUAL_REVIEW", "PENDING", "FAILED"):
        raise RegistrationError(
            "Only registrations awaiting review or failed registrations can be manually reviewed.",
            code="invalid_state",
            status_code=409,
        )
    summary = {
        "manual_review": True,
        "reviewer": getattr(admin_user, "username", "") or "",
        "note": str(note or "")[:500],
        "reviewed_at": timezone.now().isoformat(),
    }
    updated = apply_verification_result(session, decision, summary=summary, notify=True)
    log_identity(
        updated,
        "manual_review.decision",
        f"Administrator set verification decision to {decision}.",
        payload={"admin": getattr(admin_user, "username", ""), "note": str(note or "")[:300]},
    )
    return updated


def _notify_whatsapp(session: RegistrationSession) -> None:
    if not session.whatsapp_number:
        return
    try:
        from apps.whatsapp.services import notify_identity_status

        notify_identity_status(session)
    except Exception:
        logger.exception("Could not send WhatsApp identity status notification for registration %s", session.pk)


def purge_expired_documents(now=None) -> int:
    now = now or timezone.now()
    retention_days = max(int(getattr(settings, "IDENTITY_RETENTION_DAYS", 30) or 30), 1)
    cutoff = now - timedelta(days=retention_days)
    purged = 0
    qs = RegistrationSession.objects.exclude(id_document="", selfie="").filter(
        Q(completed_at__isnull=False, completed_at__lte=cutoff)
        | Q(completed_at__isnull=True, expires_at__lte=cutoff)
    )
    for session in qs:
        fields_to_update: list[str] = []
        failed = False
        for field_name, content_type_name in (
            ("id_document", "id_document_content_type"),
            ("selfie", "selfie_content_type"),
        ):
            field = getattr(session, field_name)
            if field:
                try:
                    field.delete(save=False)
                except Exception:
                    logger.exception("Failed to delete private identity file %s", field.name)
                    failed = True
                    continue
            if field or getattr(session, field_name):
                setattr(session, field_name, "")
            if getattr(session, content_type_name):
                setattr(session, content_type_name, "")
            fields_to_update.extend([field_name, content_type_name])
        if failed:
            # Never mark documents as purged unless every file was actually removed.
            fields_to_update.append("updated_at")
            session.save(update_fields=list(dict.fromkeys(fields_to_update)))
            log_identity(
                session,
                "documents.purge_incomplete",
                "Retention purge could not delete one or more private identity files; will retry.",
            )
            continue
        session.documents_purged_at = now
        fields_to_update.extend(["documents_purged_at", "updated_at"])
        session.save(update_fields=list(dict.fromkeys(fields_to_update)))
        log_identity(session, "documents.purged", "Identity documents securely deleted after retention period.")
        purged += 1
    return purged
