"""Customer account helpers shared by website and WhatsApp auth flows."""

from __future__ import annotations

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q

from apps.bookings.models import Customer
from apps.core.phone import normalize_phone, phone_matches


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
