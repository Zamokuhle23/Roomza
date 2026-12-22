"""Business rules for landlords, rental listings, viewings, payments and admin review."""

from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, Sum
from django.utils import timezone

from . import notifications
from .audit import log_rental_audit
from . import contacts
from .fees import (
    _money,
    activate_viewing_fee,
    calculate_listing_fee,
    calculate_refund_entitlement,
    ensure_viewing_finder_fee,
    ensure_viewing_payment_fees,
    ensure_viewing_reservation_fee,
    fee_quote,
    quote_rental_fees,
)
from .models import (
    LandlordIncident,
    LandlordProfile,
    LandlordSettlement,
    RentalApplication,
    RentalAuditLog,
    RentalDispute,
    RentalFee,
    RentalFeeRule,
    RentalLedgerAdjustment,
    RentalPenaltyRule,
    RentalProperty,
    RentalPropertyPhoto,
    RentalRefund,
    RentalSettlementLedger,
    RentalTransaction,
    RentalTransactionAllocation,
    ViewingAppointment,
    ViewingRequest,
)

logger = logging.getLogger("roomza.rentals.services")


class RentalError(Exception):
    def __init__(self, message: str, *, code: str = "rental_error", status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def get_landlord_for_customer(customer: LandlordProfile | None) -> LandlordProfile | None:
    if not customer:
        return None
    return LandlordProfile.objects.select_related("customer", "customer__user").filter(customer=customer).first()


def _require_customer_verified(customer) -> None:
    if not customer or not customer.user_id:
        raise RentalError(
            "A ROOMZA customer account is required. Please sign in or register first.",
            code="customer_account_required",
            status_code=403,
        )
    if not customer.identity_verified:
        raise RentalError(
            "Complete ROOMZA identity verification before using rental bookings, applications or landlord tools.",
            code="identity_verification_required",
            status_code=403,
        )


def _require_landlord_active(landlord: LandlordProfile, *, allow_pending: bool = True) -> None:
    if not landlord:
        raise RentalError(
            "Register as a ROOMZA landlord first.",
            code="landlord_registration_required",
            status_code=403,
        )
    if landlord.status == LandlordProfile.STATUS_SUSPENDED:
        raise RentalError(
            "This landlord account is suspended. Contact ROOMZA support.",
            code="landlord_suspended",
            status_code=403,
        )
    if not allow_pending and landlord.status != LandlordProfile.STATUS_VERIFIED:
        raise RentalError(
            "Landlord verification is still pending ROOMZA review.",
            code="landlord_verification_required",
            status_code=403,
        )
    if not landlord.terms_accepted_at:
        raise RentalError(
            "Accept the ROOMZA landlord terms before managing listings.",
            code="landlord_terms_required",
            status_code=403,
        )


def register_landlord(customer, *, data: dict, actor_user=None) -> LandlordProfile:
    _require_customer_verified(customer)
    terms_accepted = str(data.get("terms_accepted", "")).lower() in ("1", "true", "yes", "on") or data.get("terms_accepted") is True
    if not terms_accepted:
        raise RentalError(
            "You must accept the ROOMZA landlord terms and conditions.",
            code="terms_required",
            status_code=400,
        )
    now = timezone.now()
    with transaction.atomic():
        existing = LandlordProfile.objects.select_for_update().filter(customer=customer).first()
        if existing and existing.status == LandlordProfile.STATUS_SUSPENDED:
            raise RentalError(
                "This landlord account is suspended. Contact ROOMZA support.",
                code="landlord_suspended",
                status_code=403,
            )
        if existing:
            profile = existing
        else:
            profile = LandlordProfile(customer=customer, status=LandlordProfile.STATUS_PENDING)
        profile.business_name = str(data.get("business_name") or profile.business_name or customer.full_name or "")[:160]
        profile.contact_phone = str(data.get("contact_phone") or profile.contact_phone or customer.phone or "")[:40]
        preferred = str(data.get("preferred_contact") or profile.preferred_contact or LandlordProfile.CONTACT_WHATSAPP).upper()
        if preferred not in dict(LandlordProfile.CONTACT_CHOICES):
            preferred = LandlordProfile.CONTACT_WHATSAPP
        profile.preferred_contact = preferred
        profile.terms_version = str(
            data.get("terms_version") or getattr(settings, "RENTAL_LANDLORD_TERMS_VERSION", "2026-01")
        )[:32]
        profile.terms_accepted_at = profile.terms_accepted_at or now
        profile.save()
        log_rental_audit(
            "landlord.registered" if not existing else "landlord.profile_updated",
            actor=actor_user or getattr(customer, "user", None),
            object_type="LandlordProfile",
            object_id=profile.pk,
            message=f"Landlord profile saved for {customer.full_name}.",
            payload={"terms_version": profile.terms_version, "status": profile.status},
        )
    return profile


def recalculate_landlord_reliability(landlord: LandlordProfile) -> LandlordProfile:
    total = max(int(landlord.total_viewing_requests or 0), 0)
    responded = max(int(landlord.responded_viewing_requests or 0), 0)
    missed = max(int(landlord.missed_viewing_responses or 0), 0)
    score = Decimal("100.00")
    if total > 0:
        score = (Decimal(responded) / Decimal(total) * Decimal("100")).quantize(Decimal("0.01"))
    else:
        score = Decimal("100.00") - Decimal(missed) * Decimal("10.00")
    upheld_other = landlord.incidents.filter(status=LandlordIncident.STATUS_UPHELD).exclude(
        incident_type=LandlordIncident.TYPE_MISSED_CONFIRMATION
    ).count()
    score = max(Decimal("0.00"), min(Decimal("100.00"), score - Decimal(upheld_other) * Decimal("10.00")))
    landlord.reliability_score = score
    landlord.save(
        update_fields=[
            "total_viewing_requests",
            "responded_viewing_requests",
            "missed_viewing_responses",
            "successful_rentals",
            "reliability_score",
            "updated_at",
        ]
    )
    return landlord


def _landlord_property(landlord: LandlordProfile, property_id) -> RentalProperty:
    prop = RentalProperty.objects.select_related("landlord", "location").filter(pk=property_id).first()
    if not prop:
        raise RentalError("Rental property not found.", code="property_not_found", status_code=404)
    if prop.landlord_id != landlord.id:
        raise RentalError("You can only manage your own rental properties.", code="forbidden_property", status_code=403)
    return prop


def _fill_landlord_contact_defaults(landlord: LandlordProfile, data: dict) -> dict:
    data = dict(data)
    if not data.get("landlord_contact_phone"):
        data["landlord_contact_phone"] = landlord.contact_phone or landlord.customer.phone or ""
    if not data.get("landlord_contact_whatsapp"):
        data["landlord_contact_whatsapp"] = (
            landlord.contact_phone or landlord.customer.whatsapp_number or landlord.customer.phone or ""
        )
    currency = getattr(settings, "RENTAL_DEFAULT_CURRENCY", "SZL")
    data.setdefault("currency", currency)
    return data


def create_rental_property(landlord: LandlordProfile, *, data: dict, actor_user=None) -> RentalProperty:
    _require_landlord_active(landlord)
    clean = _fill_landlord_contact_defaults(landlord, data)
    if clean.get("ownership_document") is None:
        clean.pop("ownership_document", None)
    with transaction.atomic():
        prop = RentalProperty.objects.create(
            landlord=landlord,
            moderation_status="DRAFT",
            availability_status="AVAILABLE",
            **clean,
        )
        log_rental_audit(
            "property.created",
            actor=actor_user or getattr(landlord.customer, "user", None),
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Landlord created draft rental listing '{prop.title}'.",
        )
    return prop


def update_rental_property(prop: RentalProperty, *, data: dict, actor_user=None, admin=False) -> RentalProperty:
    if not admin:
        _require_landlord_active(prop.landlord)
    mutable_fields = {
        "location",
        "title",
        "description",
        "town",
        "neighbourhood",
        "address_hint",
        "property_type",
        "monthly_rent",
        "currency",
        "bedrooms",
        "bathrooms",
        "furnished",
        "amenities",
        "landlord_contact_phone",
        "landlord_contact_whatsapp",
        "ownership_authorization",
        "ownership_document",
        "featured",
    }
    content_fields = {
        "location",
        "title",
        "description",
        "town",
        "neighbourhood",
        "address_hint",
        "property_type",
        "monthly_rent",
        "currency",
        "bedrooms",
        "bathrooms",
        "furnished",
        "amenities",
        "ownership_authorization",
    }
    clean = {key: value for key, value in data.items() if key in mutable_fields}
    if clean.get("ownership_document") is None:
        clean.pop("ownership_document", None)
    if prop.moderation_status == "ARCHIVED":
        raise RentalError("Archived rental listings cannot be edited.", code="property_archived", status_code=409)
    content_changed = any(key in clean and getattr(prop, key) != value for key, value in clean.items() if key in content_fields)
    with transaction.atomic():
        prop = RentalProperty.objects.select_for_update().select_related("landlord", "location").get(pk=prop.pk)
        for key, value in clean.items():
            setattr(prop, key, value)
        if not admin and content_changed and prop.moderation_status == "APPROVED":
            prop.moderation_status = "PENDING"
            prop.submitted_at = timezone.now()
            prop.approved_at = None
            prop.approved_by = None
            prop.rejection_reason = ""
        elif not admin and content_changed and prop.moderation_status == "REJECTED":
            prop.moderation_status = "DRAFT"
            prop.rejection_reason = ""
        prop.save()
        log_rental_audit(
            "property.updated" if not content_changed or admin else "property.resubmitted_for_moderation",
            actor=actor_user,
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Rental listing '{prop.title}' updated.",
            payload={"moderation_status": prop.moderation_status},
        )
    return prop


def submit_rental_property(prop: RentalProperty, *, actor_user=None) -> RentalProperty:
    _require_landlord_active(prop.landlord)
    with transaction.atomic():
        prop = RentalProperty.objects.select_for_update().select_related("landlord").get(pk=prop.pk)
        if prop.moderation_status == "ARCHIVED":
            raise RentalError("Archived rental listings cannot be submitted.", code="property_archived", status_code=409)
        if prop.moderation_status == "APPROVED":
            raise RentalError("This listing is already approved.", code="already_approved", status_code=409)
        if prop.moderation_status == "PENDING":
            raise RentalError("This listing is already awaiting moderation.", code="already_pending", status_code=409)
        if not prop.description or len(prop.description.strip()) < 20:
            raise RentalError("Add a fuller property description before submitting for moderation.", code="description_required", status_code=400)
        if not prop.photos.exists():
            raise RentalError("Upload at least one property photograph before submitting.", code="photo_required", status_code=400)
        if not (prop.ownership_authorization or prop.ownership_document):
            raise RentalError(
                "Provide ownership/authorisation information before submitting for moderation.",
                code="ownership_authorization_required",
                status_code=400,
            )
        prop.moderation_status = "PENDING"
        prop.rejection_reason = ""
        prop.submitted_at = timezone.now()
        prop.save(update_fields=["moderation_status", "rejection_reason", "submitted_at", "updated_at"])
        log_rental_audit(
            "property.submitted_for_moderation",
            actor=actor_user,
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Listing '{prop.title}' submitted for moderation.",
        )
    return prop


def archive_rental_property(prop: RentalProperty, *, actor_user=None) -> RentalProperty:
    _require_landlord_active(prop.landlord)
    with transaction.atomic():
        prop = RentalProperty.objects.select_for_update().get(pk=prop.pk)
        active_viewings = ViewingRequest.objects.filter(
            rental_property=prop,
            status__in=list(ViewingRequest.ACTIVE_LOCK_STATUSES) + [ViewingRequest.STATUS_VIEWING_RESERVED],
        ).exists()
        if active_viewings:
            raise RentalError(
                "Resolve active viewing requests before archiving this listing.",
                code="active_viewings_exist",
                status_code=409,
            )
        prop.moderation_status = "ARCHIVED"
        prop.availability_status = "UNAVAILABLE"
        prop.archived_at = timezone.now()
        prop.save(update_fields=["moderation_status", "availability_status", "archived_at", "updated_at"])
        log_rental_audit(
            "property.archived",
            actor=actor_user,
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Listing '{prop.title}' archived.",
        )
    return prop


def set_rental_property_availability(prop: RentalProperty, status: str, *, actor_user=None) -> RentalProperty:
    _require_landlord_active(prop.landlord, allow_pending=True)
    allowed = {"AVAILABLE", "UNAVAILABLE", "RENTED"}
    status = str(status or "").upper()
    if status not in allowed:
        raise RentalError(
            "Availability must be AVAILABLE, UNAVAILABLE or RENTED.",
            code="invalid_availability",
            status_code=400,
        )
    with transaction.atomic():
        prop = RentalProperty.objects.select_for_update().get(pk=prop.pk)
        if prop.moderation_status == "ARCHIVED":
            raise RentalError("Archived listings cannot change availability.", code="property_archived", status_code=409)
        prop.availability_status = status
        prop.save(update_fields=["availability_status", "updated_at"])
        log_rental_audit(
            "property.availability_updated",
            actor=actor_user,
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Listing '{prop.title}' availability set to {status}.",
            payload={"status": status},
        )
    return prop


ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


def add_rental_property_photo(
    prop: RentalProperty,
    *,
    image_file=None,
    content_type: str = "",
    external_url: str = "",
    caption: str = "",
    sort_order: int | None = None,
    actor_user=None,
    allow_external: bool = False,
):
    _require_landlord_active(prop.landlord)
    if not image_file and not (allow_external and external_url):
        raise RentalError("Choose a property photograph to upload.", code="photo_required", status_code=400)
    current_count = prop.photos.count()
    max_photos = int(getattr(settings, "RENTAL_MAX_PHOTOS_PER_PROPERTY", 15) or 15)
    if current_count >= max_photos:
        raise RentalError(f"A listing can have at most {max_photos} photographs.", code="photo_limit_reached", status_code=400)
    if image_file:
        ctype = (content_type or getattr(image_file, "content_type", "") or "").lower()
        if ctype not in ALLOWED_IMAGE_TYPES:
            raise RentalError("Property photos must be JPG, PNG or WEBP images.", code="invalid_photo_type", status_code=400)
        size = int(getattr(image_file, "size", 0) or 0)
        max_bytes = int(getattr(settings, "RENTAL_PHOTO_MAX_MB", 8) or 8) * 1024 * 1024
        if size <= 0:
            raise RentalError("The uploaded photo is empty.", code="invalid_photo", status_code=400)
        if size > max_bytes:
            raise RentalError("The property photo exceeds the allowed size.", code="photo_too_large", status_code=400)
    with transaction.atomic():
        prop = RentalProperty.objects.select_for_update().select_related("landlord").get(pk=prop.pk)
        make_primary = not prop.photos.exists()
        if make_primary:
            prop.photos.update(is_primary=False)
        photo = RentalPropertyPhoto(
            property=prop,
            external_url=external_url if allow_external else "",
            caption=str(caption or "")[:200],
            is_primary=make_primary,
            sort_order=sort_order if sort_order is not None else current_count,
            content_type=(content_type or getattr(image_file, "content_type", "") or "")[:80] if image_file else "external",
            file_size=int(getattr(image_file, "size", 0) or 0),
        )
        if image_file:
            photo.image = image_file
        photo.save()
        log_rental_audit(
            "property.photo_added",
            actor=actor_user,
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Photo added to listing '{prop.title}'.",
            payload={"photo_id": photo.pk},
        )
    return photo


def delete_rental_property_photo(prop: RentalProperty, photo_id, *, actor_user=None) -> None:
    _require_landlord_active(prop.landlord)
    with transaction.atomic():
        prop = RentalProperty.objects.select_for_update().get(pk=prop.pk)
        photo = RentalPropertyPhoto.objects.filter(pk=photo_id, property=prop).first()
        if not photo:
            raise RentalError("Property photo not found.", code="photo_not_found", status_code=404)
        was_primary = photo.is_primary
        if photo.image:
            photo.image.delete(save=False)
        photo.delete()
        if was_primary:
            next_photo = prop.photos.first()
            if next_photo:
                next_photo.is_primary = True
                next_photo.save(update_fields=["is_primary"])
        log_rental_audit(
            "property.photo_deleted",
            actor=actor_user,
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Photo removed from listing '{prop.title}'.",
            payload={"photo_id": int(photo_id)},
        )


def _expire_viewing_locked(viewing: ViewingRequest, now) -> bool:
    if viewing.status != ViewingRequest.STATUS_AWAITING_LANDLORD:
        return False
    viewing.status = ViewingRequest.STATUS_EXPIRED
    viewing.expired_at = now
    viewing.save(update_fields=["status", "expired_at", "updated_at"])
    landlord = LandlordProfile.objects.select_for_update().get(pk=viewing.rental_property.landlord_id)
    if notifications.landlord_notification_failed(viewing):
        landlord.total_viewing_requests = max((landlord.total_viewing_requests or 0) - 1, 0)
        recalculate_landlord_reliability(landlord)
        log_rental_audit(
            "viewing.expired_landlord_notification_failed",
            object_type="ViewingRequest",
            object_id=viewing.pk,
            message=(
                f"Viewing request {viewing.reference} expired without landlord notification confirmation; "
                "no reliability penalty or missed-response incident was recorded."
            ),
            payload={
                "landlord_id": landlord.pk,
                "property_id": viewing.rental_property_id,
                "landlord_notification_error": viewing.landlord_notification_error[:500],
            },
        )
        return True
    landlord.missed_viewing_responses = (landlord.missed_viewing_responses or 0) + 1
    recalculate_landlord_reliability(landlord)
    LandlordIncident.objects.create(
        landlord=landlord,
        rental_property=viewing.rental_property,
        viewing_request=viewing,
        incident_type=LandlordIncident.TYPE_MISSED_CONFIRMATION,
        description=(
            f"Landlord did not respond to viewing request {viewing.reference} within the 5-minute window."
        ),
        status=LandlordIncident.STATUS_OPEN,
    )
    log_rental_audit(
        "viewing.expired_no_landlord_response",
        object_type="ViewingRequest",
        object_id=viewing.pk,
        message=f"Viewing request {viewing.reference} expired without a landlord response.",
        payload={"landlord_id": landlord.pk, "property_id": viewing.rental_property_id},
    )
    return True


def reconcile_landlord_notification_failure(viewing_reference: str, error: str = "") -> ViewingRequest | None:
    """Handle a confirmed Meta delivery failure for a landlord availability prompt.

    If the prompt later fails after a request was already penalised, reverse the missed-response
    penalty while preserving the incident and audit history. Safe to call repeatedly.
    """
    now = timezone.now()
    with transaction.atomic():
        viewing = (
            ViewingRequest.objects.select_for_update()
            .select_related("rental_property")
            .filter(reference=str(viewing_reference or "").strip().upper())
            .first()
        )
        if not viewing:
            return None
        error_text = str(error or "").strip()[:1000]
        already_marked = bool(viewing.landlord_notification_error)
        viewing.landlord_notification_error = error_text or "WhatsApp delivery failed for the landlord availability prompt."
        if not viewing.landlord_notified_at:
            viewing.landlord_notified_at = None
        viewing.save(update_fields=["landlord_notification_error", "landlord_notified_at", "updated_at"])
        if already_marked:
            return viewing
        if viewing.status != ViewingRequest.STATUS_EXPIRED:
            log_rental_audit(
                "viewing.landlord_delivery_failure_recorded",
                object_type="ViewingRequest",
                object_id=viewing.pk,
                message=f"Confirmed WhatsApp delivery failure recorded for landlord prompt {viewing.reference}.",
                payload={"error": error_text},
            )
            return viewing
        incident = (
            LandlordIncident.objects.select_for_update()
            .filter(viewing_request=viewing, incident_type=LandlordIncident.TYPE_MISSED_CONFIRMATION)
            .order_by("-created_at")
            .first()
        )
        if incident and incident.status == LandlordIncident.STATUS_OPEN:
            landlord = LandlordProfile.objects.select_for_update().get(pk=viewing.rental_property.landlord_id)
            landlord.missed_viewing_responses = max((landlord.missed_viewing_responses or 0) - 1, 0)
            landlord.total_viewing_requests = max((landlord.total_viewing_requests or 0) - 1, 0)
            incident.status = LandlordIncident.STATUS_DISMISSED
            incident.penalty_amount = Decimal("0.00")
            incident.penalty_note = (
                "Reversed: Meta confirmed the landlord availability prompt failed delivery after the request expired."
            )
            incident.resolved_at = now
            incident.save(update_fields=["status", "penalty_amount", "penalty_note", "resolved_at", "updated_at"])
            recalculate_landlord_reliability(landlord)
            log_rental_audit(
                "viewing.expiry_reversed_delivery_failure",
                object_type="ViewingRequest",
                object_id=viewing.pk,
                message=(
                    f"Missed-response penalty for {viewing.reference} reversed after confirmed WhatsApp delivery failure."
                ),
                payload={"error": error_text, "landlord_id": landlord.pk, "incident_id": incident.pk},
            )
        else:
            log_rental_audit(
                "viewing.landlord_delivery_failure_recorded",
                object_type="ViewingRequest",
                object_id=viewing.pk,
                message=f"Confirmed WhatsApp delivery failure recorded for expired viewing request {viewing.reference}.",
                payload={"error": error_text, "incident_status": incident.status if incident else None},
            )
    return viewing


def expire_overdue_viewing_requests(now=None) -> int:
    now = now or timezone.now()
    ids = list(
        ViewingRequest.objects.filter(
            status=ViewingRequest.STATUS_AWAITING_LANDLORD,
            landlord_response_deadline__lt=now,
        ).values_list("id", flat=True)
    )
    expired: list[ViewingRequest] = []
    for viewing_id in ids:
        with transaction.atomic():
            viewing = (
                ViewingRequest.objects.select_for_update()
                .select_related("tenant", "rental_property", "rental_property__landlord", "rental_property__location")
                .filter(pk=viewing_id)
                .first()
            )
            if not viewing:
                continue
            if _expire_viewing_locked(viewing, now):
                expired.append(viewing)
    for viewing in expired:
        notifications.notify_tenant_viewing_expired(viewing)
    return len(expired)


def create_viewing_request(customer, rental_property: RentalProperty, *, preferred_datetime, actor_user=None):
    _require_customer_verified(customer)
    if timezone.is_naive(preferred_datetime):
        preferred_datetime = timezone.make_aware(preferred_datetime, timezone.get_current_timezone())
    now = timezone.now()
    if preferred_datetime <= now:
        raise RentalError("Choose a viewing date and time in the future.", code="invalid_viewing_time", status_code=400)
    if preferred_datetime > now + timedelta(days=120):
        raise RentalError("Viewing requests can be made up to 120 days ahead.", code="viewing_too_far_ahead", status_code=400)

    expire_overdue_viewing_requests(now)
    try:
        with transaction.atomic():
            prop = (
                RentalProperty.objects.select_for_update()
                .select_related("landlord", "landlord__customer", "location")
                .get(pk=rental_property.pk)
            )
            if not prop.is_public:
                raise RentalError(
                    "This rental property is not currently available for viewing requests.",
                    code="property_unavailable",
                    status_code=409,
                )
            if ViewingRequest.objects.filter(
                rental_property=prop,
                tenant=customer,
                status__in=ViewingRequest.ACTIVE_LOCK_STATUSES,
            ).exists():
                raise RentalError(
                    "You already have an active viewing request for this property.",
                    code="duplicate_viewing_request",
                    status_code=409,
                )
            landlord = LandlordProfile.objects.select_for_update().get(pk=prop.landlord_id)
            if landlord.status == LandlordProfile.STATUS_SUSPENDED:
                raise RentalError("This landlord is currently suspended.", code="landlord_suspended", status_code=409)
            timeout_seconds = max(int(getattr(settings, "RENTAL_VIEWING_RESPONSE_TIMEOUT_SECONDS", 300) or 300), 30)
            viewing = ViewingRequest.objects.create(
                reference="",
                rental_property=prop,
                tenant=customer,
                preferred_datetime=preferred_datetime,
                status=ViewingRequest.STATUS_AWAITING_LANDLORD,
                landlord_response_deadline=now + timedelta(seconds=timeout_seconds),
            )
            prop.viewing_request_count = (prop.viewing_request_count or 0) + 1
            prop.save(update_fields=["viewing_request_count", "updated_at"])
            landlord.total_viewing_requests = (landlord.total_viewing_requests or 0) + 1
            recalculate_landlord_reliability(landlord)
            ensure_viewing_reservation_fee(viewing)
            ensure_viewing_finder_fee(viewing)
            log_rental_audit(
                "viewing.requested",
                actor=actor_user or getattr(customer, "user", None),
                object_type="ViewingRequest",
                object_id=viewing.pk,
                message=f"Viewing requested for {prop.title} ({viewing.reference}).",
                payload={
                    "property_id": prop.pk,
                    "tenant_id": customer.pk,
                    "preferred_datetime": preferred_datetime.isoformat(),
                    "deadline": viewing.landlord_response_deadline.isoformat(),
                },
            )
    except IntegrityError as exc:
        raise RentalError(
            "You already have an active viewing request for this property. Please wait for the landlord response or track the existing request.",
            code="duplicate_viewing_request",
            status_code=409,
        ) from exc
    viewing = (
        ViewingRequest.objects.select_related(
            "tenant", "rental_property", "rental_property__landlord", "reservation_fee"
        ).get(pk=viewing.pk)
    )
    notifications.notify_landlord_availability_request(viewing)
    return viewing


def report_property_unavailable(landlord: LandlordProfile, property_id, *, note: str, viewing_reference: str = "", actor_user=None):
    _require_landlord_active(landlord)
    note = str(note or "").strip()
    if len(note) < 5:
        raise RentalError(
            "Describe why the property is no longer available so ROOMZA can record the incident.",
            code="reason_required",
            status_code=400,
        )
    viewing = None
    with transaction.atomic():
        prop = RentalProperty.objects.select_for_update().select_related("landlord", "landlord__customer", "location").filter(
            pk=property_id, landlord=landlord
        ).first()
        if not prop:
            raise RentalError("Rental property not found for your landlord account.", code="property_not_found", status_code=404)
        if viewing_reference:
            viewing = ViewingRequest.objects.select_related("tenant", "rental_property").filter(
                reference=str(viewing_reference).strip().upper(),
                rental_property=prop,
            ).first()
            if not viewing:
                raise RentalError("Viewing request not found for this property.", code="viewing_not_found", status_code=404)
        prop.availability_status = "UNAVAILABLE"
        prop.save(update_fields=["availability_status", "updated_at"])
        incident = LandlordIncident.objects.create(
            landlord=landlord,
            rental_property=prop,
            viewing_request=viewing,
            incident_type=LandlordIncident.TYPE_CONFIRMED_UNAVAILABLE,
            description=(
                f"Landlord reported property unavailable{' for viewing ' + viewing.reference if viewing else ''}: {note}"
            )[:4000],
            status=LandlordIncident.STATUS_OPEN,
        )
        log_rental_audit(
            "property.reported_unavailable_by_landlord",
            actor=actor_user,
            object_type="LandlordIncident",
            object_id=incident.pk,
            message=f"Landlord reported {prop.title} unavailable; incident recorded for review.",
            payload={"property_id": prop.pk, "viewing_reference": viewing.reference if viewing else "", "note": note[:1000]},
        )
    if viewing:
        notifications.notify_tenant_landlord_reported_unavailable(prop, viewing, note)
    return incident


def _viewing_for_update(reference_or_id):
    qs = ViewingRequest.objects.select_for_update().select_related(
        "tenant",
        "rental_property",
        "rental_property__landlord",
        "rental_property__landlord__customer",
        "rental_property__location",
        "reservation_fee",
    )
    if isinstance(reference_or_id, int) or str(reference_or_id).isdigit():
        viewing = qs.filter(pk=int(reference_or_id)).first()
    else:
        viewing = qs.filter(reference=str(reference_or_id).upper()).first()
    if not viewing:
        raise RentalError("Viewing request not found.", code="viewing_not_found", status_code=404)
    return viewing


def unlock_waived_viewing_if_ready(viewing_or_id, *, actor_user=None):
    now = timezone.now()
    unlocked = False
    with transaction.atomic():
        viewing = _viewing_for_update(viewing_or_id)
        if viewing.status != ViewingRequest.STATUS_LANDLORD_CONFIRMED:
            return viewing
        reservation_fee, finder_fee = contacts.viewing_fee_records(viewing)
        fees = [fee for fee in (reservation_fee, finder_fee) if fee is not None]
        if len(fees) != 2 or not all(fee.status == RentalFee.STATUS_WAIVED for fee in fees):
            return viewing
        viewing.status = ViewingRequest.STATUS_VIEWING_RESERVED
        viewing.reservation_fee_status = RentalFee.STATUS_WAIVED
        viewing.payment_expires_at = None
        viewing.contact_revealed_at = viewing.contact_revealed_at or now
        viewing.save(
            update_fields=[
                "status",
                "reservation_fee_status",
                "payment_expires_at",
                "contact_revealed_at",
                "updated_at",
            ]
        )
        ViewingAppointment.objects.get_or_create(
            viewing_request=viewing,
            defaults={
                "scheduled_for": viewing.preferred_datetime,
                "status": ViewingAppointment.STATUS_SCHEDULED,
                "confirmed_at": now,
                "tenant_notified_at": now,
                "landlord_notified_at": now,
                "reminder_due_at": (
                    viewing.preferred_datetime - timedelta(hours=1)
                    if viewing.preferred_datetime - timedelta(hours=1) > now
                    else None
                ),
            },
        )
        log_rental_audit(
            "viewing.landlord_contact_revealed",
            actor=actor_user,
            object_type="ViewingRequest",
            object_id=viewing.pk,
            message=f"Landlord contact disclosed to tenant because both configured tenant fees are waived for {viewing.reference}.",
            payload={
                "viewing_reference": viewing.reference,
                "tenant_id": viewing.tenant_id,
                "fee_ids": [fee.pk for fee in fees],
                "waived": True,
            },
        )
        unlocked = True
    if unlocked:
        notifications.notify_tenant_viewing_reserved(viewing)
        notifications.notify_landlord_viewing_reserved(viewing)
    return viewing


def respond_to_viewing_request(
    reference_or_id,
    response: str,
    *,
    channel: str = "WHATSAPP",
    note: str = "",
    actor_user=None,
    actor_landlord: LandlordProfile | None = None,
):
    response = str(response or "").upper()
    if response not in dict(ViewingRequest.RESPONSE_CHOICES):
        raise RentalError("Invalid landlord response.", code="invalid_response", status_code=400)
    now = timezone.now()
    outcome = ""
    viewing = None
    fee = None

    with transaction.atomic():
        viewing = _viewing_for_update(reference_or_id)
        locked_property = (
            RentalProperty.objects.select_for_update()
            .select_related("landlord", "landlord__customer", "location")
            .get(pk=viewing.rental_property_id)
        )
        viewing.rental_property = locked_property
        if actor_landlord is not None and viewing.rental_property.landlord_id != actor_landlord.id:
            raise RentalError("You can only respond to viewing requests for your own properties.", code="forbidden_viewing", status_code=403)
        if viewing.status == ViewingRequest.STATUS_EXPIRED:
            outcome = "expired"
        elif viewing.status == ViewingRequest.STATUS_AWAITING_LANDLORD and viewing.landlord_response_deadline < now:
            _expire_viewing_locked(viewing, now)
            outcome = "expired_late"
        elif viewing.status != ViewingRequest.STATUS_AWAITING_LANDLORD:
            if viewing.landlord_response == response and viewing.landlord_responded_at:
                outcome = "already_responded"
            else:
                raise RentalError(
                    "This viewing request has already been resolved and can no longer be changed.",
                    code="viewing_already_resolved",
                    status_code=409,
                )
        else:
            if response == ViewingRequest.RESPONSE_AVAILABLE and not viewing.rental_property.is_public:
                raise RentalError(
                    "This property is not currently available/published. Update its availability in the Landlord Dashboard before confirming availability; do not ask the tenant to pay.",
                    code="property_unavailable",
                    status_code=409,
                )
            landlord = LandlordProfile.objects.select_for_update().get(pk=viewing.rental_property.landlord_id)
            viewing.landlord_responded_at = now
            viewing.landlord_response = response
            viewing.landlord_response_channel = str(channel or "WHATSAPP")[:20]
            viewing.landlord_response_note = str(note or "")[:2000]
            if response == ViewingRequest.RESPONSE_AVAILABLE:
                reservation_fee = ensure_viewing_reservation_fee(viewing)
                finder_fee = ensure_viewing_finder_fee(viewing)
                reservation_fee = activate_viewing_fee(reservation_fee, now=now)
                finder_fee = activate_viewing_fee(finder_fee, now=now)
                fee = reservation_fee
                viewing.reservation_fee = reservation_fee
                viewing.reservation_fee_status = reservation_fee.status
                if reservation_fee.status == RentalFee.STATUS_WAIVED and finder_fee.status == RentalFee.STATUS_WAIVED:
                    viewing.status = ViewingRequest.STATUS_VIEWING_RESERVED
                    viewing.payment_expires_at = None
                    viewing.contact_revealed_at = viewing.contact_revealed_at or now
                    appointment, _ = ViewingAppointment.objects.get_or_create(
                        viewing_request=viewing,
                        defaults={
                            "scheduled_for": viewing.preferred_datetime,
                            "status": ViewingAppointment.STATUS_SCHEDULED,
                            "confirmed_at": now,
                            "tenant_notified_at": now,
                            "landlord_notified_at": now,
                            "reminder_due_at": (
                                viewing.preferred_datetime - timedelta(hours=1)
                                if viewing.preferred_datetime - timedelta(hours=1) > now
                                else None
                            ),
                        },
                    )
                    outcome = "available_waived"
                    log_rental_audit(
                        "viewing.landlord_contact_revealed",
                        actor=actor_user,
                        object_type="ViewingRequest",
                        object_id=viewing.pk,
                        message=f"Landlord contact available to tenant because both configured tenant fees are waived for {viewing.reference}.",
                        payload={
                            "viewing_reference": viewing.reference,
                            "tenant_id": viewing.tenant_id,
                            "fee_ids": [reservation_fee.pk, finder_fee.pk],
                            "waived": True,
                        },
                    )
                else:
                    viewing.status = ViewingRequest.STATUS_LANDLORD_CONFIRMED
                    viewing.payment_expires_at = now + timedelta(
                        minutes=max(int(getattr(settings, "RENTAL_PAYMENT_WINDOW_MINUTES", 30) or 30), 1)
                    )
                    outcome = "available"
            elif response == ViewingRequest.RESPONSE_UNAVAILABLE:
                viewing.status = ViewingRequest.STATUS_LANDLORD_DECLINED
                outcome = "unavailable"
                prop = viewing.rental_property
                if prop.availability_status in ("AVAILABLE", "RESERVED"):
                    prop.availability_status = "UNAVAILABLE"
                    prop.save(update_fields=["availability_status", "updated_at"])
            else:
                viewing.status = ViewingRequest.STATUS_LANDLORD_CONTACT_REQUESTED
                outcome = "contact_me"
            viewing.save()
            landlord.responded_viewing_requests = (landlord.responded_viewing_requests or 0) + 1
            recalculate_landlord_reliability(landlord)
            log_rental_audit(
                f"viewing.landlord_{outcome}",
                actor=actor_user,
                object_type="ViewingRequest",
                object_id=viewing.pk,
                message=f"Landlord responded {response} to viewing request {viewing.reference} via {channel}.",
                payload={"response": response, "channel": channel, "outcome": outcome, "note": str(note or "")[:500]},
            )

    if outcome in ("expired", "expired_late"):
        if outcome == "expired_late":
            notifications.notify_tenant_viewing_expired(viewing)
    elif outcome == "available" and fee is not None:
        notifications.notify_tenant_viewing_available(viewing, fee)
    elif outcome == "available_waived":
        notifications.notify_tenant_viewing_reserved(viewing)
        notifications.notify_landlord_viewing_reserved(viewing)
    elif outcome == "unavailable":
        notifications.notify_tenant_viewing_declined(viewing)
    elif outcome == "contact_me":
        notifications.notify_tenant_viewing_contact_requested(viewing)
    return viewing, outcome


def _create_unsuccessful_refund_request(fee_id: int, *, customer, reason: str, now, actor_user=None):
    fee = (
        RentalFee.objects.select_for_update()
        .select_related("fee_rule", "viewing_request", "rental_property", "landlord", "landlord__customer", "tenant")
        .filter(pk=fee_id)
        .first()
    )
    if not fee or fee.status != RentalFee.STATUS_PAID:
        return None
    open_refund = fee.refunds.filter(
        status__in=[RentalRefund.STATUS_REQUESTED, RentalRefund.STATUS_UNDER_REVIEW, RentalRefund.STATUS_APPROVED]
    ).first()
    if open_refund:
        return None
    remaining = _money(fee.amount - fee.refunded_amount)
    if remaining <= 0:
        return None
    eligible, policy_note = calculate_refund_entitlement(fee, now=now)
    tx = (
        RentalTransaction.objects.filter(
            Q(rental_fee=fee) | Q(allocations__rental_fee=fee),
            status=RentalTransaction.STATUS_SUCCESSFUL,
        )
        .distinct()
        .order_by("-created_at")
        .first()
    )
    refund = RentalRefund.objects.create(
        reference="",
        rental_fee=fee,
        rental_transaction=tx,
        requested_by=customer,
        reason=str(reason or "Unsuccessful viewing / rental outcome.")[:4000],
        status=RentalRefund.STATUS_REQUESTED,
        requested_amount=remaining,
        eligible_amount=eligible,
        currency=fee.currency,
        policy_note=policy_note,
    )
    log_rental_audit(
        "refund.requested_unsuccessful_outcome",
        actor=actor_user or getattr(customer, "user", None),
        object_type="RentalRefund",
        object_id=refund.pk,
        message=f"Refund request created for unearned {fee.get_fee_type_display()} fee #{fee.pk} after unsuccessful outcome.",
        payload={
            "fee_id": fee.pk,
            "eligible_amount": str(eligible),
            "requested_amount": str(remaining),
            "policy_note": policy_note,
        },
    )
    return refund


def _request_unsuccessful_refunds_locked(viewing: ViewingRequest, *, customer, reason: str, now, actor_user=None) -> list[RentalRefund]:
    reservation, finder = contacts.viewing_fee_records(viewing)
    refunds = []
    for fee in (reservation, finder):
        if not fee:
            continue
        refund = _create_unsuccessful_refund_request(
            fee.pk,
            customer=customer,
            reason=reason,
            now=now,
            actor_user=actor_user,
        )
        if refund:
            refunds.append(refund)
    return refunds


def submit_tenant_feedback(customer, reference: str, *, feedback: str, note: str = "", actor_user=None):
    feedback = str(feedback or "").upper()
    if feedback not in ("INTERESTED", "NOT_INTERESTED", "MORE_INFO"):
        raise RentalError("Feedback must be INTERESTED, NOT_INTERESTED or MORE_INFO.", code="invalid_feedback", status_code=400)
    now = timezone.now()
    refunds: list[RentalRefund] = []
    with transaction.atomic():
        viewing = _viewing_for_update(reference)
        if viewing.tenant_id != customer.id:
            raise RentalError("You can only provide feedback on your own viewing requests.", code="forbidden_viewing", status_code=403)
        if viewing.status not in (
            ViewingRequest.STATUS_VIEWING_RESERVED,
            ViewingRequest.STATUS_VIEWING_COMPLETED,
            ViewingRequest.STATUS_TENANT_INTERESTED,
        ):
            raise RentalError(
                "Feedback can be submitted after the viewing is reserved or completed.",
                code="viewing_not_completed",
                status_code=409,
            )
        viewing.completed_at = viewing.completed_at or now
        viewing.tenant_feedback = feedback
        viewing.tenant_feedback_note = str(note or "")[:2000]
        viewing.tenant_feedback_at = now
        if feedback == "INTERESTED":
            viewing.status = ViewingRequest.STATUS_TENANT_INTERESTED
        elif feedback == "NOT_INTERESTED":
            viewing.status = ViewingRequest.STATUS_TENANT_NOT_INTERESTED
        else:
            viewing.status = ViewingRequest.STATUS_VIEWING_COMPLETED
        viewing.save()
        appointment = ViewingAppointment.objects.filter(viewing_request=viewing).first()
        if appointment and appointment.status == ViewingAppointment.STATUS_SCHEDULED:
            appointment.status = ViewingAppointment.STATUS_COMPLETED
            appointment.completed_at = now
            appointment.save(update_fields=["status", "completed_at", "updated_at"])
        if feedback == "NOT_INTERESTED":
            application = RentalApplication.objects.select_for_update().filter(viewing_request=viewing).first()
            if application and application.status not in (
                RentalApplication.STATUS_RENTAL_SUCCESSFUL,
                RentalApplication.STATUS_RENTAL_CANCELLED,
            ):
                application.status = RentalApplication.STATUS_RENTAL_CANCELLED
                application.cancelled_at = now
                application.save(update_fields=["status", "cancelled_at", "updated_at"])
            refunds = _request_unsuccessful_refunds_locked(
                viewing,
                customer=customer,
                reason=f"Tenant did not proceed after viewing: {str(note or 'not interested')[:500]}",
                now=now,
                actor_user=actor_user,
            )
        log_rental_audit(
            "viewing.tenant_feedback",
            actor=actor_user or getattr(customer, "user", None),
            object_type="ViewingRequest",
            object_id=viewing.pk,
            message=f"Tenant recorded viewing feedback {feedback} for {viewing.reference}.",
            payload={
                "feedback": feedback,
                "note": str(note or "")[:500],
                "refund_request_ids": [refund.pk for refund in refunds],
            },
        )
    for refund in refunds:
        notifications.notify_rental_refund_update(refund)
    return viewing


def cancel_viewing_request(customer, reference: str, *, reason: str = "", actor_user=None):
    now = timezone.now()
    refunds: list[RentalRefund] = []
    with transaction.atomic():
        viewing = _viewing_for_update(reference)
        if viewing.tenant_id != customer.id:
            raise RentalError("You can only cancel your own viewing requests.", code="forbidden_viewing", status_code=403)
        cancellable = (
            ViewingRequest.STATUS_AWAITING_LANDLORD,
            ViewingRequest.STATUS_LANDLORD_CONFIRMED,
            ViewingRequest.STATUS_VIEWING_RESERVED,
        )
        if viewing.status not in cancellable:
            raise RentalError(
                "This viewing request can no longer be cancelled online.",
                code="viewing_not_cancellable",
                status_code=409,
            )
        old_status = viewing.status
        if old_status == ViewingRequest.STATUS_AWAITING_LANDLORD:
            landlord = LandlordProfile.objects.select_for_update().get(pk=viewing.rental_property.landlord_id)
            landlord.total_viewing_requests = max((landlord.total_viewing_requests or 0) - 1, 0)
            recalculate_landlord_reliability(landlord)
        if old_status == ViewingRequest.STATUS_LANDLORD_CONFIRMED:
            reservation_fee, finder_fee = contacts.viewing_fee_records(viewing)
            for fee in (reservation_fee, finder_fee):
                if fee and fee.status == RentalFee.STATUS_PAYABLE:
                    locked_fee = RentalFee.objects.select_for_update().get(pk=fee.pk)
                    locked_fee.status = RentalFee.STATUS_CANCELLED
                    locked_fee.save(update_fields=["status", "updated_at"])
            if reservation_fee:
                viewing.reservation_fee_status = RentalFee.STATUS_CANCELLED
        viewing.status = ViewingRequest.STATUS_CANCELLED
        viewing.cancelled_at = now
        viewing.cancel_reason = str(reason or "Cancelled by tenant.")[:2000]
        viewing.save()
        appointment = ViewingAppointment.objects.filter(viewing_request=viewing).first()
        if appointment and appointment.status == ViewingAppointment.STATUS_SCHEDULED:
            appointment.status = ViewingAppointment.STATUS_CANCELLED
            appointment.cancelled_at = now
            appointment.save(update_fields=["status", "cancelled_at", "updated_at"])
        if old_status == ViewingRequest.STATUS_VIEWING_RESERVED:
            refunds = _request_unsuccessful_refunds_locked(
                viewing,
                customer=customer,
                reason=f"Viewing cancelled by tenant after payment: {str(reason or 'cancelled')[:500]}",
                now=now,
                actor_user=actor_user,
            )
        log_rental_audit(
            "viewing.cancelled_by_tenant",
            actor=actor_user or getattr(customer, "user", None),
            object_type="ViewingRequest",
            object_id=viewing.pk,
            message=f"Tenant cancelled viewing request {viewing.reference}.",
            payload={
                "reason": str(reason or "")[:500],
                "previous_status": old_status,
                "refund_request_ids": [refund.pk for refund in refunds],
            },
        )
    for refund in refunds:
        notifications.notify_rental_refund_update(refund)
    return viewing


def submit_rental_application(customer, viewing_reference: str, *, message: str = "", move_in_date=None, actor_user=None):
    now = timezone.now()
    with transaction.atomic():
        viewing = _viewing_for_update(viewing_reference)
        if viewing.tenant_id != customer.id:
            raise RentalError("You can only apply using your own viewing request.", code="forbidden_viewing", status_code=403)
        if viewing.status not in (ViewingRequest.STATUS_TENANT_INTERESTED, ViewingRequest.STATUS_VIEWING_COMPLETED):
            raise RentalError(
                "Indicate that you are interested in renting after the viewing before submitting an application.",
                code="interest_required",
                status_code=409,
            )
        if viewing.status == ViewingRequest.STATUS_VIEWING_COMPLETED and viewing.tenant_feedback != "INTERESTED":
            raise RentalError(
                "Indicate that you are interested in renting after the viewing before submitting an application.",
                code="interest_required",
                status_code=409,
            )
        if hasattr(viewing, "application"):
            raise RentalError(
                f"A rental application already exists for this viewing ({viewing.application.reference}).",
                code="application_exists",
                status_code=409,
            )
        prop = viewing.rental_property
        if prop.availability_status in ("RENTED", "UNAVAILABLE"):
            raise RentalError("This property is no longer accepting applications.", code="property_unavailable", status_code=409)
        if move_in_date is not None and move_in_date < timezone.localdate():
            raise RentalError("Move-in date cannot be in the past.", code="invalid_move_in_date", status_code=400)
        application = RentalApplication.objects.create(
            viewing_request=viewing,
            rental_property=prop,
            tenant=customer,
            status=RentalApplication.STATUS_APPLICATION_SUBMITTED,
            message=str(message or "")[:4000],
            move_in_date=move_in_date,
            tenant_interested_at=viewing.tenant_feedback_at or now,
        )
        viewing.status = ViewingRequest.STATUS_APPLICATION_SUBMITTED
        viewing.save(update_fields=["status", "updated_at"])
        log_rental_audit(
            "rental_application.submitted",
            actor=actor_user or getattr(customer, "user", None),
            object_type="RentalApplication",
            object_id=application.pk,
            message=f"Rental application {application.reference} submitted for {prop.title}.",
            payload={"viewing_reference": viewing.reference},
        )
    notifications.notify_landlord_application_submitted(application)
    notifications.notify_tenant_rental_confirmation_required(application)
    notifications.notify_landlord_rental_confirmation_required(application)
    return application


def ledger_balances(ledger: RentalSettlementLedger) -> dict:
    adjustments = list(ledger.adjustments.all())
    decreases = sum(
        (item.amount for item in adjustments if item.direction == RentalLedgerAdjustment.DIRECTION_DECREASE),
        Decimal("0.00"),
    )
    increases = sum(
        (item.amount for item in adjustments if item.direction == RentalLedgerAdjustment.DIRECTION_INCREASE),
        Decimal("0.00"),
    )
    net_payable = _money(ledger.landlord_payable - decreases + increases)
    settlements = list(ledger.settlements.all())
    settled_total = sum(
        (item.amount for item in settlements if item.status == LandlordSettlement.STATUS_PAID),
        Decimal("0.00"),
    )
    pending_settlements = sum(
        (
            item.amount
            for item in settlements
            if item.status
            in (
                LandlordSettlement.STATUS_PENDING,
                LandlordSettlement.STATUS_APPROVED,
                LandlordSettlement.STATUS_PROCESSING,
            )
        ),
        Decimal("0.00"),
    )
    return {
        "gross_tenant_payment": _money(ledger.gross_tenant_payment),
        "roomza_finder_fee": _money(ledger.roomza_finder_fee),
        "roomza_listing_fee": _money(ledger.roomza_listing_fee),
        "initial_deductions": _money(ledger.other_initial_deductions),
        "adjustment_decreases": _money(decreases),
        "adjustment_increases": _money(increases),
        "net_landlord_payable": net_payable,
        "settled_total": _money(settled_total),
        "pending_settlements": _money(pending_settlements),
        "available_balance": _money(
            max(Decimal("0.00"), net_payable - settled_total - pending_settlements)
        ),
    }


def _ledger_on_hold(ledger: RentalSettlementLedger) -> bool:
    open_dispute = RentalDispute.objects.filter(
        status__in=[RentalDispute.STATUS_OPEN, RentalDispute.STATUS_UNDER_REVIEW]
    ).filter(
        Q(rental_application=ledger.rental_application) | Q(viewing_request=ledger.viewing_request)
    ).exists()
    if open_dispute:
        return True
    return RentalRefund.objects.filter(
        rental_fee__viewing_request=ledger.viewing_request,
        status__in=[
            RentalRefund.STATUS_REQUESTED,
            RentalRefund.STATUS_UNDER_REVIEW,
            RentalRefund.STATUS_APPROVED,
        ],
    ).exists()


def refresh_ledger_status(ledger: RentalSettlementLedger) -> RentalSettlementLedger:
    balances = ledger_balances(ledger)
    if _ledger_on_hold(ledger):
        status = RentalSettlementLedger.STATUS_ON_HOLD
    elif balances["net_landlord_payable"] < 0 or balances["available_balance"] < 0:
        status = RentalSettlementLedger.STATUS_ON_HOLD
    elif balances["net_landlord_payable"] == 0:
        status = RentalSettlementLedger.STATUS_SETTLED
    elif balances["available_balance"] <= 0 and balances["pending_settlements"] > 0:
        status = RentalSettlementLedger.STATUS_SETTLEMENT_PENDING
    elif balances["available_balance"] <= 0:
        status = RentalSettlementLedger.STATUS_SETTLED
    elif balances["settled_total"] > 0:
        status = RentalSettlementLedger.STATUS_PARTIALLY_SETTLED
    elif balances["pending_settlements"] > 0:
        status = RentalSettlementLedger.STATUS_SETTLEMENT_PENDING
    else:
        status = RentalSettlementLedger.STATUS_ELIGIBLE
    if ledger.status != status:
        ledger.status = status
        ledger.save(update_fields=["status", "updated_at"])
    return ledger


def _refresh_ledger_for_viewing(viewing_request_id, *, now=None):
    if not viewing_request_id:
        return None
    ledger = (
        RentalSettlementLedger.objects.select_for_update()
        .filter(viewing_request_id=viewing_request_id)
        .first()
    )
    if ledger:
        refresh_ledger_status(ledger)
    return ledger


def _create_settlement_ledger_locked(application, viewing, now, actor_user=None) -> RentalSettlementLedger:
    existing = (
        RentalSettlementLedger.objects.select_for_update()
        .filter(rental_application=application)
        .first()
    )
    if existing:
        return existing
    reservation, finder = contacts.viewing_fee_records(viewing)
    if not reservation or not finder:
        raise RentalError(
            "Both reservation and finder fees must exist before a rental settlement can be calculated.",
            code="fees_required",
            status_code=409,
        )
    reservation = RentalFee.objects.select_for_update().select_related("fee_rule").get(pk=reservation.pk)
    finder = RentalFee.objects.select_for_update().select_related("fee_rule").get(pk=finder.pk)
    if reservation.status not in (RentalFee.STATUS_PAID, RentalFee.STATUS_WAIVED) or finder.status not in (
        RentalFee.STATUS_PAID,
        RentalFee.STATUS_WAIVED,
    ):
        raise RentalError(
            "Tenant rental confirmation requires both the reservation fee and finder's fee to be verified paid (or waived).",
            code="payment_required",
            status_code=409,
        )
    prop = RentalProperty.objects.select_related("landlord", "landlord__customer", "location").get(pk=application.rental_property_id)
    reservation_collected = reservation.amount if reservation.status == RentalFee.STATUS_PAID else Decimal("0.00")
    finder_collected = finder.amount if finder.status == RentalFee.STATUS_PAID else Decimal("0.00")
    gross = _money(reservation_collected + finder_collected)
    roomza_finder_fee = _money(finder_collected)
    listing = calculate_listing_fee(prop)
    roomza_listing_fee = _money(listing["amount"])
    prior_refunds = _money(reservation.refunded_amount + finder.refunded_amount)
    landlord_payable = max(
        Decimal("0.00"),
        _money(gross - roomza_finder_fee - roomza_listing_fee - prior_refunds),
    )
    if finder.status == RentalFee.STATUS_PAID:
        finder.earned_at = finder.earned_at or now
        finder.save(update_fields=["earned_at", "updated_at"])
    ledger = RentalSettlementLedger.objects.create(
        rental_application=application,
        viewing_request=viewing,
        tenant=application.tenant,
        landlord=prop.landlord,
        rental_property=prop,
        reservation_fee_collected=_money(reservation_collected),
        finder_fee_collected=_money(finder_collected),
        gross_tenant_payment=gross,
        roomza_finder_fee=roomza_finder_fee,
        roomza_listing_fee=roomza_listing_fee,
        other_initial_deductions=prior_refunds,
        landlord_payable=landlord_payable,
        currency=reservation.currency,
        status=RentalSettlementLedger.STATUS_ELIGIBLE,
        tenant_confirmed_at=now,
        eligible_at=now,
        calculation_payload={
            "reservation_fee_id": reservation.pk,
            "reservation_fee_status": reservation.status,
            "reservation_fee_amount": str(reservation.amount),
            "finder_fee_id": finder.pk,
            "finder_fee_status": finder.status,
            "finder_fee_amount": str(finder.amount),
            "roomza_finder_fee": str(roomza_finder_fee),
            "listing_fee_rule_id": listing["rule"].pk if listing["rule"] else None,
            "roomza_listing_fee": str(roomza_listing_fee),
            "listing_fee_description": listing["description"],
            "prior_tenant_refunds": str(prior_refunds),
            "formula": "landlord_payable = gross_tenant_payment - roomza_finder_fee - roomza_listing_fee - other_authorised_deductions",
            "landlord_payable": str(landlord_payable),
        },
    )
    refresh_ledger_status(ledger)
    log_rental_audit(
        "settlement_ledger.created",
        actor=actor_user,
        object_type="RentalSettlementLedger",
        object_id=ledger.pk,
        message=f"Settlement ledger {ledger.pk} created after tenant confirmation for {application.reference}.",
        payload={
            "application_reference": application.reference,
            "gross_tenant_payment": str(gross),
            "roomza_finder_fee": str(roomza_finder_fee),
            "roomza_listing_fee": str(roomza_listing_fee),
            "landlord_payable": str(landlord_payable),
            "currency": ledger.currency,
        },
    )
    return ledger


def create_ledger_adjustment(
    ledger_id: int,
    *,
    admin_user,
    direction: str,
    amount,
    kind: str = RentalLedgerAdjustment.KIND_OTHER,
    reason: str = "",
    reference: str = "",
) -> RentalLedgerAdjustment:
    direction = str(direction or "").upper()
    kind = str(kind or RentalLedgerAdjustment.KIND_OTHER).upper()
    if direction not in dict(RentalLedgerAdjustment.DIRECTION_CHOICES):
        raise RentalError("Adjustment direction must be DECREASE or INCREASE.", code="invalid_direction", status_code=400)
    if kind not in dict(RentalLedgerAdjustment.KIND_CHOICES):
        raise RentalError("Invalid adjustment kind.", code="invalid_kind", status_code=400)
    try:
        clean_amount = _money(amount)
    except Exception as exc:
        raise RentalError("Adjustment amount is invalid.", code="invalid_amount", status_code=400) from exc
    if clean_amount <= 0:
        raise RentalError("Adjustment amount must be greater than zero.", code="invalid_amount", status_code=400)
    reason = str(reason or "").strip()
    if len(reason) < 5:
        raise RentalError("Describe the reason for this financial adjustment.", code="reason_required", status_code=400)
    now = timezone.now()
    with transaction.atomic():
        ledger = RentalSettlementLedger.objects.select_for_update().select_related("landlord", "rental_application").filter(pk=ledger_id).first()
        if not ledger:
            raise RentalError("Rental settlement ledger not found.", code="ledger_not_found", status_code=404)
        balances = ledger_balances(ledger)
        if direction == RentalLedgerAdjustment.DIRECTION_DECREASE and clean_amount > max(Decimal("0.00"), balances["available_balance"]):
            raise RentalError(
                f"Adjustment exceeds the available unsettled landlord balance of {balances['available_balance']} {ledger.currency}.",
                code="adjustment_exceeds_available",
                status_code=409,
            )
        adjustment = RentalLedgerAdjustment.objects.create(
            ledger=ledger,
            direction=direction,
            kind=kind,
            amount=clean_amount,
            reason=reason[:4000],
            reference=str(reference or "")[:160],
            created_by=admin_user,
        )
        refresh_ledger_status(ledger)
        log_rental_audit(
            "settlement_ledger.adjustment_created",
            actor=admin_user,
            object_type="RentalLedgerAdjustment",
            object_id=adjustment.pk,
            message=f"{direction} adjustment of {clean_amount} recorded on ledger #{ledger.pk}.",
            payload={
                "ledger_id": ledger.pk,
                "direction": direction,
                "kind": kind,
                "amount": str(clean_amount),
                "reason": reason[:1000],
                "reference": adjustment.reference,
            },
        )
    return adjustment


def confirm_rental_completion(
    application_id,
    *,
    role: str,
    customer=None,
    actor_user=None,
    evidence_note: str = "",
):
    role = str(role or "").upper()
    if role not in ("TENANT", "LANDLORD"):
        raise RentalError("Rental completion must be confirmed by the tenant or landlord.", code="invalid_role", status_code=400)
    now = timezone.now()
    notification_success = False
    reminder_notifications = False
    ledger = None
    with transaction.atomic():
        application = (
            RentalApplication.objects.select_for_update()
            .select_related(
                "rental_property",
                "rental_property__landlord",
                "rental_property__landlord__customer",
                "tenant",
                "viewing_request",
            )
            .filter(pk=application_id)
            .first()
        )
        if not application:
            raise RentalError("Rental application not found.", code="application_not_found", status_code=404)
        if role == "TENANT":
            if customer is None or application.tenant_id != customer.id:
                raise RentalError("You can only confirm your own rental application.", code="forbidden_application", status_code=403)
        else:
            if customer is None or application.rental_property.landlord.customer_id != customer.id:
                raise RentalError("You can only record completion for applications on your own properties.", code="forbidden_application", status_code=403)
        if application.status == RentalApplication.STATUS_RENTAL_SUCCESSFUL:
            return application
        if application.status in (RentalApplication.STATUS_RENTAL_CANCELLED, RentalApplication.STATUS_DISPUTED):
            raise RentalError(
                "This rental application is cancelled or disputed and cannot be completed.",
                code="application_not_active",
                status_code=409,
            )
        evidence = str(evidence_note or "").strip()[:4000]
        if role == "LANDLORD":
            application.landlord_completion_confirmed_at = application.landlord_completion_confirmed_at or now
            if evidence:
                application.landlord_completion_note = evidence
            application.status = RentalApplication.STATUS_AGREEMENT_PENDING
            application.save(
                update_fields=[
                    "landlord_completion_confirmed_at",
                    "landlord_completion_note",
                    "status",
                    "updated_at",
                ]
            )
            viewing = ViewingRequest.objects.select_for_update().get(pk=application.viewing_request_id)
            if viewing.status not in (
                ViewingRequest.STATUS_AGREEMENT_PENDING,
                ViewingRequest.STATUS_RENTAL_SUCCESSFUL,
            ):
                viewing.status = ViewingRequest.STATUS_AGREEMENT_PENDING
                viewing.save(update_fields=["status", "updated_at"])
            log_rental_audit(
                "rental_application.landlord_confirmation_recorded",
                actor=actor_user,
                object_type="RentalApplication",
                object_id=application.pk,
                message=(
                    f"Landlord recorded rental completion for {application.reference}; waiting for the tenant to "
                    "confirm the rental outcome before any settlement is calculated."
                ),
                payload={"role": "LANDLORD", "evidence_note": evidence, "landlord_only_no_success": True},
            )
            reminder_notifications = True
        else:
            viewing = ViewingRequest.objects.select_for_update().select_related("rental_property").get(
                pk=application.viewing_request_id
            )
            if not contacts.viewing_payment_complete(viewing):
                raise RentalError(
                    "Only the tenant can confirm a successful rental, and only after the verified reservation and finder's fee payment has unlocked the viewing.",
                    code="payment_required",
                    status_code=409,
                )
            application.tenant_completion_confirmed_at = application.tenant_completion_confirmed_at or now
            if evidence:
                application.tenant_completion_note = evidence
            application.status = RentalApplication.STATUS_RENTAL_SUCCESSFUL
            application.completed_at = now
            application.save(
                update_fields=[
                    "tenant_completion_confirmed_at",
                    "tenant_completion_note",
                    "status",
                    "completed_at",
                    "updated_at",
                ]
            )
            viewing.status = ViewingRequest.STATUS_RENTAL_SUCCESSFUL
            viewing.completed_at = viewing.completed_at or now
            viewing.save(update_fields=["status", "completed_at", "updated_at"])
            prop = RentalProperty.objects.select_for_update().select_related("landlord").get(pk=application.rental_property_id)
            prop.successful_rental_count = (prop.successful_rental_count or 0) + 1
            if getattr(settings, "RENTAL_MARK_PROPERTY_RENTED_ON_SUCCESS", True):
                prop.availability_status = "RENTED"
            prop.save(update_fields=["successful_rental_count", "availability_status", "updated_at"])
            landlord = LandlordProfile.objects.select_for_update().get(pk=prop.landlord_id)
            landlord.successful_rentals = (landlord.successful_rentals or 0) + 1
            landlord.save(update_fields=["successful_rentals", "updated_at"])
            ledger = _create_settlement_ledger_locked(application, viewing, now, actor_user=actor_user)
            log_rental_audit(
                "rental.successful",
                actor=actor_user,
                object_type="RentalApplication",
                object_id=application.pk,
                message=f"Tenant confirmed rental application {application.reference} as successful; settlement ledger calculated.",
                payload={
                    "role": "TENANT",
                    "tenant_completion_note": application.tenant_completion_note,
                    "landlord_completion_note": application.landlord_completion_note,
                    "ledger_id": ledger.pk,
                    "gross_tenant_payment": str(ledger.gross_tenant_payment),
                    "roomza_finder_fee": str(ledger.roomza_finder_fee),
                    "roomza_listing_fee": str(ledger.roomza_listing_fee),
                    "landlord_payable": str(ledger.landlord_payable),
                    "property_id": prop.pk,
                },
            )
            notification_success = True
    application = (
        RentalApplication.objects.select_related(
            "rental_property", "rental_property__landlord", "tenant", "viewing_request"
        )
        .prefetch_related("fees")
        .get(pk=application.pk)
    )
    if reminder_notifications:
        notifications.notify_tenant_rental_confirmation_required(application)
        notifications.notify_landlord_rental_confirmation_required(application)
    if notification_success and ledger is not None:
        notifications.notify_tenant_rental_success(application, ledger=ledger)
        notifications.notify_landlord_rental_success(application, ledger=ledger)
    return application


def cancel_rental_application(
    application_id,
    *,
    actor_role: str,
    customer=None,
    reason: str = "",
    actor_user=None,
):
    actor_role = str(actor_role or "").upper()
    if actor_role not in ("TENANT", "LANDLORD", "ADMIN"):
        raise RentalError("Invalid cancellation role.", code="invalid_role", status_code=400)
    now = timezone.now()
    refunds: list[RentalRefund] = []
    with transaction.atomic():
        application = (
            RentalApplication.objects.select_for_update()
            .select_related("rental_property", "rental_property__landlord", "tenant", "viewing_request")
            .filter(pk=application_id)
            .first()
        )
        if not application:
            raise RentalError("Rental application not found.", code="application_not_found", status_code=404)
        if actor_role == "TENANT" and (customer is None or application.tenant_id != customer.id):
            raise RentalError("You can only cancel your own rental application.", code="forbidden_application", status_code=403)
        if actor_role == "LANDLORD" and (customer is None or application.rental_property.landlord.customer_id != customer.id):
            raise RentalError("You can only cancel applications for your own properties.", code="forbidden_application", status_code=403)
        if application.status not in (RentalApplication.STATUS_APPLICATION_SUBMITTED, RentalApplication.STATUS_AGREEMENT_PENDING):
            raise RentalError("This rental application cannot be cancelled in its current state.", code="application_not_cancellable", status_code=409)
        application.status = RentalApplication.STATUS_RENTAL_CANCELLED
        application.cancelled_at = now
        application.save(update_fields=["status", "cancelled_at", "updated_at"])
        viewing = ViewingRequest.objects.select_for_update().get(pk=application.viewing_request_id)
        viewing.status = ViewingRequest.STATUS_RENTAL_CANCELLED
        viewing.cancelled_at = now
        viewing.cancel_reason = str(reason or f"Cancelled by {actor_role.lower()}.")[:2000]
        viewing.save(update_fields=["status", "cancelled_at", "cancel_reason", "updated_at"])
        if not RentalSettlementLedger.objects.filter(viewing_request=viewing).exists():
            refunds = _request_unsuccessful_refunds_locked(
                viewing,
                customer=application.tenant,
                reason=f"Rental application cancelled ({actor_role.lower()}): {str(reason or 'cancelled')[:500]}",
                now=now,
                actor_user=actor_user,
            )
        log_rental_audit(
            "rental_application.cancelled",
            actor=actor_user,
            object_type="RentalApplication",
            object_id=application.pk,
            message=f"Rental application {application.reference} cancelled by {actor_role.lower()}.",
            payload={
                "reason": str(reason or "")[:500],
                "refund_request_ids": [refund.pk for refund in refunds],
            },
        )
    for refund in refunds:
        notifications.notify_rental_refund_update(refund)
    return application


def request_rental_refund(customer, *, fee_id, reason: str, actor_user=None):
    reason = str(reason or "").strip()
    if len(reason) < 5:
        raise RentalError("Please describe the reason for the refund request.", code="reason_required", status_code=400)
    now = timezone.now()
    with transaction.atomic():
        fee = RentalFee.objects.select_for_update().select_related(
            "rental_property", "landlord", "landlord__customer", "tenant", "viewing_request", "fee_rule"
        ).filter(pk=fee_id).first()
        if not fee:
            raise RentalError("Rental fee not found.", code="fee_not_found", status_code=404)
        if fee.payer_customer is None or fee.payer_customer.pk != customer.pk:
            raise RentalError("You can only request a refund for a fee you paid.", code="forbidden_refund", status_code=403)
        if fee.status != RentalFee.STATUS_PAID:
            raise RentalError("Only paid rental fees can be refunded.", code="fee_not_paid", status_code=409)
        open_refund = fee.refunds.filter(
            status__in=[RentalRefund.STATUS_REQUESTED, RentalRefund.STATUS_UNDER_REVIEW, RentalRefund.STATUS_APPROVED]
        ).first()
        if open_refund:
            raise RentalError(
                f"A refund request is already open for this fee ({open_refund.reference}).",
                code="refund_exists",
                status_code=409,
            )
        eligible, policy_note = calculate_refund_entitlement(fee, now=now)
        tx = fee.transactions.filter(status=RentalTransaction.STATUS_SUCCESSFUL).order_by("-created_at").first()
        remaining = _money(fee.amount - fee.refunded_amount)
        refund = RentalRefund.objects.create(
            reference="",
            rental_fee=fee,
            rental_transaction=tx,
            requested_by=customer,
            reason=reason[:4000],
            status=RentalRefund.STATUS_REQUESTED,
            requested_amount=remaining,
            eligible_amount=eligible,
            currency=fee.currency,
            policy_note=policy_note,
        )
        ledger = _refresh_ledger_for_viewing(fee.viewing_request_id)
        log_rental_audit(
            "refund.requested",
            actor=actor_user or getattr(customer, "user", None),
            object_type="RentalRefund",
            object_id=refund.pk,
            message=f"Refund requested for fee #{fee.pk} ({fee.fee_type}).",
            payload={
                "fee_id": fee.pk,
                "eligible_amount": str(eligible),
                "policy_note": policy_note,
                "settlement_ledger_id": ledger.pk if ledger else None,
            },
        )
    notifications.notify_rental_refund_update(refund)
    return refund


def review_rental_refund(refund_id, *, admin_user, decision: str, approved_amount=None, note: str = ""):
    decision = str(decision or "").upper()
    if decision not in ("APPROVE", "REJECT"):
        raise RentalError("Decision must be APPROVE or REJECT.", code="invalid_decision", status_code=400)
    now = timezone.now()
    with transaction.atomic():
        refund = RentalRefund.objects.select_for_update().select_related("rental_fee").filter(pk=refund_id).first()
        if not refund:
            raise RentalError("Refund request not found.", code="refund_not_found", status_code=404)
        if refund.status not in (RentalRefund.STATUS_REQUESTED, RentalRefund.STATUS_UNDER_REVIEW):
            raise RentalError("This refund request has already been reviewed.", code="refund_already_reviewed", status_code=409)
        if decision == "REJECT":
            refund.status = RentalRefund.STATUS_REJECTED
            refund.approved_amount = Decimal("0.00")
            refund.decision_note = str(note or "")[:4000]
            refund.reviewed_by = admin_user
            refund.reviewed_at = now
            refund.save(update_fields=["status", "approved_amount", "decision_note", "reviewed_by", "reviewed_at", "updated_at"])
            _refresh_ledger_for_viewing(refund.rental_fee.viewing_request_id)
            log_rental_audit(
                "refund.rejected",
                actor=admin_user,
                object_type="RentalRefund",
                object_id=refund.pk,
                message=f"Refund request {refund.reference} rejected.",
                payload={"note": refund.decision_note, "fee_id": refund.rental_fee_id},
            )
        else:
            fee = RentalFee.objects.select_for_update().get(pk=refund.rental_fee_id)
            max_refundable = _money(fee.amount - fee.refunded_amount)
            if approved_amount is None:
                amount = min(refund.eligible_amount, max_refundable)
            else:
                try:
                    amount = _money(approved_amount)
                except Exception as exc:
                    raise RentalError("Approved amount is invalid.", code="invalid_amount", status_code=400) from exc
            if amount <= 0:
                raise RentalError(
                    "No eligible refund amount was calculated. Reject the request or explicitly approve a discretionary amount.",
                    code="no_eligible_amount",
                    status_code=400,
                )
            if amount > max_refundable:
                raise RentalError(
                    f"Approved amount cannot exceed the remaining paid amount of {max_refundable}.",
                    code="refund_amount_exceeds_paid",
                    status_code=400,
                )
            refund.status = RentalRefund.STATUS_APPROVED
            refund.approved_amount = amount
            refund.decision_note = str(note or "")[:4000]
            refund.reviewed_by = admin_user
            refund.reviewed_at = now
            refund.save(update_fields=["status", "approved_amount", "decision_note", "reviewed_by", "reviewed_at", "updated_at"])
            _refresh_ledger_for_viewing(fee.viewing_request_id)
            log_rental_audit(
                "refund.approved",
                actor=admin_user,
                object_type="RentalRefund",
                object_id=refund.pk,
                message=f"Refund request {refund.reference} approved for {amount} {refund.currency}.",
                payload={
                    "note": refund.decision_note,
                    "eligible_amount": str(refund.eligible_amount),
                    "approved_amount": str(amount),
                    "fee_id": fee.pk,
                },
            )
    notifications.notify_rental_refund_update(refund)
    return refund


def complete_rental_refund(refund_id, *, admin_user, manual_reference: str = "", provider_reference: str = "", note: str = ""):
    manual_reference = str(manual_reference or "").strip()
    provider_reference = str(provider_reference or "").strip()
    if not manual_reference and not provider_reference:
        raise RentalError(
            "Provide a manual refund reference or provider reference before marking a refund processed.",
            code="refund_reference_required",
            status_code=400,
        )
    now = timezone.now()
    with transaction.atomic():
        refund = RentalRefund.objects.select_for_update().select_related("rental_fee").filter(pk=refund_id).first()
        if not refund:
            raise RentalError("Refund request not found.", code="refund_not_found", status_code=404)
        if refund.status != RentalRefund.STATUS_APPROVED:
            raise RentalError("Only approved refunds can be marked processed.", code="refund_not_approved", status_code=409)
        fee = RentalFee.objects.select_for_update().get(pk=refund.rental_fee_id)
        if refund.approved_amount > _money(fee.amount - fee.refunded_amount):
            raise RentalError("Refund amount exceeds the remaining paid fee.", code="refund_amount_exceeds_paid", status_code=400)
        refund.status = RentalRefund.STATUS_PROCESSED
        refund.manual_reference = manual_reference[:160]
        refund.provider_reference = provider_reference[:160]
        if note:
            refund.decision_note = f"{refund.decision_note}\n{str(note)[:2000]}".strip()[:4000]
        refund.processed_by = admin_user
        refund.processed_at = now
        refund.save()
        fee.refunded_amount = _money(fee.refunded_amount + refund.approved_amount)
        if fee.refunded_amount >= fee.amount:
            fee.status = RentalFee.STATUS_REFUNDED
        fee.save(update_fields=["refunded_amount", "status", "updated_at"])
        ledger = (
            RentalSettlementLedger.objects.select_for_update()
            .filter(viewing_request_id=fee.viewing_request_id)
            .first()
            if fee.viewing_request_id
            else None
        )
        ledger_adjustment = None
        if ledger:
            ledger_adjustment, _created = RentalLedgerAdjustment.objects.get_or_create(
                source_refund=refund,
                defaults={
                    "ledger": ledger,
                    "direction": RentalLedgerAdjustment.DIRECTION_DECREASE,
                    "kind": RentalLedgerAdjustment.KIND_REFUND,
                    "amount": refund.approved_amount,
                    "reason": f"Processed tenant refund {refund.reference}: {refund.reason}"[:4000],
                    "reference": refund.manual_reference or refund.reference,
                    "created_by": admin_user,
                },
            )
            refresh_ledger_status(ledger)
            log_rental_audit(
                "settlement_ledger.refund_adjustment_recorded",
                actor=admin_user,
                object_type="RentalLedgerAdjustment",
                object_id=ledger_adjustment.pk,
                message=f"Processed refund {refund.reference} recorded as a deduction on settlement ledger #{ledger.pk}.",
                payload={
                    "ledger_id": ledger.pk,
                    "refund_id": refund.pk,
                    "amount": str(refund.approved_amount),
                    "ledger_status": ledger.status,
                },
            )
        if fee.fee_type == RentalFeeRule.FEE_VIEWING_RESERVATION and fee.viewing_request_id:
            viewing = ViewingRequest.objects.select_for_update().get(pk=fee.viewing_request_id)
            if viewing.status not in (
                ViewingRequest.STATUS_RENTAL_SUCCESSFUL,
                ViewingRequest.STATUS_CANCELLED,
                ViewingRequest.STATUS_RENTAL_CANCELLED,
            ):
                viewing.status = ViewingRequest.STATUS_CANCELLED
                viewing.cancelled_at = viewing.cancelled_at or now
                viewing.cancel_reason = "Viewing reservation cancelled following an approved refund."
                viewing.save(update_fields=["status", "cancelled_at", "cancel_reason", "updated_at"])
            appointment = ViewingAppointment.objects.filter(viewing_request=viewing).first()
            if appointment and appointment.status == ViewingAppointment.STATUS_SCHEDULED:
                appointment.status = ViewingAppointment.STATUS_CANCELLED
                appointment.cancelled_at = now
                appointment.save(update_fields=["status", "cancelled_at", "updated_at"])
        log_rental_audit(
            "refund.processed",
            actor=admin_user,
            object_type="RentalRefund",
            object_id=refund.pk,
            message=f"Refund {refund.reference} marked processed manually; no automatic payout was made.",
            payload={
                "approved_amount": str(refund.approved_amount),
                "manual_reference": refund.manual_reference,
                "provider_reference": refund.provider_reference,
                "fee_id": fee.pk,
            },
        )
    notifications.notify_rental_refund_update(refund)
    return refund


def create_landlord_settlement(admin_user, *, data: dict):
    try:
        amount = _money(data.get("amount"))
    except Exception as exc:
        raise RentalError("Settlement amount is invalid.", code="invalid_amount", status_code=400) from exc
    if amount <= 0:
        raise RentalError("Settlement amount must be greater than zero.", code="invalid_amount", status_code=400)
    idempotency_key = str(data.get("idempotency_key") or "").strip() or None
    if data.get("ledger_id") not in (None, ""):
        with transaction.atomic():
            pre_ledger = (
                RentalSettlementLedger.objects.select_for_update()
                .filter(pk=data["ledger_id"])
                .first()
            )
            if pre_ledger:
                refresh_ledger_status(pre_ledger)
    with transaction.atomic():
        ledger = None
        if data.get("ledger_id") not in (None, ""):
            ledger = (
                RentalSettlementLedger.objects.select_for_update()
                .select_related("landlord", "landlord__customer", "rental_property", "rental_application")
                .filter(pk=data["ledger_id"])
                .first()
            )
            if not ledger:
                raise RentalError("Rental settlement ledger not found.", code="ledger_not_found", status_code=404)
        else:
            candidates = (
                RentalSettlementLedger.objects.select_for_update()
                .select_related("landlord", "landlord__customer", "rental_property", "rental_application")
                .filter(status__in=[RentalSettlementLedger.STATUS_ELIGIBLE, RentalSettlementLedger.STATUS_PARTIALLY_SETTLED])
                .order_by("eligible_at")
            )
            if data.get("landlord_id") not in (None, ""):
                candidates = candidates.filter(landlord_id=data["landlord_id"])
            if data.get("rental_property_id") not in (None, ""):
                candidates = candidates.filter(rental_property_id=data["rental_property_id"])
            ledger = next((row for row in candidates if ledger_balances(row)["available_balance"] > 0), None)
            if not ledger:
                raise RentalError(
                    "No eligible unsettled landlord payable balance was found. Tenant confirmation is required before settlement.",
                    code="no_eligible_ledger",
                    status_code=409,
                )
        if data.get("landlord_id") not in (None, "") and int(data["landlord_id"]) != ledger.landlord_id:
            raise RentalError("Ledger does not belong to that landlord.", code="ledger_mismatch", status_code=409)
        if data.get("rental_property_id") not in (None, "") and int(data["rental_property_id"]) != ledger.rental_property_id:
            raise RentalError("Ledger does not belong to that property.", code="ledger_mismatch", status_code=409)
        if idempotency_key:
            existing = LandlordSettlement.objects.filter(idempotency_key=idempotency_key).first()
            if existing:
                if existing.ledger_id != ledger.pk:
                    raise RentalError(
                        "This settlement idempotency key was already used for another ledger.",
                        code="idempotency_conflict",
                        status_code=409,
                    )
                return existing
        refresh_ledger_status(ledger)
        if ledger.status == RentalSettlementLedger.STATUS_ON_HOLD:
            raise RentalError(
                "This settlement ledger is on hold due to a pending dispute or refund review and cannot be settled.",
                code="ledger_on_hold",
                status_code=409,
            )
        balances = ledger_balances(ledger)
        available = balances["available_balance"]
        if available <= 0:
            raise RentalError(
                "No available unsettled landlord balance remains for this ledger.",
                code="no_available_balance",
                status_code=409,
            )
        if amount > available:
            raise RentalError(
                f"Settlement amount {amount} exceeds the available landlord payable balance of {available} {ledger.currency}. "
                "Pending and completed settlements cannot be exceeded.",
                code="settlement_exceeds_available",
                status_code=409,
            )
        landlord = ledger.landlord
        rental_fee = None
        if data.get("rental_fee_id"):
            rental_fee = RentalFee.objects.filter(pk=data["rental_fee_id"], landlord=landlord).first()
            if not rental_fee:
                raise RentalError("Fee does not belong to this landlord.", code="fee_not_found", status_code=404)
        settlement = LandlordSettlement.objects.create(
            reference="",
            landlord=landlord,
            rental_property=ledger.rental_property,
            rental_fee=rental_fee,
            ledger=ledger,
            idempotency_key=idempotency_key,
            amount=amount,
            currency=ledger.currency,
            status=LandlordSettlement.STATUS_PENDING,
            period_start=data.get("period_start"),
            period_end=data.get("period_end"),
            payout_phone=str(data.get("payout_phone") or landlord.contact_phone or landlord.customer.phone or "")[:40],
            notes=str(data.get("notes") or "")[:4000],
            created_by=admin_user,
        )
        refresh_ledger_status(ledger)
        log_rental_audit(
            "settlement.created",
            actor=admin_user,
            object_type="LandlordSettlement",
            object_id=settlement.pk,
            message=f"Manual landlord settlement {settlement.reference} recorded as pending against settlement ledger #{ledger.pk}.",
            payload={
                "landlord_id": landlord.pk,
                "ledger_id": ledger.pk,
                "amount": str(amount),
                "currency": settlement.currency,
                "available_before": str(available),
                "available_after": str(ledger_balances(ledger)["available_balance"]),
                "idempotency_key": idempotency_key,
            },
        )
    return settlement


def update_landlord_settlement(settlement_id, *, admin_user, status: str, manual_reference: str = "", note: str = ""):
    status = str(status or "").upper()
    allowed = {
        LandlordSettlement.STATUS_PENDING: {LandlordSettlement.STATUS_APPROVED, LandlordSettlement.STATUS_CANCELLED},
        LandlordSettlement.STATUS_APPROVED: {LandlordSettlement.STATUS_PROCESSING, LandlordSettlement.STATUS_PAID, LandlordSettlement.STATUS_CANCELLED},
        LandlordSettlement.STATUS_PROCESSING: {LandlordSettlement.STATUS_PAID, LandlordSettlement.STATUS_FAILED},
    }
    now = timezone.now()
    manual_reference = str(manual_reference or "").strip()
    pre_ledger_id = (
        LandlordSettlement.objects.filter(pk=settlement_id)
        .values_list("ledger_id", flat=True)
        .first()
    )
    if pre_ledger_id:
        with transaction.atomic():
            pre_ledger = (
                RentalSettlementLedger.objects.select_for_update()
                .filter(pk=pre_ledger_id)
                .first()
            )
            if pre_ledger:
                refresh_ledger_status(pre_ledger)
    with transaction.atomic():
        settlement = LandlordSettlement.objects.select_for_update().select_related("landlord", "landlord__customer").filter(pk=settlement_id).first()
        if not settlement:
            raise RentalError("Landlord settlement not found.", code="settlement_not_found", status_code=404)
        if status not in allowed.get(settlement.status, set()):
            raise RentalError(
                f"Cannot change settlement from {settlement.status} to {status}.",
                code="invalid_settlement_transition",
                status_code=409,
            )
        ledger = None
        if settlement.ledger_id:
            ledger = RentalSettlementLedger.objects.select_for_update().filter(pk=settlement.ledger_id).first()
            if ledger:
                refresh_ledger_status(ledger)
                if status in (
                    LandlordSettlement.STATUS_APPROVED,
                    LandlordSettlement.STATUS_PROCESSING,
                    LandlordSettlement.STATUS_PAID,
                ) and ledger.status == RentalSettlementLedger.STATUS_ON_HOLD:
                    raise RentalError(
                        "This settlement ledger is on hold due to a pending dispute or refund review; resolve the hold before approving or paying the settlement.",
                        code="ledger_on_hold",
                        status_code=409,
                    )
        if status == LandlordSettlement.STATUS_PAID and not manual_reference:
            raise RentalError(
                "Record the manual payout/bank reference before marking a settlement paid.",
                code="settlement_reference_required",
                status_code=400,
            )
        previous = settlement.status
        settlement.status = status
        if status == LandlordSettlement.STATUS_APPROVED:
            settlement.approved_by = admin_user
            settlement.approved_at = now
        if note:
            settlement.notes = f"{settlement.notes}\n{str(note)[:2000]}".strip()[:4000]
        if status == LandlordSettlement.STATUS_PAID:
            settlement.processed_by = admin_user
            settlement.processed_at = now
            settlement.manual_reference = manual_reference[:160]
        if status in (LandlordSettlement.STATUS_FAILED, LandlordSettlement.STATUS_CANCELLED):
            settlement.processed_by = admin_user
            settlement.processed_at = now
        settlement.save()
        if ledger:
            refresh_ledger_status(ledger)
        log_rental_audit(
            "settlement.status_updated",
            actor=admin_user,
            object_type="LandlordSettlement",
            object_id=settlement.pk,
            message=f"Landlord settlement {settlement.reference} changed from {previous} to {status} manually.",
            payload={
                "previous_status": previous,
                "status": status,
                "manual_reference": settlement.manual_reference,
                "ledger_id": settlement.ledger_id,
                "ledger_status": ledger.status if ledger else None,
                "note": str(note or "")[:500],
            },
        )
    notifications.notify_landlord_settlement_update(settlement)
    return settlement


def review_landlord_incident(
    incident_id,
    *,
    admin_user,
    decision: str,
    rule_id=None,
    penalty_amount=None,
    note: str = "",
    contract_confirmation: bool = False,
):
    decision = str(decision or "").upper()
    if decision not in ("UPHOLD", "DISMISS"):
        raise RentalError("Decision must be UPHOLD or DISMISS.", code="invalid_decision", status_code=400)
    now = timezone.now()
    with transaction.atomic():
        incident = (
            LandlordIncident.objects.select_for_update()
            .select_related("landlord", "rental_property", "viewing_request")
            .filter(pk=incident_id)
            .first()
        )
        if not incident:
            raise RentalError("Landlord incident not found.", code="incident_not_found", status_code=404)
        if incident.status not in (LandlordIncident.STATUS_OPEN, LandlordIncident.STATUS_UNDER_REVIEW):
            raise RentalError("This incident has already been resolved.", code="incident_already_resolved", status_code=409)
        if decision == "DISMISS":
            incident.status = LandlordIncident.STATUS_DISMISSED
            incident.penalty_amount = Decimal("0.00")
            incident.penalty_note = str(note or "")[:4000]
            incident.resolved_by = admin_user
            incident.resolved_at = now
            incident.save(update_fields=["status", "penalty_amount", "penalty_note", "resolved_by", "resolved_at", "updated_at"])
            recalculate_landlord_reliability(incident.landlord)
            log_rental_audit(
                "incident.dismissed",
                actor=admin_user,
                object_type="LandlordIncident",
                object_id=incident.pk,
                message=f"Landlord incident #{incident.pk} dismissed.",
                payload={"note": incident.penalty_note},
            )
        else:
            rule = None
            if rule_id:
                rule = RentalPenaltyRule.objects.filter(pk=rule_id, is_active=True).first()
                if not rule:
                    raise RentalError("Penalty rule not found or inactive.", code="penalty_rule_not_found", status_code=404)
            amount = Decimal("0.00")
            if rule is not None:
                if rule.amount_type == RentalPenaltyRule.AMOUNT_PERCENTAGE:
                    monthly_rent = incident.rental_property.monthly_rent if incident.rental_property_id else Decimal("0.00")
                    amount = _money(monthly_rent * rule.percentage / Decimal("100"))
                else:
                    amount = _money(rule.fixed_amount)
            elif penalty_amount is not None:
                try:
                    amount = _money(penalty_amount)
                except Exception as exc:
                    raise RentalError("Penalty amount is invalid.", code="invalid_amount", status_code=400) from exc
            if amount < 0:
                raise RentalError("Penalty amount cannot be negative.", code="invalid_amount", status_code=400)
            requires_contract = (rule is None or rule.requires_contract_confirmation)
            if amount > 0 and requires_contract and not contract_confirmation:
                raise RentalError(
                    "Confirm that the agreed landlord contract authorises this penalty before applying it.",
                    code="contract_confirmation_required",
                    status_code=409,
                )
            incident.status = LandlordIncident.STATUS_UPHELD
            incident.penalty_rule = rule
            incident.penalty_amount = amount
            incident.penalty_note = str(note or "")[:4000]
            incident.resolved_by = admin_user
            incident.resolved_at = now
            incident.save()
            recalculate_landlord_reliability(incident.landlord)
            log_rental_audit(
                "incident.upheld",
                actor=admin_user,
                object_type="LandlordIncident",
                object_id=incident.pk,
                message=f"Landlord incident #{incident.pk} upheld; penalty recorded {incident.penalty_currency} {amount}.",
                payload={
                    "note": incident.penalty_note,
                    "rule_id": rule.pk if rule else None,
                    "penalty_amount": str(amount),
                    "contract_confirmation": bool(contract_confirmation),
                },
            )
    return incident


def create_rental_dispute(customer, *, data: dict, actor_user=None):
    property_id = data.get("rental_property_id")
    viewing_id = data.get("viewing_request_id")
    application_id = data.get("rental_application_id")
    description = str(data.get("description") or "").strip()
    category = str(data.get("category") or RentalDispute.CATEGORY_OTHER).upper()
    if category not in dict(RentalDispute.CATEGORY_CHOICES):
        raise RentalError("Invalid dispute category.", code="invalid_category", status_code=400)
    if len(description) < 10:
        raise RentalError("Please describe the dispute in more detail.", code="description_required", status_code=400)
    now = timezone.now()
    with transaction.atomic():
        viewing = None
        application = None
        if application_id:
            application = RentalApplication.objects.select_related("rental_property", "rental_property__landlord", "tenant", "viewing_request").filter(pk=application_id).first()
            if not application:
                raise RentalError("Rental application not found.", code="application_not_found", status_code=404)
            viewing = application.viewing_request
            prop = application.rental_property
        elif viewing_id:
            viewing = ViewingRequest.objects.select_related("rental_property", "rental_property__landlord", "tenant").filter(pk=viewing_id).first()
            if not viewing:
                raise RentalError("Viewing request not found.", code="viewing_not_found", status_code=404)
            prop = viewing.rental_property
        else:
            prop = RentalProperty.objects.select_related("landlord", "landlord__customer").filter(pk=property_id).first()
            if not prop:
                raise RentalError("Rental property not found.", code="property_not_found", status_code=404)
        is_tenant = bool((viewing and viewing.tenant_id == customer.id) or (application and application.tenant_id == customer.id))
        is_landlord = prop.landlord.customer_id == customer.id
        if not is_tenant and not is_landlord:
            raise RentalError("You can only raise a dispute for your own viewing, application or property.", code="forbidden_dispute", status_code=403)
        role = RentalDispute.ROLE_LANDLORD if is_landlord and not is_tenant else RentalDispute.ROLE_TENANT
        dispute = RentalDispute.objects.create(
            reference="",
            raised_by=customer,
            raised_by_role=role,
            landlord=prop.landlord,
            rental_property=prop,
            viewing_request=viewing,
            rental_application=application,
            category=category,
            description=description[:4000],
            status=RentalDispute.STATUS_OPEN,
        )
        if viewing:
            viewing.status = ViewingRequest.STATUS_DISPUTED
            viewing.save(update_fields=["status", "updated_at"])
        if application and application.status != RentalApplication.STATUS_RENTAL_CANCELLED:
            application.status = RentalApplication.STATUS_DISPUTED
            application.disputed_at = now
            application.save(update_fields=["status", "disputed_at", "updated_at"])
        ledger_query = Q(viewing_request=viewing) if viewing else Q(rental_application=application)
        held_ledger = (
            RentalSettlementLedger.objects.select_for_update().filter(ledger_query).first()
            if (viewing or application)
            else None
        )
        if held_ledger:
            refresh_ledger_status(held_ledger)
        log_rental_audit(
            "dispute.created",
            actor=actor_user or getattr(customer, "user", None),
            object_type="RentalDispute",
            object_id=dispute.pk,
            message=f"Rental dispute {dispute.reference} opened ({category}).",
            payload={"property_id": prop.pk, "role": role},
        )
    return dispute


def resolve_rental_dispute(
    dispute_id,
    *,
    admin_user,
    decision: str,
    note: str = "",
    refund_id=None,
    incident_id=None,
):
    decision = str(decision or "").upper()
    if decision not in ("RESOLVE", "REJECT"):
        raise RentalError("Decision must be RESOLVE or REJECT.", code="invalid_decision", status_code=400)
    if not str(note or "").strip():
        raise RentalError("Resolution note is required.", code="note_required", status_code=400)
    now = timezone.now()
    with transaction.atomic():
        dispute = RentalDispute.objects.select_for_update().select_related("landlord", "rental_property").filter(pk=dispute_id).first()
        if not dispute:
            raise RentalError("Rental dispute not found.", code="dispute_not_found", status_code=404)
        if dispute.status in (RentalDispute.STATUS_RESOLVED, RentalDispute.STATUS_REJECTED):
            raise RentalError("This dispute is already resolved.", code="dispute_already_resolved", status_code=409)
        if refund_id:
            refund = RentalRefund.objects.filter(pk=refund_id).first()
            if not refund:
                raise RentalError("Linked refund not found.", code="refund_not_found", status_code=404)
            dispute.refund = refund
        if incident_id:
            incident = LandlordIncident.objects.filter(pk=incident_id, landlord=dispute.landlord).first()
            if not incident:
                raise RentalError("Linked landlord incident not found.", code="incident_not_found", status_code=404)
            dispute.incident = incident
        dispute.status = RentalDispute.STATUS_RESOLVED if decision == "RESOLVE" else RentalDispute.STATUS_REJECTED
        dispute.resolution_note = str(note)[:4000]
        dispute.resolved_by = admin_user
        dispute.resolved_at = now
        dispute.save()
        ledger_query = (
            Q(viewing_request=dispute.viewing_request)
            if dispute.viewing_request_id
            else Q(rental_application=dispute.rental_application)
        )
        held_ledger = (
            RentalSettlementLedger.objects.select_for_update().filter(ledger_query).first()
            if (dispute.viewing_request_id or dispute.rental_application_id)
            else None
        )
        if held_ledger:
            refresh_ledger_status(held_ledger)
        log_rental_audit(
            f"dispute.{dispute.status.lower()}",
            actor=admin_user,
            object_type="RentalDispute",
            object_id=dispute.pk,
            message=f"Rental dispute {dispute.reference} {dispute.status.lower()}.",
            payload={
                "note": dispute.resolution_note,
                "refund_id": dispute.refund_id,
                "incident_id": dispute.incident_id,
            },
        )
    return dispute


def approve_rental_property(property_id, *, admin_user, note: str = "", featured=None):
    now = timezone.now()
    with transaction.atomic():
        prop = (
            RentalProperty.objects.select_for_update()
            .select_related("landlord", "landlord__customer")
            .filter(pk=property_id)
            .first()
        )
        if not prop:
            raise RentalError("Rental property not found.", code="property_not_found", status_code=404)
        if prop.moderation_status == "ARCHIVED":
            raise RentalError("Archived listings cannot be approved.", code="property_archived", status_code=409)
        if prop.landlord.status == LandlordProfile.STATUS_SUSPENDED:
            raise RentalError("Cannot approve a listing for a suspended landlord.", code="landlord_suspended", status_code=409)
        if prop.landlord.status != LandlordProfile.STATUS_VERIFIED:
            raise RentalError(
                "Verify the landlord profile in the Landlords section before approving and publishing their listing.",
                code="landlord_verification_required",
                status_code=409,
            )
        if not prop.photos.exists():
            raise RentalError("A listing needs at least one photograph before approval.", code="photo_required", status_code=400)
        prop.moderation_status = "APPROVED"
        prop.approved_at = now
        prop.approved_by = admin_user
        prop.submitted_at = prop.submitted_at or now
        prop.rejection_reason = ""
        if featured is not None:
            prop.featured = bool(featured)
        prop.save()
        log_rental_audit(
            "property.approved",
            actor=admin_user,
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Rental listing '{prop.title}' approved and published without any upfront listing fee.",
            payload={
                "note": str(note or "")[:500],
                "published": prop.is_public,
                "listing_fee_upfront": False,
            },
        )
    notifications.notify_landlord_listing_status(prop, "APPROVED", note)
    return prop


def request_property_evidence(property_id, *, admin_user, note: str):
    note = str(note or "").strip()
    if len(note) < 5:
        raise RentalError(
            "Describe what additional ownership or authority evidence is required.",
            code="reason_required",
            status_code=400,
        )
    now = timezone.now()
    with transaction.atomic():
        prop = RentalProperty.objects.select_for_update().select_related("landlord", "landlord__customer").filter(pk=property_id).first()
        if not prop:
            raise RentalError("Rental property not found.", code="property_not_found", status_code=404)
        prop.evidence_requested_at = now
        prop.evidence_request_note = note[:4000]
        prop.save(update_fields=["evidence_requested_at", "evidence_request_note", "updated_at"])
        log_rental_audit(
            "property.evidence_requested",
            actor=admin_user,
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Administrator requested additional ownership/authority evidence for '{prop.title}'.",
            payload={"note": prop.evidence_request_note},
        )
    notifications.notify_landlord_evidence_requested(prop, note)
    return prop


def reject_rental_property(property_id, *, admin_user, reason: str):
    reason = str(reason or "").strip()
    if not reason:
        raise RentalError("A rejection reason is required.", code="reason_required", status_code=400)
    with transaction.atomic():
        prop = RentalProperty.objects.select_for_update().select_related("landlord", "landlord__customer").filter(pk=property_id).first()
        if not prop:
            raise RentalError("Rental property not found.", code="property_not_found", status_code=404)
        if prop.moderation_status == "ARCHIVED":
            raise RentalError("Archived listings cannot be rejected.", code="property_archived", status_code=409)
        prop.moderation_status = "REJECTED"
        prop.rejection_reason = reason[:2000]
        prop.approved_at = None
        prop.approved_by = None
        prop.save(update_fields=["moderation_status", "rejection_reason", "approved_at", "approved_by", "updated_at"])
        log_rental_audit(
            "property.rejected",
            actor=admin_user,
            object_type="RentalProperty",
            object_id=prop.pk,
            message=f"Rental listing '{prop.title}' rejected.",
            payload={"reason": prop.rejection_reason},
        )
    notifications.notify_landlord_listing_status(prop, "REJECTED", reason)
    return prop


def verify_landlord(landlord_id, *, admin_user, note: str = ""):
    now = timezone.now()
    with transaction.atomic():
        landlord = LandlordProfile.objects.select_for_update().select_related("customer").filter(pk=landlord_id).first()
        if not landlord:
            raise RentalError("Landlord not found.", code="landlord_not_found", status_code=404)
        if landlord.status == LandlordProfile.STATUS_SUSPENDED:
            raise RentalError("Reinstate the suspended landlord before verifying.", code="landlord_suspended", status_code=409)
        landlord.status = LandlordProfile.STATUS_VERIFIED
        landlord.verified_at = landlord.verified_at or now
        landlord.verified_by = admin_user
        landlord.verification_note = str(note or "")[:2000]
        landlord.save()
        log_rental_audit(
            "landlord.verified",
            actor=admin_user,
            object_type="LandlordProfile",
            object_id=landlord.pk,
            message=f"Landlord profile #{landlord.pk} verified.",
            payload={"note": landlord.verification_note},
        )
    return landlord


def suspend_landlord(landlord_id, *, admin_user, reason: str):
    reason = str(reason or "").strip()
    if not reason:
        raise RentalError("A suspension reason is required.", code="reason_required", status_code=400)
    now = timezone.now()
    with transaction.atomic():
        landlord = LandlordProfile.objects.select_for_update().select_related("customer").filter(pk=landlord_id).first()
        if not landlord:
            raise RentalError("Landlord not found.", code="landlord_not_found", status_code=404)
        if landlord.status == LandlordProfile.STATUS_SUSPENDED:
            return landlord
        landlord.status = LandlordProfile.STATUS_SUSPENDED
        landlord.suspended_at = now
        landlord.suspended_reason = reason[:2000]
        landlord.save(update_fields=["status", "suspended_at", "suspended_reason", "updated_at"])
        affected_props = RentalProperty.objects.filter(
            landlord=landlord, availability_status__in=["AVAILABLE", "RESERVED"], archived_at__isnull=True
        )
        affected_prop_ids = list(affected_props.values_list("id", flat=True))
        affected_props.update(availability_status="UNAVAILABLE", updated_at=now)
        active_requests = ViewingRequest.objects.select_for_update().filter(
            rental_property__landlord=landlord,
            status__in=list(ViewingRequest.ACTIVE_LOCK_STATUSES),
        )
        cancelled_ids = []
        for viewing in active_requests.select_related("rental_property"):
            viewing.status = ViewingRequest.STATUS_CANCELLED
            viewing.cancelled_at = now
            viewing.cancel_reason = "Landlord suspended by ROOMZA pending review."
            viewing.save(update_fields=["status", "cancelled_at", "cancel_reason", "updated_at"])
            cancelled_ids.append(viewing.pk)
        log_rental_audit(
            "landlord.suspended",
            actor=admin_user,
            object_type="LandlordProfile",
            object_id=landlord.pk,
            message=f"Landlord profile #{landlord.pk} suspended.",
            payload={
                "reason": landlord.suspended_reason,
                "properties_made_unavailable": affected_prop_ids,
                "viewing_requests_cancelled": cancelled_ids,
            },
        )
    return landlord


def reinstate_landlord(landlord_id, *, admin_user, note: str = ""):
    now = timezone.now()
    with transaction.atomic():
        landlord = LandlordProfile.objects.select_for_update().select_related("customer").filter(pk=landlord_id).first()
        if not landlord:
            raise RentalError("Landlord not found.", code="landlord_not_found", status_code=404)
        if landlord.status != LandlordProfile.STATUS_SUSPENDED:
            raise RentalError("Only suspended landlords can be reinstated.", code="landlord_not_suspended", status_code=409)
        landlord.status = LandlordProfile.STATUS_VERIFIED
        landlord.reinstated_at = now
        landlord.verification_note = f"{landlord.verification_note}\n{str(note or 'Reinstated by ROOMZA.')[:2000]}".strip()[:2000]
        landlord.save(update_fields=["status", "reinstated_at", "verification_note", "updated_at"])
        log_rental_audit(
            "landlord.reinstated",
            actor=admin_user,
            object_type="LandlordProfile",
            object_id=landlord.pk,
            message=f"Landlord profile #{landlord.pk} reinstated.",
            payload={"note": str(note or "")[:500]},
        )
    return landlord


def landlord_dashboard(landlord: LandlordProfile) -> dict:
    properties = list(
        RentalProperty.objects.filter(landlord=landlord)
        .select_related("location")
        .prefetch_related("photos", "fees")
        .order_by("-created_at")
    )
    viewings = ViewingRequest.objects.filter(rental_property__landlord=landlord)
    confirmed_viewings = ViewingAppointment.objects.filter(
        viewing_request__rental_property__landlord=landlord,
        status__in=[ViewingAppointment.STATUS_SCHEDULED, ViewingAppointment.STATUS_COMPLETED],
    ).count()
    successful_rentals = RentalApplication.objects.filter(
        rental_property__landlord=landlord, status=RentalApplication.STATUS_RENTAL_SUCCESSFUL
    ).count()
    outstanding_fees = RentalFee.objects.filter(
        landlord=landlord, payable_by=RentalFee.PAYABLE_BY_LANDLORD, status=RentalFee.STATUS_PAYABLE
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    fee_summaries = {}
    for prop in properties:
        fee_summaries[prop.pk] = [
            fee_quote(ft, prop)
            for ft in (
                RentalFeeRule.FEE_VIEWING_RESERVATION,
                RentalFeeRule.FEE_TENANT_FINDER,
                RentalFeeRule.FEE_LANDLORD_LISTING,
            )
        ]
    return {
        "landlord": landlord,
        "counts": {
            "total_properties": len(properties),
            "active_properties": sum(1 for p in properties if p.is_public),
            "pending_listings": sum(1 for p in properties if p.moderation_status == "PENDING"),
            "rented_properties": sum(1 for p in properties if p.availability_status == "RENTED"),
            "viewing_requests": viewings.count(),
            "pending_viewing_requests": viewings.filter(status=ViewingRequest.STATUS_AWAITING_LANDLORD).count(),
            "confirmed_viewings": confirmed_viewings,
            "successful_rentals": successful_rentals,
            "outstanding_fees": str(_money(outstanding_fees)),
        },
        "response_history": {
            "total_requested": landlord.total_viewing_requests,
            "responded": landlord.responded_viewing_requests,
            "missed": landlord.missed_viewing_responses,
            "response_rate": str(landlord.response_rate),
            "reliability_score": str(landlord.reliability_score),
        },
        "property_performance": [
            {
                "property_id": p.pk,
                "title": p.title,
                "slug": p.slug,
                "moderation_status": p.moderation_status,
                "availability_status": p.availability_status,
                "is_public": p.is_public,
                "view_count": p.view_count,
                "viewing_request_count": p.viewing_request_count,
                "successful_rental_count": p.successful_rental_count,
                "fee_quotes": fee_summaries.get(p.pk, []),
            }
            for p in properties
        ],
    }


def admin_rental_overview() -> dict:
    properties = RentalProperty.objects.all()
    viewings = ViewingRequest.objects.all()
    applications = RentalApplication.objects.all()
    fees = RentalFee.objects.all()
    refunds = RentalRefund.objects.all()
    settlements = LandlordSettlement.objects.all()
    revenue = rental_revenue_report()
    return {
        "properties": {
            "total": properties.count(),
            "pending": properties.filter(moderation_status="PENDING").count(),
            "approved": properties.filter(moderation_status="APPROVED").count(),
            "rejected": properties.filter(moderation_status="REJECTED").count(),
            "archived": properties.filter(moderation_status="ARCHIVED").count(),
            "rented": properties.filter(availability_status="RENTED").count(),
        },
        "landlords": {
            "total": LandlordProfile.objects.count(),
            "pending": LandlordProfile.objects.filter(status=LandlordProfile.STATUS_PENDING).count(),
            "verified": LandlordProfile.objects.filter(status=LandlordProfile.STATUS_VERIFIED).count(),
            "suspended": LandlordProfile.objects.filter(status=LandlordProfile.STATUS_SUSPENDED).count(),
        },
        "viewings": {
            "total": viewings.count(),
            "awaiting_landlord": viewings.filter(status=ViewingRequest.STATUS_AWAITING_LANDLORD).count(),
            "awaiting_payment": viewings.filter(status=ViewingRequest.STATUS_LANDLORD_CONFIRMED).count(),
            "reserved": viewings.filter(status=ViewingRequest.STATUS_VIEWING_RESERVED).count(),
            "expired_no_response": viewings.filter(status=ViewingRequest.STATUS_EXPIRED).count(),
            "declined": viewings.filter(status=ViewingRequest.STATUS_LANDLORD_DECLINED).count(),
            "cancelled": viewings.filter(status=ViewingRequest.STATUS_CANCELLED).count(),
        },
        "applications": {
            "total": applications.count(),
            "successful": applications.filter(status=RentalApplication.STATUS_RENTAL_SUCCESSFUL).count(),
            "pending": applications.filter(status__in=[RentalApplication.STATUS_APPLICATION_SUBMITTED, RentalApplication.STATUS_AGREEMENT_PENDING]).count(),
            "pending_tenant_confirmation": applications.filter(
                status__in=[RentalApplication.STATUS_APPLICATION_SUBMITTED, RentalApplication.STATUS_AGREEMENT_PENDING],
                tenant_completion_confirmed_at__isnull=True,
            ).count(),
            "tenant_confirmed_successful": applications.filter(tenant_completion_confirmed_at__isnull=False).count(),
            "unsuccessful_or_cancelled": applications.filter(status=RentalApplication.STATUS_RENTAL_CANCELLED).count(),
            "disputed": applications.filter(status=RentalApplication.STATUS_DISPUTED).count(),
        },
        "viewing_outcomes": {
            "successful": viewings.filter(status=ViewingRequest.STATUS_RENTAL_SUCCESSFUL).count(),
            "tenant_not_interested": viewings.filter(status=ViewingRequest.STATUS_TENANT_NOT_INTERESTED).count(),
            "cancelled_after_reservation": viewings.filter(status__in=[ViewingRequest.STATUS_CANCELLED, ViewingRequest.STATUS_RENTAL_CANCELLED]).count(),
        },
        "finance": {
            "outstanding_fees": str(_money(fees.filter(status=RentalFee.STATUS_PAYABLE).aggregate(total=Sum("amount"))["total"] or Decimal("0.00"))),
            "paid_fees": fees.filter(paid_at__isnull=False).count(),
            "open_refunds": refunds.filter(status__in=[RentalRefund.STATUS_REQUESTED, RentalRefund.STATUS_UNDER_REVIEW, RentalRefund.STATUS_APPROVED]).count(),
            "pending_settlements": settlements.filter(status__in=[LandlordSettlement.STATUS_PENDING, LandlordSettlement.STATUS_APPROVED, LandlordSettlement.STATUS_PROCESSING]).count(),
            "ledgers_on_hold": RentalSettlementLedger.objects.filter(status=RentalSettlementLedger.STATUS_ON_HOLD).count(),
            "eligible_ledgers": RentalSettlementLedger.objects.filter(status__in=[RentalSettlementLedger.STATUS_ELIGIBLE, RentalSettlementLedger.STATUS_PARTIALLY_SETTLED]).count(),
        },
        "revenue": revenue,
    }


def rental_revenue_report() -> dict:
    tenant_fees = RentalFee.objects.filter(
        fee_type__in=[RentalFeeRule.FEE_VIEWING_RESERVATION, RentalFeeRule.FEE_TENANT_FINDER],
        paid_at__isnull=False,
    )
    reservation_collected = (
        tenant_fees.filter(fee_type=RentalFeeRule.FEE_VIEWING_RESERVATION).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    finder_collected = (
        tenant_fees.filter(fee_type=RentalFeeRule.FEE_TENANT_FINDER).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    gross = _money(reservation_collected + finder_collected)
    refunded = _money(tenant_fees.aggregate(total=Sum("refunded_amount"))["total"] or Decimal("0.00"))
    net_collected = _money(gross - refunded)
    fees = tenant_fees
    by_type = []
    for fee_type, label in RentalFeeRule.FEE_TYPE_CHOICES:
        subset = fees.filter(fee_type=fee_type)
        type_gross = subset.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        type_refunded = subset.aggregate(total=Sum("refunded_amount"))["total"] or Decimal("0.00")
        by_type.append(
            {
                "fee_type": fee_type,
                "label": label,
                "gross_collected": str(_money(type_gross)),
                "refunded": str(_money(type_refunded)),
                "net_collected": str(_money(type_gross - type_refunded)),
                "paid_count": subset.count(),
                "outstanding": str(
                    _money(
                        RentalFee.objects.filter(fee_type=fee_type, status=RentalFee.STATUS_PAYABLE).aggregate(total=Sum("amount"))["total"]
                        or Decimal("0.00")
                    )
                ),
            }
        )
    ledgers = list(RentalSettlementLedger.objects.prefetch_related("adjustments", "settlements"))
    ledger_rows = []
    roomza_finder_earned = Decimal("0.00")
    roomza_listing_deducted = Decimal("0.00")
    landlord_payables_recorded = Decimal("0.00")
    available_payables = Decimal("0.00")
    for ledger in ledgers:
        balances = ledger_balances(ledger)
        roomza_finder_earned += ledger.roomza_finder_fee
        roomza_listing_deducted += ledger.roomza_listing_fee
        landlord_payables_recorded += ledger.landlord_payable
        available_payables += ledger_balances(ledger)["available_balance"]
        ledger_rows.append(
            {
                "id": ledger.pk,
                "application_reference": ledger.rental_application.reference,
                "landlord_id": ledger.landlord_id,
                "gross_tenant_payment": str(ledger.gross_tenant_payment),
                "roomza_finder_fee": str(ledger.roomza_finder_fee),
                "roomza_listing_fee": str(ledger.roomza_listing_fee),
                "landlord_payable": str(ledger.landlord_payable),
                "status": ledger.status,
                "available_balance": str(balances["available_balance"]),
                "settled_total": str(balances["settled_total"]),
                "pending_settlements": str(balances["pending_settlements"]),
                "currency": ledger.currency,
            }
        )
    unearned_finder = Decimal("0.00")
    for fee in tenant_fees.filter(fee_type=RentalFeeRule.FEE_TENANT_FINDER, earned_at__isnull=True):
        unearned_finder += max(Decimal("0.00"), fee.amount - fee.refunded_amount)
    held_reservation = Decimal("0.00")
    for fee in tenant_fees.filter(fee_type=RentalFeeRule.FEE_VIEWING_RESERVATION):
        if fee.viewing_request_id and not RentalSettlementLedger.objects.filter(viewing_request_id=fee.viewing_request_id).exists():
            held_reservation += max(Decimal("0.00"), fee.amount - fee.refunded_amount)
    unearned_held = _money(unearned_finder + held_reservation)
    settlements_paid = _money(
        LandlordSettlement.objects.filter(status=LandlordSettlement.STATUS_PAID).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    settlements_pending = _money(
        LandlordSettlement.objects.filter(
            status__in=[LandlordSettlement.STATUS_PENDING, LandlordSettlement.STATUS_APPROVED, LandlordSettlement.STATUS_PROCESSING]
        ).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    pending_payments = _money(
        RentalTransaction.objects.filter(
            status__in=[RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING]
        ).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    adjustments_total = _money(
        RentalLedgerAdjustment.objects.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    )
    return {
        "gross_collected": str(gross),
        "refunded_processed": str(refunded),
        "net_collected": str(net_collected),
        "tenant_payments_collected": str(gross),
        "reservation_fees_collected": str(_money(reservation_collected)),
        "finder_fees_collected": str(_money(finder_collected)),
        "finder_fees_earned": str(_money(roomza_finder_earned)),
        "listing_fees_deducted": str(_money(roomza_listing_deducted)),
        "unearned_tenant_funds_held": str(unearned_held),
        "landlord_payables_recorded": str(_money(landlord_payables_recorded)),
        "landlord_payables_available": str(_money(available_payables)),
        "ledger_adjustments_total": str(adjustments_total),
        "ledgers": ledger_rows,
        "outstanding_fees": str(
            _money(
                RentalFee.objects.filter(status=RentalFee.STATUS_PAYABLE).aggregate(total=Sum("amount"))["total"]
                or Decimal("0.00")
            )
        ),
        "pending_payment_requests": str(pending_payments),
        "settlements_paid": str(settlements_paid),
        "settlements_pending": str(settlements_pending),
        "by_fee_type": by_type,
        "refund_requests": {
            "requested": RentalRefund.objects.filter(status=RentalRefund.STATUS_REQUESTED).count(),
            "approved_awaiting_processing": RentalRefund.objects.filter(status=RentalRefund.STATUS_APPROVED).count(),
            "processed": RentalRefund.objects.filter(status=RentalRefund.STATUS_PROCESSED).count(),
            "rejected": RentalRefund.objects.filter(status=RentalRefund.STATUS_REJECTED).count(),
        },
        "note": (
            "Collected tenant payments, Roomza fees earned/deducted, unearned held funds, landlord payable balances, "
            "processed refunds, adjustments and manual settlements are reported separately. Pending payments, pending "
            "tenant confirmations and approved-but-unprocessed refunds are not treated as completed. No automatic "
            "landlord payouts are performed."
        ),
    }
