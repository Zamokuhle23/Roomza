"""Inbound WhatsApp routing for rental button/text landlord responses."""

from __future__ import annotations

import re
from datetime import timedelta

from django.utils import timezone

from .models import LandlordProfile, ViewingRequest


def _landlord_for_phone(phone: str):
    from apps.whatsapp.tools import resolve_customer_by_phone

    customer = resolve_customer_by_phone(phone)
    if not customer:
        return None
    return LandlordProfile.objects.select_related("customer").filter(customer=customer).first()


def is_registered_landlord_phone(phone: str) -> bool:
    landlord = _landlord_for_phone(phone)
    return bool(landlord and landlord.status != LandlordProfile.STATUS_SUSPENDED)


def _interpret_text_response(body: str) -> str | None:
    text = str(body or "").strip().lower()
    if not text:
        return None
    if any(phrase in text for phrase in ("already rented", "not available", "no longer available", "unavailable", "not available for rent")):
        return ViewingRequest.RESPONSE_UNAVAILABLE
    if any(phrase in text for phrase in ("contact me", "call me", "contact")):
        return ViewingRequest.RESPONSE_CONTACT_ME
    if text in ("no", "not available", "no, already rented") or text.startswith("no "):
        return ViewingRequest.RESPONSE_UNAVAILABLE
    if text in ("yes", "available", "yes available", "yes, available") or text.startswith("yes "):
        return ViewingRequest.RESPONSE_AVAILABLE
    return None


def _landlord_feedback(outcome: str, viewing: ViewingRequest) -> str:
    if outcome == "available":
        return (
            f"Thank you. Your confirmation is recorded for viewing request {viewing.reference}. "
            "The tenant has been sent the reservation fee payment details. The viewing is not confirmed until payment is verified."
        )
    if outcome == "available_waived":
        return (
            f"Thank you. Your property is confirmed available for viewing request {viewing.reference}. "
            "The reservation fee is waived and the viewing appointment has been confirmed to the tenant."
        )
    if outcome == "unavailable":
        return (
            f"Thank you. Viewing request {viewing.reference} was declined and the tenant has been notified. "
            "The property was marked unavailable for new requests; update its availability in your Landlord Dashboard when appropriate."
        )
    if outcome == "contact_me":
        return (
            f"Recorded that you asked ROOMZA to contact you about viewing request {viewing.reference}. "
            "The viewing is NOT confirmed; a ROOMZA team member will follow up."
        )
    if outcome == "already_responded":
        return "This viewing request was already answered. Late or duplicate responses do not override the recorded response."
    if outcome in ("expired", "expired_late"):
        from .notifications import landlord_notification_failed

        notification_failed = landlord_notification_failed(viewing)
        if notification_failed:
            return (
                f"The confirmation prompt for viewing request {viewing.reference} could not be confirmed as delivered, "
                "so the request expired without a missed-response penalty. A late response cannot approve it."
            )
        return (
            f"The five-minute response window for viewing request {viewing.reference} has expired. "
            "A late response cannot approve an expired request; the missed response was recorded and the tenant notified."
        )
    return f"Viewing request {viewing.reference} updated."


def maybe_handle_rental_reply(conversation, body: str, message_data: dict) -> str | None:
    """Handle landlord rental button/text replies before the AI layer.

    Returns the reply body to send to the landlord, or ``None`` to continue to AI.
    """
    landlord = _landlord_for_phone(conversation.phone_number)
    if not landlord:
        return None

    selected_id = ""
    if str(message_data.get("type") or "") == "interactive":
        interactive = message_data.get("interactive") or {}
        kind = interactive.get("type")
        selected = interactive.get(kind) if kind in ("button_reply", "list_reply") else {}
        if isinstance(selected, dict):
            selected_id = str(selected.get("id") or "").strip()

    from . import services as rental_services

    if selected_id.startswith("rental_viewing:"):
        parts = selected_id.split(":")
        if len(parts) != 3 or not parts[1].isdigit():
            return None
        response = parts[2].upper()
        viewing = (
            ViewingRequest.objects.select_related("rental_property", "rental_property__landlord")
            .filter(pk=int(parts[1]), rental_property__landlord=landlord)
            .first()
        )
        if not viewing:
            return None
        try:
            viewing, outcome = rental_services.respond_to_viewing_request(
                viewing.reference,
                response,
                channel="WHATSAPP",
                note="WhatsApp interactive button reply",
                actor_landlord=landlord,
            )
        except rental_services.RentalError as exc:
            return str(exc)
        return _landlord_feedback(outcome, viewing)

    response = _interpret_text_response(body)
    if not response:
        return None
    reference_match = re.search(r"\bRMZV-[A-Z0-9]{6}\b", str(body or "").upper())
    if reference_match:
        target = (
            ViewingRequest.objects.select_related("rental_property", "rental_property__landlord")
            .filter(reference=reference_match.group(0), rental_property__landlord=landlord)
            .first()
        )
        if not target:
            return "No viewing request with that reference belongs to your landlord account."
        try:
            target, outcome = rental_services.respond_to_viewing_request(
                target.reference,
                response,
                channel="WHATSAPP",
                note=str(body or "")[:1000],
                actor_landlord=landlord,
            )
        except rental_services.RentalError as exc:
            return str(exc)
        return _landlord_feedback(outcome, target)
    pending = list(
        ViewingRequest.objects.select_related("rental_property", "rental_property__landlord")
        .filter(
            rental_property__landlord=landlord,
            status=ViewingRequest.STATUS_AWAITING_LANDLORD,
        )
        .order_by("-created_at")[:5]
    )
    if len(pending) > 1:
        return (
            "You have multiple viewing requests awaiting a response. Please use the Yes / No / Contact buttons "
            "on the specific viewing message, or include the viewing reference (for example RMZV-ABC123) in your reply."
        )
    now = timezone.now()
    if len(pending) == 1:
        target = pending[0]
        try:
            target, outcome = rental_services.respond_to_viewing_request(
                target.reference,
                response,
                channel="WHATSAPP",
                note=str(body or "")[:1000],
                actor_landlord=landlord,
            )
        except rental_services.RentalError as exc:
            return str(exc)
        return _landlord_feedback(outcome, target)
    latest = (
        ViewingRequest.objects.select_related("rental_property", "rental_property__landlord")
        .filter(rental_property__landlord=landlord)
        .order_by("-created_at")
        .first()
    )
    if (
        latest
        and latest.status == ViewingRequest.STATUS_EXPIRED
        and latest.expired_at
        and latest.expired_at >= now - timedelta(minutes=30)
    ):
        from .notifications import landlord_notification_failed

        if landlord_notification_failed(latest):
            return (
                f"Viewing request {latest.reference} expired because the confirmation prompt could not be confirmed as delivered. "
                "No missed-response penalty was recorded; a late response cannot approve it."
            )
        return (
            f"The five-minute response window for viewing request {latest.reference} has already expired. "
            "A late response cannot approve it; the tenant has been notified and the missed response recorded."
        )
    return None
