"""Tenant-safe rental fee and landlord-contact disclosure helpers."""

from __future__ import annotations

from django.db.models import Q

from apps.core.phone import digits_only

from .models import RentalFee, RentalFeeRule, RentalRefund, RentalTransaction, ViewingRequest

VISIBLE_AFTER_PAYMENT_STATUSES = {
    ViewingRequest.STATUS_VIEWING_RESERVED,
    ViewingRequest.STATUS_VIEWING_COMPLETED,
    ViewingRequest.STATUS_TENANT_INTERESTED,
    ViewingRequest.STATUS_TENANT_NOT_INTERESTED,
    ViewingRequest.STATUS_APPLICATION_SUBMITTED,
    ViewingRequest.STATUS_AGREEMENT_PENDING,
    ViewingRequest.STATUS_RENTAL_SUCCESSFUL,
    ViewingRequest.STATUS_DISPUTED,
}


def viewing_fee_records(viewing: ViewingRequest) -> tuple[RentalFee | None, RentalFee | None]:
    reservation = (
        viewing.fees.filter(fee_type=RentalFeeRule.FEE_VIEWING_RESERVATION)
        .order_by("-created_at")
        .first()
    )
    if reservation is None and viewing.reservation_fee_id:
        reservation = viewing.reservation_fee
    finder = (
        viewing.fees.filter(fee_type=RentalFeeRule.FEE_TENANT_FINDER)
        .order_by("-created_at")
        .first()
    )
    return reservation, finder


def viewing_payment_complete(viewing: ViewingRequest) -> bool:
    if not viewing.contact_revealed_at or viewing.status not in VISIBLE_AFTER_PAYMENT_STATUSES:
        return False
    reservation, finder = viewing_fee_records(viewing)
    fees = [reservation, finder]
    if any(fee is None or fee.status not in (RentalFee.STATUS_PAID, RentalFee.STATUS_WAIVED) for fee in fees):
        return False
    active_fees = [fee for fee in fees if fee is not None]
    if RentalRefund.objects.filter(
        rental_fee__in=active_fees,
        status__in=[
            RentalRefund.STATUS_REQUESTED,
            RentalRefund.STATUS_UNDER_REVIEW,
            RentalRefund.STATUS_APPROVED,
            RentalRefund.STATUS_PROCESSED,
        ],
    ).exists():
        return False
    if RentalTransaction.objects.filter(
        Q(rental_fee__in=active_fees) | Q(allocations__rental_fee__in=active_fees),
        status__in=[
            RentalTransaction.STATUS_INITIATED,
            RentalTransaction.STATUS_PENDING,
            RentalTransaction.STATUS_REQUIRES_REVIEW,
        ],
    ).exists():
        return False
    return True


def landlord_contact_for_viewing(viewing: ViewingRequest) -> dict | None:
    if not viewing_payment_complete(viewing):
        return None
    prop = viewing.rental_property
    landlord = prop.landlord
    customer = landlord.customer
    phone = (prop.landlord_contact_phone or landlord.contact_phone or customer.phone or "").strip()
    whatsapp = (
        prop.landlord_contact_whatsapp
        or landlord.contact_phone
        or customer.whatsapp_number
        or customer.phone
        or ""
    ).strip()
    digits = digits_only(whatsapp)
    if not phone and not digits:
        return None
    return {
        "name": landlord.business_name or customer.full_name,
        "phone": phone,
        "whatsapp_number": whatsapp,
        "whatsapp_url": f"https://wa.me/{digits}" if digits else "",
    }
