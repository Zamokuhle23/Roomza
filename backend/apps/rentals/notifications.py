"""Best-effort WhatsApp notifications for rental workflows.

Notifications never break database transactions. Delivery state is recorded on
the relevant workflow model and callback/outcome delivery depends on a
configured, approved WhatsApp Cloud API integration.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.core.phone import normalize_phone

from . import contacts
from .audit import log_rental_audit
from .models import (
    LandlordSettlement,
    RentalFee,
    RentalFeeRule,
    RentalProperty,
    RentalRefund,
    ViewingRequest,
)

logger = logging.getLogger("roomza.rentals.notifications")


def _money_prefix(fee: RentalFee | None, fallback_currency: str = "SZL") -> str:
    currency = fee.currency if fee else fallback_currency
    return "E" if str(currency).upper() in ("SZL", "EUR") else f"{currency} "


def _customer_phone(customer) -> str:
    if not customer:
        return ""
    return normalize_phone(customer.whatsapp_number or customer.phone)


def _landlord_phone(landlord) -> str:
    if not landlord:
        return ""
    if landlord.contact_phone:
        return normalize_phone(landlord.contact_phone)
    return _customer_phone(landlord.customer)


def landlord_notification_failed(viewing: ViewingRequest) -> bool:
    """True when the availability prompt was never sent or Meta reported failed delivery."""
    if not viewing.landlord_notified_at or viewing.landlord_notification_error:
        return True
    from apps.whatsapp.models import WhatsAppMessage

    return WhatsAppMessage.objects.filter(
        payload__notification="rental_landlord_availability",
        payload__viewing_reference=viewing.reference,
        status=WhatsAppMessage.STATUS_FAILED,
    ).exists()


def _send_text(
    customer,
    body: str,
    *,
    notification: str,
    dedupe_key: str | None = None,
    extra: dict | None = None,
    phone: str | None = None,
):
    cache_key = None
    try:
        from apps.whatsapp.client import get_whatsapp_client
        from apps.whatsapp.services import get_or_create_conversation, send_text_message

        client = get_whatsapp_client()
        if not client.is_configured():
            return None
        phone = normalize_phone(phone) if phone else _customer_phone(customer)
        if not phone or not str(body or "").strip():
            return None
        conversation = get_or_create_conversation(phone, profile_name=getattr(customer, "full_name", "") or "")
        if conversation.human_takeover:
            return None
        if dedupe_key:
            cache_key = f"wa:rental:{dedupe_key}"
            if not cache.add(cache_key, 1, timeout=24 * 60 * 60):
                return None
        with transaction.atomic():
            return send_text_message(
                conversation,
                body,
                payload_extra={"notification": notification, **(extra or {})},
            )
    except Exception:
        if cache_key:
            cache.delete(cache_key)
        logger.exception("Could not send rental WhatsApp notification %s", notification)
        return None


def property_location_label(prop: RentalProperty) -> str:
    pieces = [piece for piece in (prop.neighbourhood, prop.town, prop.location.name) if piece]
    return ", ".join(dict.fromkeys(pieces)) or prop.location.name


def rental_public_url(prop: RentalProperty, viewing_reference: str | None = None) -> str:
    base = str(getattr(settings, "ROOMZA_PUBLIC_BASE_URL", "http://localhost:3000") or "").rstrip("/")
    slug = prop.slug
    url = f"{base}/rentals/{slug}"
    if viewing_reference:
        url += f"?viewing={viewing_reference}"
    return url


def notify_landlord_availability_request(viewing: ViewingRequest):
    """Send interactive 5-minute availability prompt to the landlord."""
    try:
        from apps.whatsapp.client import get_whatsapp_client
        from apps.whatsapp.services import get_or_create_conversation, send_buttons_message

        client = get_whatsapp_client()
        if not client.is_configured():
            raise RuntimeError("WhatsApp Cloud API is not configured; the landlord confirmation prompt was not delivered.")
        landlord = viewing.rental_property.landlord
        phone = _landlord_phone(landlord)
        if not phone:
            raise ValueError("No landlord WhatsApp/phone number is available.")
        conversation = get_or_create_conversation(
            phone, profile_name=landlord.business_name or landlord.customer.full_name or ""
        )
        prop = viewing.rental_property
        local_time = timezone.localtime(viewing.preferred_datetime).strftime("%d %b %Y at %H:%M")
        body = (
            "A prospective tenant is interested in your property at "
            f"{property_location_label(prop)}. Is this property still available for rent?\n\n"
            f"Property: {prop.title}\n"
            f"Requested viewing: {local_time}\n"
            f"Request reference: {viewing.reference}\n"
            "Please respond using one of the buttons within 5 minutes. If you do not respond, "
            "the request will expire and be recorded as a missed response."
        )
        buttons = [
            {"id": f"rental_viewing:{viewing.pk}:{ViewingRequest.RESPONSE_AVAILABLE}", "title": "Yes, available"},
            {"id": f"rental_viewing:{viewing.pk}:{ViewingRequest.RESPONSE_UNAVAILABLE}", "title": "No, already rented"},
            {"id": f"rental_viewing:{viewing.pk}:{ViewingRequest.RESPONSE_CONTACT_ME}", "title": "Contact me"},
        ]
        with transaction.atomic():
            message = send_buttons_message(
                conversation,
                body,
                buttons,
                payload_extra={
                    "notification": "rental_landlord_availability",
                    "viewing_reference": viewing.reference,
                    "deadline": viewing.landlord_response_deadline.isoformat(),
                },
            )
        now = timezone.now()
        viewing.landlord_notified_at = now
        viewing.landlord_notification_error = ""
        viewing.save(update_fields=["landlord_notified_at", "landlord_notification_error", "updated_at"])
        log_rental_audit(
            "viewing.landlord_notification_sent",
            object_type="ViewingRequest",
            object_id=viewing.pk,
            message=f"Landlord availability request sent for {viewing.reference}.",
            payload={"wa_message_id": message.wa_message_id, "phone_masked": f"***{phone[-3:]}"},
        )
        return message
    except Exception as exc:
        logger.exception("Could not send landlord availability prompt for %s", getattr(viewing, "reference", ""))
        try:
            viewing.landlord_notification_error = str(exc)[:1000]
            viewing.save(update_fields=["landlord_notification_error", "updated_at"])
            log_rental_audit(
                "viewing.landlord_notification_failed",
                object_type="ViewingRequest",
                object_id=viewing.pk,
                message=f"Could not send landlord availability request for {viewing.reference}.",
                payload={"error": str(exc)},
            )
        except Exception:
            pass
        return None


def notify_tenant_viewing_available(viewing: ViewingRequest, fee: RentalFee | None = None) -> None:
    prop = viewing.rental_property
    url = rental_public_url(prop, viewing.reference)
    reservation, finder = contacts.viewing_fee_records(viewing)
    reservation = reservation or fee or viewing.reservation_fee
    lines = []
    total_due = Decimal("0.00")
    for label, item in (("Reservation fee", reservation), ("Finder's fee", finder)):
        if not item:
            continue
        if item.status == RentalFee.STATUS_WAIVED or item.amount <= 0:
            lines.append(f"{label}: waived (E0.00)")
        else:
            total_due += item.amount
            policy = item.fee_rule.refund_policy_note if item.fee_rule and item.fee_rule.refund_policy_note else ""
            lines.append(f"{label}: {_money_prefix(item)}{item.amount}" + (f" — {policy}" if policy else ""))
    fee_lines = "\n".join(lines)
    if total_due > 0:
        action = (
            f"Total due now: {_money_prefix(reservation)} {total_due:.2f} (reservation + finder's fee).\n"
            "Pay both fees securely here; only verified successful payment unlocks the landlord's contact details "
            "and confirms your viewing"
        )
    else:
        action = "Both configured tenant fees are waived; your viewing appointment is confirmed"
    _send_text(
        viewing.tenant,
        (
            f"Good news! The landlord confirmed that {prop.title} at {property_location_label(prop)} "
            f"is available for your requested viewing on "
            f"{timezone.localtime(viewing.preferred_datetime).strftime('%d %b %Y at %H:%M')}.\n\n"
            f"Viewing request: {viewing.reference}\n"
            f"{fee_lines}\n"
            f"{action}: {url}"
        ),
        notification="rental_viewing_available",
        dedupe_key=f"viewing:{viewing.pk}:available",
        extra={"viewing_reference": viewing.reference},
    )


def notify_tenant_viewing_declined(viewing: ViewingRequest) -> None:
    prop = viewing.rental_property
    _send_text(
        viewing.tenant,
        (
            f"Your viewing request {viewing.reference} for {prop.title} could not be confirmed because the "
            "landlord indicated the property is no longer available. The request has been closed. "
            "You can explore other rental listings on ROOMZA."
        ),
        notification="rental_viewing_declined",
        dedupe_key=f"viewing:{viewing.pk}:declined",
        extra={"viewing_reference": viewing.reference},
    )


def notify_tenant_viewing_contact_requested(viewing: ViewingRequest) -> None:
    prop = viewing.rental_property
    _send_text(
        viewing.tenant,
        (
            f"The landlord asked ROOMZA to contact them regarding your viewing request {viewing.reference} for "
            f"{prop.title}. The viewing is not yet confirmed; a ROOMZA team member will follow up with you here."
        ),
        notification="rental_viewing_contact_requested",
        dedupe_key=f"viewing:{viewing.pk}:contact",
        extra={"viewing_reference": viewing.reference},
    )


def notify_tenant_viewing_expired(viewing: ViewingRequest) -> None:
    prop = viewing.rental_property
    notification_failed = landlord_notification_failed(viewing)
    body = (
        f"ROOMZA could not confirm delivery of your viewing request {viewing.reference} for {prop.title} "
        "to the landlord within the response window, so the request has expired. No landlord penalty was "
        "recorded for this request. You may request another viewing for this or another property."
        if notification_failed
        else (
            f"The landlord did not confirm availability within 5 minutes for your viewing request "
            f"{viewing.reference} at {prop.title}. The request has expired and the missed response was recorded. "
            "You may request another viewing for this or another property."
        )
    )
    _send_text(
        viewing.tenant,
        body,
        notification="rental_viewing_expired",
        dedupe_key=f"viewing:{viewing.pk}:expired",
        extra={"viewing_reference": viewing.reference},
    )


def notify_landlord_viewing_reserved(viewing: ViewingRequest) -> None:
    appointment = getattr(viewing, "appointment", None)
    prop = viewing.rental_property
    landlord = prop.landlord
    scheduled = appointment.scheduled_for if appointment else viewing.preferred_datetime
    _send_text(
        landlord.customer,
        (
            f"Viewing confirmed for {prop.title} at {property_location_label(prop)}.\n"
            f"Viewing reference: {viewing.reference}\n"
            f"Tenant: {viewing.tenant.full_name}\n"
            f"Appointment: {timezone.localtime(scheduled).strftime('%d %b %Y at %H:%M')}\n"
            "The tenant has completed the required reservation and finder's fee payment. ROOMZA will share any updates here."
        ),
        notification="rental_landlord_viewing_reserved",
        dedupe_key=f"viewing:{viewing.pk}:landlord_reserved",
        extra={"viewing_reference": viewing.reference},
        phone=_landlord_phone(landlord),
    )


def notify_tenant_viewing_reserved(viewing: ViewingRequest) -> None:
    appointment = getattr(viewing, "appointment", None)
    prop = viewing.rental_property
    scheduled = appointment.scheduled_for if appointment else viewing.preferred_datetime
    contact = contacts.landlord_contact_for_viewing(viewing)
    contact_lines = ""
    if contact:
        contact_lines = (
            f"\nLandlord contact (unlocked after verified payment):\n"
            f"{contact.get('name') or 'Landlord'}\n"
            f"Phone: {contact.get('phone') or 'not provided'}\n"
            + (
                f"WhatsApp: {contact.get('whatsapp_number')}\n{contact.get('whatsapp_url')}\n"
                if contact.get("whatsapp_url")
                else ""
            )
            + "Contact the landlord directly to arrange and attend the viewing.\n"
        )
    _send_text(
        viewing.tenant,
        (
            f"Payment verified — your viewing is confirmed!\n"
            f"Property: {prop.title} at {property_location_label(prop)}\n"
            f"Viewing reference: {viewing.reference}\n"
            f"Appointment: {timezone.localtime(scheduled).strftime('%d %b %Y at %H:%M')}\n"
            f"{contact_lines}"
            "After viewing, confirm in My Rentals whether you successfully took the property. A successful rental "
            "is required before ROOMZA calculates any landlord settlement. Never share payment screenshots or PINs."
        ),
        notification="rental_viewing_reserved",
        dedupe_key=f"viewing:{viewing.pk}:tenant_reserved",
        extra={
            "viewing_reference": viewing.reference,
            "contact_unlocked": bool(contact),
        },
    )


def notify_tenant_landlord_reported_unavailable(prop: RentalProperty, viewing: ViewingRequest | None, note: str = "") -> None:
    if not viewing:
        return
    _send_text(
        viewing.tenant,
        (
            f"The landlord reported that {prop.title} is no longer available after previously confirming your viewing "
            f"request {viewing.reference}. ROOMZA has recorded an incident for review. Your appointment is not guaranteed; "
            "you can request a refund for any paid viewing reservation fee from My Rentals. "
            f"{('Landlord note: ' + note[:300]) if note else ''}"
        ),
        notification="rental_property_reported_unavailable",
        dedupe_key=f"viewing:{viewing.pk}:landlord_reported_unavailable",
        extra={"viewing_reference": viewing.reference, "property_id": prop.pk},
    )


def notify_landlord_listing_status(prop: RentalProperty, event: str, note: str = "", fee=None) -> None:
    landlord = prop.landlord
    if event == "APPROVED":
        body = (
            f"Your ROOMZA rental listing '{prop.title}' at {property_location_label(prop)} has been approved by "
            "moderation and is now eligible to be publicly visible. No upfront listing fee is payable. ROOMZA's "
            "listing fee is deducted from the tenant payment only if the tenant confirms a successful rental."
        )
    elif event == "REJECTED":
        body = (
            f"Your ROOMZA rental listing '{prop.title}' was not approved. "
            f"Reason: {note or 'Please review the listing details and resubmit.'}"
        )
    else:
        body = f"Your ROOMZA rental listing '{prop.title}' status changed: {event}. {note}".strip()
    _send_text(
        landlord.customer,
        body,
        notification="rental_listing_status",
        dedupe_key=f"listing:{prop.pk}:{event}",
        extra={"property_slug": prop.slug, "event": event},
        phone=_landlord_phone(landlord),
    )


def notify_tenant_rental_success(application, fee: RentalFee | None = None, *, ledger=None) -> None:
    prop = application.rental_property
    lines = [
        f"Your tenant confirmation for rental application {application.reference} on {prop.title} at "
        f"{property_location_label(prop)} is recorded. ROOMZA has calculated the settlement transaction.",
    ]
    if ledger is not None:
        lines.append(
            f"Gross tenant payment: {_money_prefix(None, ledger.currency)}{ledger.gross_tenant_payment}\n"
            f"ROOMZA finder's fee: {_money_prefix(None, ledger.currency)}{ledger.roomza_finder_fee}\n"
            f"ROOMZA listing fee deducted: {_money_prefix(None, ledger.currency)}{ledger.roomza_listing_fee}\n"
            f"Landlord payable (manual settlement, not yet paid): {_money_prefix(None, ledger.currency)}{ledger.landlord_payable}"
        )
    elif fee:
        lines.append(f"Finder's fee recorded: {_money_prefix(fee)}{fee.amount}.")
    lines.append("The landlord is paid only through ROOMZA's manual settlement process with a payout reference.")
    _send_text(
        application.tenant,
        "\n".join(lines),
        notification="rental_success",
        dedupe_key=f"application:{application.pk}:success",
        extra={"application_reference": application.reference, "ledger_id": getattr(ledger, "pk", None)},
    )


def notify_landlord_rental_success(application, ledger=None) -> None:
    prop = application.rental_property
    lines = [
        f"The tenant confirmed a successful rental for {prop.title}.",
        f"Tenant: {application.tenant.full_name}",
        f"Application reference: {application.reference}",
    ]
    if ledger is not None:
        lines.extend(
            [
                f"Gross tenant payment: {_money_prefix(None, ledger.currency)}{ledger.gross_tenant_payment}",
                f"ROOMZA finder's fee: {_money_prefix(None, ledger.currency)}{ledger.roomza_finder_fee}",
                f"ROOMZA listing fee deducted: {_money_prefix(None, ledger.currency)}{ledger.roomza_listing_fee}",
                f"Landlord payable eligible for manual settlement: {_money_prefix(None, ledger.currency)}{ledger.landlord_payable}",
            ]
        )
    lines.append(
        "No automatic transfer has been made. An authorised ROOMZA administrator must process the manual settlement "
        "with a payout reference."
    )
    _send_text(
        prop.landlord.customer,
        "\n".join(lines),
        notification="rental_landlord_success",
        dedupe_key=f"application:{application.pk}:landlord_success",
        extra={"application_reference": application.reference, "ledger_id": getattr(ledger, "pk", None)},
        phone=_landlord_phone(prop.landlord),
    )


def notify_landlord_application_submitted(application) -> None:
    prop = application.rental_property
    _send_text(
        prop.landlord.customer,
        (
            f"A tenant submitted rental application {application.reference} for {prop.title}.\n"
            f"Tenant: {application.tenant.full_name}\n"
            "The tenant must confirm a successful rental in their account before ROOMZA calculates any landlord "
            "settlement. A landlord claim alone cannot release funds. Please coordinate with ROOMZA if the rental completes."
        ),
        notification="rental_application_submitted_landlord",
        dedupe_key=f"application:{application.pk}:submitted:landlord",
        extra={"application_reference": application.reference},
        phone=_landlord_phone(prop.landlord),
    )


def notify_tenant_rental_confirmation_required(application, *, stage: str = "pending") -> None:
    prop = application.rental_property
    _send_text(
        application.tenant,
        (
            f"Reminder: after you take the property for {prop.title}, confirm the successful rental outcome in "
            f"My Rentals (application {application.reference}). Your confirmation is required before ROOMZA calculates "
            "settlement for the landlord. If you did not take the property, do not confirm success; report the outcome "
            "or request a refund under the disclosed rules."
        ),
        notification="rental_tenant_confirmation_required",
        dedupe_key=f"application:{application.pk}:tenant_confirm:{stage}",
        extra={"application_reference": application.reference, "stage": stage},
    )


def notify_landlord_rental_confirmation_required(application, *, stage: str = "pending") -> None:
    prop = application.rental_property
    _send_text(
        prop.landlord.customer,
        (
            f"Tenant confirmation is still required before settlement for rental application {application.reference} "
            f"on {prop.title}. Encourage the tenant to confirm the completed rental in their My Rentals account. "
            "ROOMZA cannot treat your confirmation alone as a successful rental or release settlement funds."
        ),
        notification="rental_landlord_confirmation_required",
        dedupe_key=f"application:{application.pk}:landlord_confirm:{stage}",
        extra={"application_reference": application.reference, "stage": stage},
        phone=_landlord_phone(prop.landlord),
    )


def notify_landlord_evidence_requested(prop: RentalProperty, note: str) -> None:
    landlord = prop.landlord
    _send_text(
        landlord.customer,
        (
            f"ROOMZA is reviewing your rental listing '{prop.title}' and requires additional ownership or "
            f"authority-to-rent evidence.\nRequest: {note}\n"
            "Please provide the requested evidence through the Landlord Dashboard or contact ROOMZA support."
        ),
        notification="rental_landlord_evidence_requested",
        dedupe_key=f"property:{prop.pk}:evidence:{timezone.now().date().isoformat()}",
        extra={"property_slug": prop.slug, "note": note[:500]},
        phone=_landlord_phone(landlord),
    )


def notify_rental_payment_update(fee: RentalFee, event: str) -> None:
    payer = fee.payer_customer
    if not payer:
        return
    prop = fee.rental_property
    if event == "fee_paid":
        body = (
            f"Payment verified: {fee.get_fee_type_display()} of {_money_prefix(fee)}{fee.amount} for "
            f"{prop.title} has been received by ROOMZA. Payment reference transactions are available in your "
            "ROOMZA account."
        )
    elif event == "review":
        body = (
            f"Your rental payment for {fee.get_fee_type_display()} on {prop.title} needs a quick ROOMZA "
            "administrator review. No additional payment is required right now; we will update you here."
        )
    elif event in ("failed", "expired"):
        body = (
            f"Your MTN MoMo rental payment for {fee.get_fee_type_display()} on {prop.title} was not completed. "
            "The fee remains unpaid; you can retry securely from your ROOMZA rental page."
        )
    else:
        return
    is_landlord = fee.payable_by == RentalFee.PAYABLE_BY_LANDLORD
    _send_text(
        payer,
        body,
        notification=f"rental_payment_{event}",
        dedupe_key=f"fee:{fee.pk}:{event}:{fee.status}",
        extra={"fee_id": fee.pk, "event": event},
        phone=_landlord_phone(fee.landlord) if is_landlord else None,
    )


def notify_viewing_reminder(appointment) -> bool:
    viewing = appointment.viewing_request
    prop = viewing.rental_property
    landlord = prop.landlord
    local_time = timezone.localtime(appointment.scheduled_for).strftime("%d %b %Y at %H:%M")
    sent_any = False
    if not appointment.tenant_reminder_sent_at:
        tenant_message = _send_text(
            viewing.tenant,
            (
                f"Reminder: your ROOMZA rental viewing for {prop.title} at {property_location_label(prop)} "
                f"is scheduled for {local_time}.\nViewing reference: {viewing.reference}\n"
                "Contact ROOMZA here if you need to reschedule or cancel."
            ),
            notification="rental_viewing_reminder_tenant",
            dedupe_key=f"appointment:{appointment.pk}:reminder:tenant",
            extra={"viewing_reference": viewing.reference},
        )
        if tenant_message is not None:
            appointment.tenant_reminder_sent_at = timezone.now()
            sent_any = True
    if not appointment.landlord_reminder_sent_at:
        landlord_message = _send_text(
            landlord.customer,
            (
                f"Reminder: confirmed viewing for {prop.title} with tenant {viewing.tenant.full_name} "
                f"is scheduled for {local_time}.\nViewing reference: {viewing.reference}"
            ),
            notification="rental_viewing_reminder_landlord",
            dedupe_key=f"appointment:{appointment.pk}:reminder:landlord",
            extra={"viewing_reference": viewing.reference},
            phone=_landlord_phone(landlord),
        )
        if landlord_message is not None:
            appointment.landlord_reminder_sent_at = timezone.now()
            sent_any = True
    update_fields = []
    if appointment.tenant_reminder_sent_at:
        update_fields.append("tenant_reminder_sent_at")
    if appointment.landlord_reminder_sent_at:
        update_fields.append("landlord_reminder_sent_at")
    if appointment.tenant_reminder_sent_at and appointment.landlord_reminder_sent_at:
        appointment.reminder_sent_at = timezone.now()
        update_fields.append("reminder_sent_at")
    if update_fields:
        appointment.save(update_fields=list(dict.fromkeys(update_fields + ["updated_at"])))
    return sent_any


def notify_rental_refund_update(refund: RentalRefund) -> None:
    customer = refund.requested_by or (refund.rental_fee.payer_customer if refund.rental_fee else None)
    if not customer:
        return
    _send_text(
        customer,
        (
            f"Your ROOMZA rental refund request {refund.reference} is now {refund.get_status_display()}. "
            f"Fee: {refund.rental_fee.get_fee_type_display()} · {_money_prefix(refund.rental_fee)}{refund.rental_fee.amount} "
            f"· Eligible amount calculated: {_money_prefix(refund.rental_fee)}{refund.eligible_amount} "
            f"· Approved amount: {_money_prefix(refund.rental_fee)}{refund.approved_amount}."
        ),
        notification="rental_refund_update",
        dedupe_key=f"refund:{refund.pk}:{refund.status}",
        extra={"refund_reference": refund.reference, "status": refund.status},
    )


def notify_landlord_settlement_update(settlement: LandlordSettlement) -> None:
    _send_text(
        settlement.landlord.customer,
        (
            f"Your ROOMZA landlord settlement {settlement.reference} is now {settlement.get_status_display()}. "
            f"Amount: {settlement.currency} {settlement.amount}. Settlements are processed manually by authorised "
            "ROOMZA administrators until an approved payment-provider arrangement is in place."
        ),
        notification="landlord_settlement_update",
        dedupe_key=f"settlement:{settlement.pk}:{settlement.status}",
        extra={"settlement_reference": settlement.reference, "status": settlement.status},
        phone=_landlord_phone(settlement.landlord),
    )
