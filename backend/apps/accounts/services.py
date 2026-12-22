"""Customer account helpers shared by website and WhatsApp auth flows."""

from __future__ import annotations

import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.bookings.models import Customer
from apps.core.phone import normalize_phone, phone_matches

from .models import EmailLoginCode

logger = logging.getLogger(__name__)


class CustomerAccountError(Exception):
    def __init__(self, message: str, *, code: str = "account_error", status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def normalize_email(email: str | None) -> str:
    return str(email or "").strip().lower()


def issue_tokens(user) -> dict:
    from rest_framework_simplejwt.tokens import RefreshToken

    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def customer_payload(customer: Customer) -> dict:
    return {
        "id": customer.id,
        "full_name": customer.full_name,
        "email": customer.email,
        "phone": customer.phone,
        "whatsapp_number": customer.whatsapp_number,
        "identity_status": customer.identity_status,
        "identity_verified": customer.identity_verified,
        "identity_verified_at": (
            customer.identity_verified_at.isoformat() if customer.identity_verified_at else None
        ),
        "email_verified": bool(customer.email_verified_at),
        "email_verified_at": (
            customer.email_verified_at.isoformat() if customer.email_verified_at else None
        ),
        "has_account": customer.has_account,
        "account_linked": customer.has_account,
        "can_book": customer.can_book,
    }


def customer_auth_payload(customer: Customer) -> dict:
    if not customer.user_id:
        raise CustomerAccountError(
            "No ROOMZA account is linked to this customer profile.",
            code="account_not_linked",
            status_code=409,
        )
    return {**issue_tokens(customer.user), "customer": customer_payload(customer)}


def get_customer_for_user(user) -> Customer | None:
    if not getattr(user, "is_authenticated", False) or not getattr(user, "pk", None):
        return None
    return Customer.objects.select_related("user").filter(user_id=user.pk).first()


def find_customer_by_identifier(identifier: str | None) -> Customer | None:
    raw = str(identifier or "").strip()
    if not raw:
        return None
    qs = Customer.objects.select_related("user")
    if "@" in raw:
        by_email = qs.filter(email__iexact=raw.lower())
        linked = by_email.exclude(user__isnull=True).first()
        return linked or by_email.first()
    digits = normalize_phone(raw)
    if not digits:
        return None
    direct = qs.filter(Q(whatsapp_number=digits) | Q(phone=digits))
    linked = direct.exclude(user__isnull=True).first()
    if linked:
        return linked
    direct_customer = direct.first()
    if direct_customer:
        return direct_customer
    last8 = digits[-8:]
    candidates = qs.filter(Q(phone__endswith=last8) | Q(whatsapp_number__endswith=last8))[:100]
    fallback = None
    for candidate in candidates:
        if phone_matches(candidate.phone, digits) or phone_matches(candidate.whatsapp_number, digits):
            if candidate.user_id:
                return candidate
            fallback = fallback or candidate
    return fallback


def authenticate_customer(identifier: str | None, password: str | None) -> Customer:
    raw_identifier = str(identifier or "").strip()
    raw_password = str(password or "")
    if not raw_identifier or not raw_password:
        raise CustomerAccountError(
            "Enter your email or phone number and password.",
            code="invalid_credentials",
            status_code=400,
        )
    customer = find_customer_by_identifier(raw_identifier)
    if not customer or not customer.user_id or not customer.user.is_active:
        raise CustomerAccountError(
            "Invalid login details. Check your email/phone and password.",
            code="invalid_credentials",
            status_code=401,
        )
    user = authenticate(username=customer.user.username, password=raw_password)
    if user is None or user.pk != customer.user_id:
        raise CustomerAccountError(
            "Invalid login details. Check your email/phone and password.",
            code="invalid_credentials",
            status_code=401,
        )
    return customer


def _normalized_email_or_error(email: str | None) -> str:
    normalized = normalize_email(email)
    if not normalized:
        raise CustomerAccountError("Enter your email address.", code="invalid_email", status_code=400)
    try:
        validate_email(normalized)
    except DjangoValidationError as exc:
        raise CustomerAccountError(
            "Enter a valid email address.",
            code="invalid_email",
            status_code=400,
        ) from exc
    return normalized


def _email_delivery_configured() -> bool:
    if settings.EMAIL_BACKEND.endswith("locmem.EmailBackend"):
        return True
    return bool(settings.EMAIL_HOST and settings.DEFAULT_FROM_EMAIL)


def _send_login_code_email(customer: Customer, code: str) -> None:
    ttl_minutes = max(int(getattr(settings, "EMAIL_CODE_TTL_MINUTES", 10) or 10), 1)
    subject = "Your ROOMZA sign-in code"
    body = (
        f"Hello {customer.full_name or 'there'},\n\n"
        f"Your ROOMZA email sign-in code is: {code}\n\n"
        f"This code expires in {ttl_minutes} minutes and can be used once. "
        "If you did not request this code, ignore this email and keep your account secure.\n\n"
        "ROOMZA will never ask you to share this code by WhatsApp, phone or email.\n"
    )
    send_mail(
        subject,
        body,
        settings.DEFAULT_FROM_EMAIL,
        [customer.email],
        fail_silently=False,
    )


def request_customer_email_code(email: str | None, *, requested_ip: str | None = None) -> dict:
    normalized_email = _normalized_email_or_error(email)
    if not _email_delivery_configured():
        raise CustomerAccountError(
            "Email sign-in is not configured on this server yet.",
            code="email_not_configured",
            status_code=503,
        )
    customer = (
        Customer.objects.select_related("user")
        .filter(email__iexact=normalized_email, user__isnull=False)
        .order_by("-updated_at")
        .first()
    )
    generic = {
        "detail": (
            "If a ROOMZA customer account exists for this email, we sent a 6-digit sign-in code. "
            "The code expires shortly and can be used once."
        ),
        "expires_in_minutes": max(int(getattr(settings, "EMAIL_CODE_TTL_MINUTES", 10) or 10), 1),
    }
    if not customer or not customer.user or not customer.user.is_active:
        return generic
    customer.email = normalized_email
    now = timezone.now()
    ttl_minutes = max(int(getattr(settings, "EMAIL_CODE_TTL_MINUTES", 10) or 10), 1)
    resend_seconds = max(int(getattr(settings, "EMAIL_CODE_RESEND_SECONDS", 60) or 60), 0)
    max_attempts = max(int(getattr(settings, "EMAIL_CODE_MAX_ATTEMPTS", 5) or 5), 1)
    code = f"{secrets.randbelow(1_000_000):06d}"
    code_row = None
    with transaction.atomic():
        locked_customer = Customer.objects.select_for_update().select_related("user").get(pk=customer.pk)
        if not locked_customer.user_id or not locked_customer.user.is_active:
            return generic
        active_codes = EmailLoginCode.objects.select_for_update().filter(
            customer=locked_customer,
            purpose=EmailLoginCode.PURPOSE_LOGIN,
            used_at__isnull=True,
        )
        latest = active_codes.order_by("-created_at").first()
        if latest and resend_seconds and latest.created_at > now - timedelta(seconds=resend_seconds):
            wait_seconds = max(
                int((latest.created_at + timedelta(seconds=resend_seconds) - now).total_seconds()),
                1,
            )
            raise CustomerAccountError(
                f"Please wait {wait_seconds} seconds before requesting another sign-in code.",
                code="code_recently_sent",
                status_code=429,
            )
        active_codes.update(used_at=now)
        code_row = EmailLoginCode.objects.create(
            customer=locked_customer,
            email=normalized_email,
            purpose=EmailLoginCode.PURPOSE_LOGIN,
            code_hash="",
            expires_at=now + timedelta(minutes=ttl_minutes),
            max_attempts=max_attempts,
            requested_ip=requested_ip,
        )
        code_row.set_code(code)
        code_row.save(update_fields=["code_hash"])
    try:
        _send_login_code_email(customer, code)
    except Exception as exc:
        code_row.delete()
        logger.warning("Could not send ROOMZA email sign-in code for customer %s: %s", customer.pk, exc)
        raise CustomerAccountError(
            "Email sign-in is temporarily unavailable. Please try again in a moment.",
            code="email_delivery_failed",
            status_code=503,
        ) from exc
    return generic


def authenticate_customer_with_email_code(email: str | None, code: str | None) -> Customer:
    normalized_email = normalize_email(email)
    clean_code = str(code or "").strip().replace(" ", "")
    if not clean_code or len(clean_code) != 6 or not clean_code.isdigit():
        raise CustomerAccountError(
            "Enter the 6-digit code sent to your email.",
            code="invalid_code",
            status_code=400,
        )
    if not normalized_email:
        raise CustomerAccountError(
            "Enter the email address that received the sign-in code.",
            code="invalid_email",
            status_code=400,
        )
    now = timezone.now()
    error: CustomerAccountError | None = None
    verified_customer: Customer | None = None
    with transaction.atomic():
        customer = (
            Customer.objects.select_for_update()
            .select_related("user")
            .filter(email__iexact=normalized_email, user__isnull=False)
            .order_by("-updated_at")
            .first()
        )
        if not customer or not customer.user_id or not customer.user.is_active:
            error = CustomerAccountError(
                "That sign-in code is invalid or has expired. Request a new code and try again.",
                code="invalid_code",
                status_code=401,
            )
        else:
            code_row = (
                EmailLoginCode.objects.select_for_update()
                .filter(
                    customer=customer,
                    purpose=EmailLoginCode.PURPOSE_LOGIN,
                    used_at__isnull=True,
                )
                .order_by("-created_at")
                .first()
            )
            if not code_row:
                error = CustomerAccountError(
                    "That sign-in code is invalid or has expired. Request a new code and try again.",
                    code="code_expired",
                    status_code=401,
                )
            elif code_row.expires_at <= now:
                code_row.used_at = now
                code_row.save(update_fields=["used_at"])
                error = CustomerAccountError(
                    "That sign-in code has expired. Request a new code and try again.",
                    code="code_expired",
                    status_code=401,
                )
            elif code_row.attempts >= code_row.max_attempts:
                code_row.used_at = now
                code_row.save(update_fields=["used_at"])
                error = CustomerAccountError(
                    "Too many incorrect attempts. Request a new sign-in code.",
                    code="too_many_attempts",
                    status_code=429,
                )
            elif not code_row.matches_code(clean_code):
                code_row.attempts += 1
                if code_row.attempts >= code_row.max_attempts:
                    code_row.used_at = now
                code_row.save(update_fields=["attempts", "used_at"])
                error = CustomerAccountError(
                    "That sign-in code is incorrect. Check the code and try again.",
                    code="invalid_code",
                    status_code=401,
                )
            else:
                code_row.used_at = now
                code_row.save(update_fields=["used_at"])
                if not customer.email_verified_at:
                    customer.email_verified_at = now
                    customer.save(update_fields=["email_verified_at", "updated_at"])
                verified_customer = customer
    if error is not None:
        raise error
    assert verified_customer is not None
    return verified_customer


def register_user_for_customer(
    customer: Customer,
    *,
    email: str | None,
    password: str | None,
    full_name: str | None = None,
):
    user_model = get_user_model()
    normalized_email = normalize_email(email)
    clean_name = str(full_name or customer.full_name or "").strip()
    password = str(password or "")

    if not normalized_email:
        raise CustomerAccountError(
            "Email is required for your ROOMZA account.",
            code="invalid_email",
            status_code=400,
        )
    if customer.user_id:
        raise CustomerAccountError(
            "A ROOMZA account already exists for this customer. Please log in instead.",
            code="account_exists",
            status_code=409,
        )
    if not password:
        raise CustomerAccountError(
            "Create a password for your ROOMZA account.",
            code="password_required",
            status_code=400,
        )

    username = normalized_email[:150]
    conflict_exists = (
        user_model.objects.filter(Q(username__iexact=username) | Q(email__iexact=normalized_email)).exists()
        or Customer.objects.filter(email__iexact=normalized_email, user__isnull=False)
        .exclude(pk=customer.pk)
        .exists()
    )
    if conflict_exists:
        raise CustomerAccountError(
            "A ROOMZA account already exists for this email. Please log in instead.",
            code="account_exists",
            status_code=409,
        )

    first_name = clean_name[:150]
    last_name = ""
    if " " in clean_name:
        first_name, last_name = clean_name.split(" ", 1)
        first_name = first_name[:150]
        last_name = last_name[:150]
    candidate = user_model(username=username, email=normalized_email, first_name=first_name, last_name=last_name)
    try:
        validate_password(password, user=candidate)
    except DjangoValidationError as exc:
        raise CustomerAccountError(" ".join(exc.messages), code="weak_password", status_code=400) from exc

    try:
        with transaction.atomic():
            user = user_model.objects.create_user(
                username=username,
                email=normalized_email,
                password=password,
                first_name=first_name,
                last_name=last_name,
            )
            customer.user = user
            customer.email = normalized_email
            if clean_name:
                customer.full_name = clean_name[:160]
            customer.save(update_fields=["user", "email", "full_name", "updated_at"])
    except Exception as exc:
        if "UNIQUE" in str(exc).upper() or "unique" in str(exc):
            raise CustomerAccountError(
                "A ROOMZA account already exists for this email. Please log in instead.",
                code="account_exists",
                status_code=409,
            ) from exc
        raise
    return user


def _merge_unlinked_customer(primary: Customer, secondary: Customer) -> Customer:
    if primary.pk == secondary.pk:
        return primary
    if secondary.user_id:
        raise CustomerAccountError(
            "This phone number is linked to a different ROOMZA account.",
            code="account_conflict",
            status_code=409,
        )
    from apps.identity.models import RegistrationSession
    from apps.whatsapp.models import SupportEscalation, WhatsAppConversation

    with transaction.atomic():
        primary_locked = Customer.objects.select_for_update().get(pk=primary.pk)
        secondary_locked = Customer.objects.select_for_update().get(pk=secondary.pk)
        if secondary_locked.user_id:
            raise CustomerAccountError(
                "This phone number is linked to a different ROOMZA account.",
                code="account_conflict",
                status_code=409,
            )
        primary_locked.bookings.update(customer=primary_locked)
        RegistrationSession.objects.filter(customer=secondary_locked).update(customer=primary_locked)
        WhatsAppConversation.objects.filter(customer=secondary_locked).update(customer=primary_locked)
        SupportEscalation.objects.filter(customer=secondary_locked).update(customer=primary_locked)
        if not primary_locked.whatsapp_number and secondary_locked.whatsapp_number:
            primary_locked.whatsapp_number = secondary_locked.whatsapp_number
        if not primary_locked.phone and secondary_locked.phone:
            primary_locked.phone = secondary_locked.phone
        primary_locked.save(update_fields=["whatsapp_number", "phone", "updated_at"])
        secondary_locked.delete()
    return primary_locked


def link_whatsapp_number(customer: Customer, phone: str) -> Customer:
    normalized = normalize_phone(phone)
    if not normalized:
        raise CustomerAccountError("A valid WhatsApp number is required.", code="invalid_phone", status_code=400)
    conflict = find_customer_by_identifier(normalized)
    if conflict and conflict.pk != customer.pk:
        if conflict.user_id:
            raise CustomerAccountError(
                "This WhatsApp number is linked to a different ROOMZA account. Contact support for help.",
                code="account_conflict",
                status_code=409,
            )
        customer = _merge_unlinked_customer(customer, conflict)
    customer.whatsapp_number = normalized
    if not customer.phone:
        customer.phone = normalized
    customer.save(update_fields=["whatsapp_number", "phone", "updated_at"])
    return customer
