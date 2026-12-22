"""Controlled backend tools available to the ROOMZA WhatsApp AI agent.

Every tool validates inputs and enforces that the caller only accesses data
belonging to the WhatsApp number authenticated by the webhook context.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.bookings.availability import (
    check_availability_interval,
    compute_booking_window_and_price,
    release_expired_holds,
)
from apps.bookings.models import Booking, Customer
from apps.core.phone import normalize_phone, phone_matches
from apps.identity.models import RegistrationSession
from apps.identity.services import build_registration_url, create_registration_session
from apps.locations.models import Location
from apps.payments.models import PaymentTransaction
from apps.payments.momo import MomoConfigurationError
from apps.payments.services import (
    PaymentError,
    initiate_momo_payment,
    refresh_payment_transaction,
)
from apps.properties.models import Property
from apps.rentals import contacts as rental_contacts
from apps.rentals import notifications as rental_notifications
from apps.rentals import payments as rental_payments
from apps.rentals import services as rental_services
from apps.rentals.fees import quote_rental_fees
from apps.rentals.models import (
    LandlordProfile,
    RentalApplication,
    RentalFee,
    RentalFeeRule,
    RentalProperty,
    RentalTransaction,
    ViewingRequest,
)

from .models import SupportEscalation, WhatsAppConversation

logger = logging.getLogger("roomza.whatsapp.tools")


class ToolError(Exception):
    def __init__(self, message: str, *, code: str = "invalid_input"):
        super().__init__(message)
        self.code = code


@dataclass
class ToolContext:
    conversation: WhatsAppConversation
    whatsapp_number: str
    customer: Customer | None = None
    extra: dict = field(default_factory=dict)

    def update_state(self, **updates) -> None:
        state = dict(self.conversation.state or {})
        state.update(updates)
        state["updated_at"] = timezone.now().isoformat()
        self.conversation.state = state
        self.conversation.save(update_fields=["state", "updated_at"])


def resolve_customer_by_phone(phone: str) -> Customer | None:
    normalized = normalize_phone(phone)
    if not normalized:
        return None
    direct = Customer.objects.filter(whatsapp_number=normalized).order_by("-updated_at").first()
    if direct:
        return direct
    last8 = normalized[-8:]
    candidate = Customer.objects.filter(phone__endswith=last8).order_by("-updated_at").first()
    if candidate:
        return candidate
    for customer in Customer.objects.only("id", "phone", "whatsapp_number", "updated_at").order_by("-updated_at")[:500]:
        if phone_matches(customer.phone, normalized) or phone_matches(customer.whatsapp_number, normalized):
            return customer
    return None


def _parse_date(value: str) -> date:
    raw = str(value or "").strip()
    if not raw:
        raise ToolError("A date is required (YYYY-MM-DD).", code="missing_date")
    try:
        if "T" in raw or " " in raw:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
        return date.fromisoformat(raw[:10])
    except Exception as exc:
        raise ToolError("Invalid date. Use YYYY-MM-DD.", code="invalid_date") from exc


def _parse_hour(value: str | int | None) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    raw = str(value).strip().lower()
    if re.fullmatch(r"\d{1,2}", raw):
        hour = int(raw)
        if 0 <= hour <= 23:
            return hour
        raise ToolError("Invalid time.", code="invalid_time")
    match = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", raw)
    if not match:
        raise ToolError("Invalid time. Use HH:MM (24-hour) e.g. 14:00.", code="invalid_time")
    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    meridiem = match.group(3)
    if meridiem:
        if not 1 <= hour <= 12:
            raise ToolError("Invalid time.", code="invalid_time")
        if meridiem == "pm" and hour != 12:
            hour += 12
        if meridiem == "am" and hour == 12:
            hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ToolError("Invalid time.", code="invalid_time")
    if minute != 0:
        raise ToolError(
            "Hourly bookings currently start on the hour (for example 14:00).",
            code="time_not_on_hour",
        )
    return hour


def _parse_check_in(value: str, booking_type: str) -> tuple[date, int | None]:
    raw = str(value or "").strip()
    if not raw:
        raise ToolError("check_in is required.", code="missing_check_in")
    if booking_type == "OVERNIGHT":
        return _parse_date(raw), None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = timezone.localtime(dt)
        if dt.minute != 0 or dt.second != 0:
            raise ToolError("Hourly bookings start on the hour (e.g. 14:00).", code="time_not_on_hour")
        return dt.date(), dt.hour
    except ToolError:
        raise
    except Exception:
        parsed_date = _parse_date(raw)
        raise ToolError(
            "Hourly bookings need both a date and start time, e.g. 2026-12-20T14:00.",
            code="missing_time",
        )


def _decimal(value, *, field: str) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ToolError(f"{field} must be a number.", code="invalid_number") from exc


def _serialize_booking(booking: Booking) -> dict:
    return {
        "booking_id": booking.id,
        "reference": booking.reference,
        "property_id": booking.property_id,
        "property_title": booking.property.title,
        "location": booking.property.location.name,
        "booking_type": booking.booking_type,
        "start_datetime": booking.start_datetime.isoformat(),
        "end_datetime": booking.end_datetime.isoformat(),
        "duration_hours": booking.duration_hours,
        "nights": booking.nights,
        "guests_count": booking.guests_count,
        "unit_price": str(booking.unit_price),
        "total_price": str(booking.total_price),
        "currency": booking.currency,
        "status": booking.status,
        "payment_status": booking.payment_status,
        "hold_expires_at": booking.hold_expires_at.isoformat() if booking.hold_expires_at else None,
        "payment_reference": booking.payment_reference,
        "created_at": booking.created_at.isoformat(),
    }


def _authorized_customer(context: ToolContext, customer_id=None) -> Customer:
    customer = resolve_customer_by_phone(context.whatsapp_number)
    if not customer or not customer.user_id:
        raise ToolError(
            "No ROOMZA customer account is linked to this WhatsApp number. Register or log in first.",
            code="registration_required",
        )
    if customer_id not in (None, ""):
        try:
            requested_id = int(customer_id)
        except (TypeError, ValueError) as exc:
            raise ToolError("customer_id must be a number.", code="invalid_customer") from exc
        if requested_id != customer.id:
            raise ToolError("You can only access your own ROOMZA account.", code="unauthorized")
    context.customer = customer
    if context.conversation.customer_id != customer.id:
        context.conversation.customer = customer
        context.conversation.save(update_fields=["customer", "updated_at"])
    return customer


def _require_verified(customer: Customer) -> None:
    if customer.identity_status != "VERIFIED":
        raise ToolError(
            "Identity verification is required before a booking can be created. "
            "Ask the customer to complete the secure registration link first.",
            code="identity_verification_required",
        )


def _remember_pending_booking(context: ToolContext, arguments: dict | None = None) -> dict | None:
    arguments = arguments or {}
    state = dict(context.conversation.state or {})
    existing = state.get("pending_booking") if isinstance(state.get("pending_booking"), dict) else {}
    last_search = state.get("last_search") if isinstance(state.get("last_search"), dict) else {}

    def pick(*keys, default=None):
        for source in (arguments, state, last_search, existing):
            for key in keys:
                value = source.get(key)
                if value not in (None, ""):
                    return value
        return default

    room_id_raw = pick("room_id", "selected_room_id")
    booking_type = str(pick("booking_type", default="") or "").upper()
    duration_raw = pick("duration", "requested_duration", "duration_hours")
    guests_raw = pick("guests_count", default=1)
    check_in = arguments.get("check_in") or existing.get("check_in")
    if not check_in:
        target_date = pick("date", "requested_date")
        if target_date:
            if booking_type == "HOURLY":
                check_in_time = pick("check_in_time", default="09:00")
                check_in = f"{target_date}T{check_in_time}"
            elif booking_type == "OVERNIGHT":
                check_in = str(target_date)
    if not room_id_raw or booking_type not in ("HOURLY", "OVERNIGHT") or not check_in or duration_raw in (None, ""):
        return existing or None
    try:
        pending = {
            "room_id": int(room_id_raw),
            "booking_type": booking_type,
            "check_in": str(check_in),
            "duration": int(duration_raw),
            "guests_count": max(int(guests_raw or 1), 1),
        }
    except (TypeError, ValueError):
        return existing or None
    context.update_state(pending_booking=pending)
    return pending


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------


def tool_list_locations(context: ToolContext, **kwargs) -> dict:
    locations = Location.objects.filter(is_active=True).order_by("display_order", "name")
    data = [{"location_id": loc.id, "name": loc.name, "slug": loc.slug, "region": loc.region} for loc in locations]
    return {"ok": True, "locations": data}


def tool_search_rooms(context: ToolContext, **kwargs) -> dict:
    location_query = str(kwargs.get("location") or "").strip()
    booking_type = str(kwargs.get("booking_type") or "HOURLY").strip().upper()
    if booking_type not in ("HOURLY", "OVERNIGHT"):
        raise ToolError("booking_type must be HOURLY or OVERNIGHT.", code="invalid_booking_type")
    target_date = _parse_date(kwargs.get("check_in_date"))
    today = timezone.localdate()
    if target_date < today:
        raise ToolError("The requested date is in the past.", code="invalid_date")
    try:
        duration = int(kwargs.get("duration") or 1)
    except (TypeError, ValueError) as exc:
        raise ToolError("duration must be a positive integer.", code="invalid_duration") from exc
    if duration < 1 or duration > 30:
        raise ToolError("duration must be between 1 and 30.", code="invalid_duration")
    budget = None
    if kwargs.get("budget") not in (None, ""):
        budget = _decimal(kwargs.get("budget"), field="budget")
        if budget < 0:
            raise ToolError("budget must be positive.", code="invalid_budget")

    if location_query and location_query.lower() not in ("any", "all", "anywhere"):
        locations = Location.objects.filter(is_active=True).filter(
            Q(name__icontains=location_query) | Q(slug__icontains=location_query) | Q(region__icontains=location_query)
        )
    else:
        locations = Location.objects.filter(is_active=True)
    location_ids = list(locations.values_list("id", flat=True))

    release_expired_holds()
    rooms_qs = (
        Property.objects.filter(is_active=True, location__is_active=True, location_id__in=location_ids)
        .select_related("location")
        .prefetch_related("images")
    )
    check_in_hour = _parse_hour(kwargs.get("check_in_time"))
    open_hour = getattr(settings, "ROOMZA_HOURLY_OPEN_HOUR", 7)
    close_hour = getattr(settings, "ROOMZA_HOURLY_CLOSE_HOUR", 22)
    if booking_type == "HOURLY" and check_in_hour is None:
        if target_date == today:
            check_in_hour = max(open_hour, timezone.localtime().hour + 1)
        else:
            check_in_hour = open_hour
    if booking_type == "HOURLY" and check_in_hour is not None and check_in_hour + duration > close_hour:
        raise ToolError(
            f"Hourly stays operate between {open_hour:02d}:00 and {close_hour:02d}:00. "
            "Choose an earlier time or a shorter duration.",
            code="outside_operating_hours",
        )

    results = []
    unavailable = []
    for prop in rooms_qs:
        try:
            if booking_type == "HOURLY":
                start_dt, end_dt, unit_price, total_price, duration_hours, nights = compute_booking_window_and_price(
                    prop,
                    "HOURLY",
                    target_date,
                    start_hour=check_in_hour,
                    duration_hours=duration,
                )
            else:
                start_dt, end_dt, unit_price, total_price, duration_hours, nights = compute_booking_window_and_price(
                    prop,
                    "OVERNIGHT",
                    target_date,
                    nights=duration,
                )
        except ValueError as exc:
            unavailable.append({"room_id": prop.id, "title": prop.title, "reason": str(exc)})
            continue
        if budget is not None and total_price > budget:
            unavailable.append({"room_id": prop.id, "title": prop.title, "reason": "Above budget"})
            continue
        available, reason = check_availability_interval(prop, start_dt, end_dt)
        if not available:
            unavailable.append({"room_id": prop.id, "title": prop.title, "reason": reason or "Unavailable"})
            continue
        image = prop.images.first()
        image_url = image.get_url() if image else ""
        results.append(
            {
                "room_id": prop.id,
                "title": prop.title,
                "slug": prop.slug,
                "location": {"name": prop.location.name, "slug": prop.location.slug, "region": prop.location.region},
                "hourly_rate": str(prop.hourly_rate),
                "overnight_rate": str(prop.overnight_rate),
                "max_guests": prop.max_guests,
                "bedrooms": prop.bedrooms,
                "bathrooms": prop.bathrooms,
                "area_sqm": prop.area_sqm,
                "amenities": prop.amenities,
                "primary_image": image_url,
                "booking_type": booking_type,
                "date": target_date.isoformat(),
                "start_datetime": start_dt.isoformat(),
                "end_datetime": end_dt.isoformat(),
                "duration_hours": duration_hours,
                "nights": nights,
                "unit_price": str(unit_price),
                "total_price": str(total_price),
                "currency": getattr(settings, "ROOMZA_CURRENCY", "SZL"),
                "available": True,
            }
        )

    results.sort(key=lambda item: Decimal(item["total_price"]))
    updates = {
        "last_search": {
            "location": location_query,
            "date": target_date.isoformat(),
            "duration": duration,
            "booking_type": booking_type,
            "check_in_time": f"{check_in_hour:02d}:00" if booking_type == "HOURLY" else "19:00",
        },
        "pending_booking": None,
        "workflow_stage": "searching",
    }
    if location_query and len(location_ids) == 1:
        loc = locations.first()
        updates["selected_location"] = loc.name
    context.update_state(**updates)
    available_locations = [
        {"name": loc.name, "slug": loc.slug, "region": loc.region}
        for loc in Location.objects.filter(is_active=True).order_by("display_order", "name")
    ]
    return {
        "ok": True,
        "search": {
            "location": location_query or "Any",
            "date": target_date.isoformat(),
            "check_in_time": f"{check_in_hour:02d}:00" if booking_type == "HOURLY" else "19:00",
            "duration": duration,
            "booking_type": booking_type,
            "budget": str(budget) if budget is not None else None,
        },
        "rooms": results,
        "results_count": len(results),
        "unavailable_rooms": unavailable[:20],
        "available_locations": available_locations,
        "message": (
            f"Found {len(results)} available room(s)."
            if results
            else "No rooms match the requested criteria. Suggest another location, time, duration or budget."
        ),
    }


def tool_get_room_details(context: ToolContext, **kwargs) -> dict:
    try:
        room_id = int(kwargs.get("room_id"))
    except (TypeError, ValueError) as exc:
        raise ToolError("room_id is required.", code="invalid_room") from exc
    prop = (
        Property.objects.filter(pk=room_id, is_active=True, location__is_active=True)
        .select_related("location")
        .prefetch_related("images")
        .first()
    )
    if not prop:
        raise ToolError("Room not found or not currently available.", code="room_not_found")
    images = [
        {"url": image.get_url(), "caption": image.caption, "is_primary": image.is_primary}
        for image in prop.images.all()
    ]
    context.update_state(
        selected_room_id=prop.id,
        selected_room_title=prop.title,
        selected_location=prop.location.name,
        workflow_stage="room_selected",
    )
    return {
        "ok": True,
        "room": {
            "room_id": prop.id,
            "title": prop.title,
            "slug": prop.slug,
            "tagline": prop.tagline,
            "description": prop.description,
            "location": {
                "id": prop.location.id,
                "name": prop.location.name,
                "slug": prop.location.slug,
                "region": prop.location.region,
                "tagline": prop.location.tagline,
                "highlights": prop.location.highlights,
            },
            "address_hint": prop.address_hint,
            "hourly_rate": str(prop.hourly_rate),
            "overnight_rate": str(prop.overnight_rate),
            "currency": getattr(settings, "ROOMZA_CURRENCY", "SZL"),
            "allows_hourly": prop.allows_hourly,
            "allows_overnight": prop.allows_overnight,
            "min_hours": prop.min_hours,
            "max_hours": prop.max_hours,
            "max_guests": prop.max_guests,
            "bedrooms": prop.bedrooms,
            "bathrooms": prop.bathrooms,
            "area_sqm": prop.area_sqm,
            "amenities": prop.amenities,
            "images": images,
            "check_in_time": f"{getattr(settings, 'ROOMZA_OVERNIGHT_CHECKIN_HOUR', 19):02d}:00 for overnight stays",
            "check_out_time": f"{getattr(settings, 'ROOMZA_OVERNIGHT_CHECKOUT_HOUR', 7):02d}:00 for overnight stays",
        },
    }


def tool_calculate_booking_price(context: ToolContext, **kwargs) -> dict:
    try:
        room_id = int(kwargs.get("room_id"))
    except (TypeError, ValueError) as exc:
        raise ToolError("room_id is required.", code="invalid_room") from exc
    booking_type = str(kwargs.get("booking_type") or "").strip().upper()
    if booking_type not in ("HOURLY", "OVERNIGHT"):
        raise ToolError("booking_type must be HOURLY or OVERNIGHT.", code="invalid_booking_type")
    try:
        duration = int(kwargs.get("duration") or 1)
    except (TypeError, ValueError) as exc:
        raise ToolError("duration must be a positive integer.", code="invalid_duration") from exc
    target_date = _parse_date(kwargs.get("date"))
    check_in_hour = _parse_hour(kwargs.get("check_in_time"))
    if booking_type == "HOURLY" and check_in_hour is None:
        check_in_hour = getattr(settings, "ROOMZA_HOURLY_OPEN_HOUR", 7)
    prop = Property.objects.filter(pk=room_id, is_active=True, location__is_active=True).select_related("location").first()
    if not prop:
        raise ToolError("Room not found or not currently available.", code="room_not_found")
    try:
        if booking_type == "HOURLY":
            start_dt, end_dt, unit_price, total_price, duration_hours, nights = compute_booking_window_and_price(
                prop, "HOURLY", target_date, start_hour=check_in_hour, duration_hours=duration
            )
        else:
            start_dt, end_dt, unit_price, total_price, duration_hours, nights = compute_booking_window_and_price(
                prop, "OVERNIGHT", target_date, nights=duration
            )
    except ValueError as exc:
        raise ToolError(str(exc), code="pricing_error") from exc
    if start_dt <= timezone.now() - timedelta(minutes=5):
        raise ToolError("The requested booking time is in the past.", code="invalid_date")
    context.update_state(
        selected_room_id=prop.id,
        selected_room_title=prop.title,
        selected_location=prop.location.name,
        booking_type=booking_type,
        requested_date=target_date.isoformat(),
        requested_duration=duration,
        calculated_price=str(total_price),
        currency=getattr(settings, "ROOMZA_CURRENCY", "SZL"),
        workflow_stage="price_quoted",
    )
    return {
        "ok": True,
        "quote": {
            "room_id": prop.id,
            "room_title": prop.title,
            "location": prop.location.name,
            "booking_type": booking_type,
            "date": target_date.isoformat(),
            "start_datetime": start_dt.isoformat(),
            "end_datetime": end_dt.isoformat(),
            "duration_hours": duration_hours,
            "nights": nights,
            "unit_price": str(unit_price),
            "total_price": str(total_price),
            "currency": getattr(settings, "ROOMZA_CURRENCY", "SZL"),
            "note": "Quoted using ROOMZA's current backend pricing rules. Availability is confirmed when the reservation is created.",
        },
    }


def tool_create_booking(context: ToolContext, **kwargs) -> dict:
    try:
        customer = _authorized_customer(context, kwargs.get("customer_id"))
        _require_verified(customer)
    except ToolError:
        _remember_pending_booking(context, kwargs)
        raise
    try:
        room_id = int(kwargs.get("room_id"))
    except (TypeError, ValueError) as exc:
        raise ToolError("room_id is required.", code="invalid_room") from exc
    booking_type = str(kwargs.get("booking_type") or "").strip().upper()
    if booking_type not in ("HOURLY", "OVERNIGHT"):
        raise ToolError("booking_type must be HOURLY or OVERNIGHT.", code="invalid_booking_type")
    try:
        duration = int(kwargs.get("duration") or 1)
    except (TypeError, ValueError) as exc:
        raise ToolError("duration must be a positive integer.", code="invalid_duration") from exc
    target_date, start_hour = _parse_check_in(kwargs.get("check_in"), booking_type)
    try:
        guests_count = int(kwargs.get("guests_count") or 1)
    except (TypeError, ValueError) as exc:
        raise ToolError("guests_count must be a number.", code="invalid_guests") from exc

    with transaction.atomic():
        prop = (
            Property.objects.select_for_update()
            .filter(pk=room_id, is_active=True, location__is_active=True)
            .select_related("location")
            .first()
        )
        if not prop:
            raise ToolError("Room not found or not currently available.", code="room_not_found")
        release_expired_holds(prop)
        if guests_count < 1 or guests_count > prop.max_guests:
            raise ToolError(f"This suite allows between 1 and {prop.max_guests} guest(s).", code="invalid_guests")
        try:
            if booking_type == "HOURLY":
                start_dt, end_dt, unit_price, total_price, duration_hours, nights = compute_booking_window_and_price(
                    prop, "HOURLY", target_date, start_hour=start_hour, duration_hours=duration
                )
            else:
                start_dt, end_dt, unit_price, total_price, duration_hours, nights = compute_booking_window_and_price(
                    prop, "OVERNIGHT", target_date, nights=duration
                )
        except ValueError as exc:
            raise ToolError(str(exc), code="pricing_error") from exc
        # Idempotent retry: if this conversation already holds the same active booking, reuse it.
        state_ref = str((context.conversation.state or {}).get("booking_reference") or "")
        if state_ref:
            existing = (
                Booking.objects.select_related("property", "customer")
                .filter(reference=state_ref, customer=customer, property=prop, status__in=["HOLD", "PENDING"])
                .first()
            )
            if existing and (existing.hold_expires_at is None or existing.hold_expires_at > timezone.now()):
                if existing.start_datetime == start_dt and existing.end_datetime == end_dt:
                    data = _serialize_booking(existing)
                    return {"ok": True, "reused": True, "booking": data, "message": "Existing active reservation reused."}

        available, reason = check_availability_interval(prop, start_dt, end_dt)
        if not available:
            raise ToolError(reason or "This suite is no longer available for that time.", code="unavailable")

        hold_minutes = max(int(getattr(settings, "MOMO_HOLD_MINUTES", 10) or 10), 1)
        booking = Booking.objects.create(
            property=prop,
            customer=customer,
            booking_type=booking_type,
            start_datetime=start_dt,
            end_datetime=end_dt,
            duration_hours=duration_hours,
            nights=nights,
            guests_count=guests_count,
            unit_price=unit_price,
            total_price=total_price,
            currency=getattr(settings, "ROOMZA_CURRENCY", "SZL"),
            status="HOLD",
            hold_expires_at=timezone.now() + timedelta(minutes=hold_minutes),
            payment_status="UNPAID",
        )

    context.update_state(
        selected_room_id=prop.id,
        selected_room_title=prop.title,
        selected_location=prop.location.name,
        booking_type=booking_type,
        requested_date=target_date.isoformat(),
        requested_duration=duration,
        guests_count=guests_count,
        calculated_price=str(booking.total_price),
        pending_booking=None,
        booking_reference=booking.reference,
        booking_id=booking.id,
        booking_status=booking.status,
        payment_status=booking.payment_status,
        workflow_stage="booking_created_awaiting_payment",
    )
    return {
        "ok": True,
        "booking": _serialize_booking(booking),
        "message": (
            "Temporary reservation created and slot held. Payment has NOT been received yet. "
            "Ask the customer to confirm and choose MTN MoMo payment before the hold expires."
        ),
    }


def tool_get_customer_profile(context: ToolContext, **kwargs) -> dict:
    requested = kwargs.get("whatsapp_number")
    if requested and normalize_phone(requested) != normalize_phone(context.whatsapp_number):
        raise ToolError("You can only access the profile linked to this WhatsApp number.", code="unauthorized")
    customer = resolve_customer_by_phone(context.whatsapp_number)
    if not customer or not customer.user_id:
        context.update_state(
            registration_status=(customer.identity_status if customer else "NOT_STARTED"),
            account_linked=False,
        )
        return {
            "ok": True,
            "registered": False,
            "account_linked": False,
            "has_account": False,
            "can_book": False,
            "identity_status": customer.identity_status if customer else "NOT_STARTED",
            "account_exists": bool(customer and customer.user_id),
            "message": (
                "No ROOMZA customer account is linked to this WhatsApp number yet. "
                "The customer must register or log in through a secure link before booking."
            ),
        }
    context.customer = customer
    if context.conversation.customer_id != customer.id:
        context.conversation.customer = customer
        context.conversation.save(update_fields=["customer", "updated_at"])
    context.update_state(
        customer_id=customer.id,
        registration_status=customer.identity_status,
        account_linked=True,
        workflow_stage=(context.conversation.state or {}).get("workflow_stage") or "identified",
    )
    return {
        "ok": True,
        "registered": True,
        "account_linked": True,
        "has_account": True,
        "can_book": customer.can_book,
        "customer": {
            "customer_id": customer.id,
            "full_name": customer.full_name,
            "email": customer.email,
            "phone": customer.phone,
            "whatsapp_number": customer.whatsapp_number or normalize_phone(context.whatsapp_number),
            "identity_status": customer.identity_status,
            "identity_verified": customer.identity_status == "VERIFIED",
            "identity_verified_at": customer.identity_verified_at.isoformat() if customer.identity_verified_at else None,
            "identity_provider": customer.identity_provider,
            "has_account": True,
            "has_residential_address": bool(customer.residential_address_encrypted),
        },
    }


def tool_start_registration(context: ToolContext, **kwargs) -> dict:
    requested = kwargs.get("whatsapp_number")
    if requested and normalize_phone(requested) != normalize_phone(context.whatsapp_number):
        raise ToolError("Registration links can only be generated for this WhatsApp number.", code="unauthorized")
    existing = resolve_customer_by_phone(context.whatsapp_number)
    if existing and existing.user_id and existing.identity_status == "VERIFIED":
        return {
            "ok": True,
            "already_verified": True,
            "registered": True,
            "account_linked": True,
            "identity_status": "VERIFIED",
            "message": "This customer is already registered, verified and can continue booking.",
        }
    _remember_pending_booking(context, kwargs)
    full_name = str(kwargs.get("full_name") or (existing.full_name if existing else "") or "").strip()[:160]
    email = str(kwargs.get("email") or (existing.email if existing else "") or "").strip().lower()[:254]
    account_exists = bool(existing and existing.user_id) or bool(
        email and Customer.objects.filter(email__iexact=email, user__isnull=False).exists()
    )
    session = create_registration_session(context.whatsapp_number, full_name=full_name, email=email)
    url = build_registration_url(session)
    context.update_state(
        registration_status="LINK_SENT",
        account_exists=account_exists,
        registration_session_id=session.id,
        registration_expires_at=session.expires_at.isoformat(),
        workflow_stage="registration",
    )
    return {
        "ok": True,
        "already_verified": False,
        "account_exists": account_exists,
        "registration_url": url,
        "expires_at": session.expires_at.isoformat(),
        "expires_in_minutes": max(int(getattr(settings, "IDENTITY_SESSION_TTL_MINUTES", 30) or 30), 5),
        "message": (
            "Send this secure, time-limited account link to the customer. Existing customers log in to link "
            "this WhatsApp number; new customers create an account and complete identity verification with "
            "their full legal name, residential address, national ID photo and live selfie. Their pending "
            "booking will resume here afterward."
        ),
    }


def tool_check_payment_status(context: ToolContext, **kwargs) -> dict:
    reference = str(kwargs.get("booking_reference") or "").strip().upper()
    if not reference:
        raise ToolError("booking_reference is required.", code="missing_reference")
    customer = _authorized_customer(context)
    booking = (
        Booking.objects.select_related("property", "property__location", "customer")
        .filter(reference=reference, customer=customer)
        .first()
    )
    if not booking:
        raise ToolError("No booking with that reference belongs to your account.", code="booking_not_found")
    tx = (
        PaymentTransaction.objects.filter(booking=booking)
        .order_by("-created_at")
        .first()
    )
    if tx and tx.status in (
        PaymentTransaction.STATUS_INITIATED,
        PaymentTransaction.STATUS_PENDING,
        PaymentTransaction.STATUS_EXPIRED,
        PaymentTransaction.STATUS_REFUND_PENDING,
    ):
        try:
            tx = refresh_payment_transaction(tx, source="whatsapp")
        except Exception as exc:
            logger.warning("WhatsApp payment refresh failed for %s: %s", tx.reference, exc)
    booking.refresh_from_db()
    if tx:
        tx.refresh_from_db()
    confirmed = booking.status in ("CONFIRMED", "COMPLETED") and booking.payment_status == "PAID"
    result = {
        "ok": True,
        "booking_reference": booking.reference,
        "property_title": booking.property.title,
        "booking_status": booking.status,
        "payment_status": booking.payment_status,
        "payment_reference": tx.reference if tx else None,
        "payment_transaction_status": tx.status if tx else "NOT_INITIATED",
        "amount": str(tx.amount if tx else booking.total_price),
        "currency": tx.currency if tx else booking.currency,
        "failure_reason": tx.failure_reason if tx else "",
        "requires_review": bool(tx and (tx.flagged_for_review or tx.status in ("LATE_PAYMENT", "REQUIRES_REVIEW"))),
        "confirmed": confirmed,
        "start_datetime": booking.start_datetime.isoformat(),
        "end_datetime": booking.end_datetime.isoformat(),
        "message": (
            "Payment is verified and the booking is confirmed."
            if confirmed
            else "Payment is NOT verified as successful yet."
        ),
    }
    if tx and tx.status == "LATE_PAYMENT":
        result["review_reason"] = tx.review_reason
    elif tx and tx.status == "REQUIRES_REVIEW":
        result["review_reason"] = tx.review_reason
    if confirmed:
        result["access_pin"] = booking.access_password
        result["access_instructions"] = (
            booking.access_instructions
            or booking.property.default_access_instructions
            or "Enter your PIN followed by # at the smart keypad beside the suite entrance."
        )
    context.update_state(
        booking_reference=booking.reference,
        booking_status=booking.status,
        payment_status=booking.payment_status,
        payment_reference=tx.reference if tx else None,
        payment_transaction_status=tx.status if tx else "NOT_INITIATED",
        workflow_stage="confirmed" if confirmed else ("awaiting_payment" if tx and tx.is_pending else "payment_review"),
    )
    return result


def tool_initiate_payment(context: ToolContext, **kwargs) -> dict:
    reference = str(kwargs.get("booking_reference") or "").strip().upper()
    if not reference:
        raise ToolError("booking_reference is required.", code="missing_reference")
    method = re.sub(r"[^A-Z]", "", str(kwargs.get("payment_method") or "MTN_MOMO").upper())
    if method in ("MOMO", "MTN", "MTNMOMO", "MOBILEMONEY", "MTNMOBILEMONEY"):
        method = "MTN_MOMO"
    if method != "MTN_MOMO":
        raise ToolError("Only MTN MoMo is currently supported for automated payment.", code="unsupported_payment_method")
    customer = _authorized_customer(context)
    booking = (
        Booking.objects.select_related("property", "property__location", "customer")
        .filter(reference=reference, customer=customer)
        .first()
    )
    if not booking:
        raise ToolError("No booking with that reference belongs to your account.", code="booking_not_found")
    phone = str(kwargs.get("customer_phone_number") or customer.phone or context.whatsapp_number).strip()
    try:
        tx = initiate_momo_payment(
            booking=booking,
            phone=phone,
            idempotency_key=f"whatsapp:{booking.reference}",
        )
    except MomoConfigurationError as exc:
        return {
            "ok": False,
            "error": {
                "code": "payment_unavailable",
                "message": str(exc),
            },
            "message": "MTN MoMo is not configured in this environment. Do not tell the customer payment succeeded.",
        }
    except PaymentError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    booking.refresh_from_db()
    context.update_state(
        booking_reference=booking.reference,
        booking_status=booking.status,
        payment_status="PENDING" if tx.is_pending else booking.payment_status,
        payment_reference=tx.reference,
        payment_transaction_status=tx.status,
        workflow_stage="awaiting_payment",
    )
    return {
        "ok": True,
        "payment": {
            "payment_reference": tx.reference,
            "transaction_status": tx.status,
            "booking_reference": booking.reference,
            "amount": str(tx.amount),
            "currency": tx.currency,
            "phone": tx.phone,
            "expires_at": tx.expires_at.isoformat() if tx.expires_at else None,
            "confirmed": False,
        },
        "message": (
            "Payment request sent. Please check your MTN MoMo phone and approve the transaction. "
            "The booking is NOT confirmed until MTN status is independently verified as successful."
        ),
    }


def tool_get_customer_bookings(context: ToolContext, **kwargs) -> dict:
    customer = _authorized_customer(context, kwargs.get("customer_id"))
    bookings = list(
        Booking.objects.filter(customer=customer)
        .select_related("property", "property__location")
        .order_by("-created_at")[:10]
    )
    return {
        "ok": True,
        "customer_id": customer.id,
        "count": len(bookings),
        "bookings": [_serialize_booking(booking) for booking in bookings],
    }


def tool_cancel_booking(context: ToolContext, **kwargs) -> dict:
    reference = str(kwargs.get("booking_reference") or "").strip().upper()
    if not reference:
        raise ToolError("booking_reference is required.", code="missing_reference")
    customer = _authorized_customer(context, kwargs.get("customer_id"))
    now = timezone.now()
    with transaction.atomic():
        booking = (
            Booking.objects.select_for_update()
            .select_related("property", "property__location", "customer")
            .filter(reference=reference, customer=customer)
            .first()
        )
        if not booking:
            raise ToolError("No booking with that reference belongs to your account.", code="booking_not_found")
        if booking.status in ("CANCELLED", "EXPIRED", "COMPLETED"):
            raise ToolError(
                f"This booking is already {booking.status.lower()} and cannot be cancelled.",
                code="invalid_booking_state",
            )
        if booking.start_datetime <= now:
            raise ToolError(
                "Bookings cannot be cancelled after the stay start time has passed. Contact support for help.",
                code="cancellation_window_closed",
            )
        was_paid = booking.payment_status == "PAID"
        booking.status = "CANCELLED"
        booking.save(update_fields=["status", "updated_at"])
        refund_required = bool(was_paid)
        escalation = None
        if refund_required:
            escalation = SupportEscalation.objects.create(
                conversation=context.conversation,
                customer=customer,
                booking_reference=booking.reference,
                reason="Paid booking cancelled - refund review required",
                details=(
                    f"Customer cancelled paid booking {booking.reference} before start time. "
                    f"Amount paid: {booking.total_price} {booking.currency}. Refund requires administrator review."
                ),
            )
    context.update_state(
        booking_reference=booking.reference,
        booking_status="CANCELLED",
        workflow_stage="cancelled",
    )
    return {
        "ok": True,
        "booking_reference": booking.reference,
        "booking_status": booking.status,
        "was_paid": was_paid,
        "refund_review_required": refund_required,
        "support_escalation_id": escalation.id if escalation else None,
        "message": (
            "Booking cancelled. Because it was paid, a ROOMZA administrator will review any applicable refund."
            if refund_required
            else "Booking cancelled and the suite time slot has been released."
        ),
    }


def tool_contact_support(context: ToolContext, **kwargs) -> dict:
    reason = str(kwargs.get("reason") or "").strip()
    if not reason:
        raise ToolError("reason is required.", code="missing_reason")
    customer = resolve_customer_by_phone(context.whatsapp_number)
    if context.customer and customer and context.customer.id != customer.id:
        customer = context.customer
    requested_id = kwargs.get("customer_id")
    if requested_id not in (None, "") and customer:
        try:
            if int(requested_id) != customer.id:
                raise ToolError("You can only escalate your own account.", code="unauthorized")
        except (TypeError, ValueError) as exc:
            raise ToolError("customer_id must be a number.", code="invalid_customer") from exc
    booking_reference = str(kwargs.get("booking_reference") or "").strip().upper()
    if booking_reference and customer:
        if not Booking.objects.filter(reference=booking_reference, customer=customer).exists():
            booking_reference = ""
    escalation = SupportEscalation.objects.create(
        conversation=context.conversation,
        customer=customer,
        booking_reference=booking_reference,
        reason=reason[:240],
        details=str(kwargs.get("details") or "").strip()[:2000],
    )
    context.update_state(
        support_escalation_id=escalation.id,
        workflow_stage="support_escalated",
    )
    return {
        "ok": True,
        "escalation_id": escalation.id,
        "status": escalation.status,
        "message": "A ROOMZA support specialist has been notified and will review this conversation. Do not promise a resolution time you cannot verify.",
    }


def _rental_customer(context: ToolContext, *, require_verified: bool = False) -> Customer:
    customer = resolve_customer_by_phone(context.whatsapp_number)
    if not customer or not customer.user_id:
        raise ToolError(
            "No ROOMZA customer account is linked to this WhatsApp number. Register or log in first.",
            code="registration_required",
        )
    if require_verified and not customer.identity_verified:
        raise ToolError(
            "Complete ROOMZA identity verification before requesting a viewing, paying rental fees or using landlord tools.",
            code="identity_verification_required",
        )
    return customer


def _rental_landlord(context: ToolContext):
    customer = _rental_customer(context, require_verified=True)
    landlord = LandlordProfile.objects.select_related("customer").filter(customer=customer).first()
    if not landlord:
        raise ToolError(
            "No ROOMZA landlord account is registered for this customer. Complete landlord registration in the Landlord Dashboard first.",
            code="landlord_registration_required",
        )
    if landlord.status == LandlordProfile.STATUS_SUSPENDED:
        raise ToolError("This landlord account is suspended. Contact ROOMZA support.", code="landlord_suspended")
    if not landlord.terms_accepted_at:
        raise ToolError("Accept the ROOMZA landlord terms in the Landlord Dashboard first.", code="landlord_terms_required")
    return landlord, customer


def tool_register_landlord_profile(context: ToolContext, **kwargs) -> dict:
    customer = _rental_customer(context, require_verified=True)
    if kwargs.get("terms_accepted") is not True:
        raise ToolError(
            "Ask the landlord to explicitly review and accept the ROOMZA landlord terms and conditions before registering.",
            code="terms_required",
        )
    try:
        profile = rental_services.register_landlord(
            customer,
            data={
                "business_name": kwargs.get("business_name") or customer.full_name,
                "contact_phone": kwargs.get("contact_phone") or customer.whatsapp_number or customer.phone,
                "preferred_contact": kwargs.get("preferred_contact") or "WHATSAPP",
                "terms_accepted": True,
                "terms_version": kwargs.get("terms_version"),
            },
            actor_user=customer.user,
        )
    except rental_services.RentalError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    context.update_state(workflow_stage="landlord_registered")
    return {
        "ok": True,
        "landlord_profile": {
            "landlord_id": profile.pk,
            "business_name": profile.business_name,
            "status": profile.status,
            "terms_version": profile.terms_version,
        },
        "message": (
            "Landlord profile registered using the linked ROOMZA account. The profile is PENDING verification. "
            "The landlord can now create draft listings and upload photos; every listing still requires ROOMZA moderation."
        ),
    }


def _rental_property_card(prop: RentalProperty, *, include_description: bool = False) -> dict:
    data = {
        "property_id": prop.id,
        "slug": prop.slug,
        "title": prop.title,
        "location": prop.location.name,
        "town": prop.town,
        "neighbourhood": prop.neighbourhood,
        "property_type": prop.property_type,
        "monthly_rent": str(prop.monthly_rent),
        "currency": prop.currency,
        "bedrooms": prop.bedrooms,
        "bathrooms": str(prop.bathrooms),
        "furnished": prop.furnished,
        "availability_status": prop.availability_status,
        "photo_count": prop.photos.count(),
    }
    if include_description:
        data.update(
            {
                "description": prop.description,
                "amenities": prop.amenities,
                "moderation_status": prop.moderation_status,
                "landlord_business_name": prop.landlord.business_name,
                "landlord_verified": prop.landlord.status == LandlordProfile.STATUS_VERIFIED,
                "viewing_request_count": prop.viewing_request_count,
                "successful_rental_count": prop.successful_rental_count,
            }
        )
    return data


def _rental_fee_summary(fee: RentalFee | None) -> dict | None:
    if not fee:
        return None
    return {
        "fee_id": fee.id,
        "fee_type": fee.fee_type,
        "fee_type_display": fee.get_fee_type_display(),
        "amount": str(fee.amount),
        "currency": fee.currency,
        "status": fee.status,
        "description": fee.description,
        "refundable": fee.fee_rule.refundable if fee.fee_rule_id else None,
        "refund_percentage": str(fee.fee_rule.refund_percentage) if fee.fee_rule_id else None,
        "refund_policy_note": fee.fee_rule.refund_policy_note if fee.fee_rule_id else "",
        "earned_at": fee.earned_at.isoformat() if fee.earned_at else None,
    }


def _rental_viewing_summary(viewing: ViewingRequest, *, include_contact: bool = False) -> dict:
    reservation, finder = rental_contacts.viewing_fee_records(viewing)
    appointment = getattr(viewing, "appointment", None)
    application = getattr(viewing, "application", None)
    latest_tx = (
        RentalTransaction.objects.filter(
            Q(rental_fee__viewing_request=viewing) | Q(allocations__rental_fee__viewing_request=viewing)
        )
        .distinct()
        .order_by("-created_at")
        .first()
    )
    seconds_remaining = max(0, int((viewing.landlord_response_deadline - timezone.now()).total_seconds()))
    fees = [row for row in (reservation, finder) if row is not None]
    total_amount = sum((row.amount for row in fees), Decimal("0.00"))
    due_amount = sum((row.amount for row in fees if row.status == RentalFee.STATUS_PAYABLE), Decimal("0.00"))
    paid_amount = sum((row.amount for row in fees if row.status == RentalFee.STATUS_PAID), Decimal("0.00"))
    contact_unlocked = rental_contacts.viewing_payment_complete(viewing)
    return {
        "reference": viewing.reference,
        "status": viewing.status,
        "status_display": viewing.get_status_display(),
        "property_id": viewing.rental_property_id,
        "property_slug": viewing.rental_property.slug,
        "property_title": viewing.rental_property.title,
        "preferred_datetime": viewing.preferred_datetime.isoformat(),
        "landlord_response_deadline": viewing.landlord_response_deadline.isoformat(),
        "seconds_remaining": seconds_remaining,
        "landlord_response": viewing.landlord_response,
        "reservation_fee": _rental_fee_summary(reservation),
        "finder_fee": _rental_fee_summary(finder),
        "tenant_payment_total_amount": str(total_amount),
        "tenant_payment_due_amount": str(due_amount),
        "tenant_payment_paid_amount": str(paid_amount),
        "tenant_payment_status": "PAID" if contact_unlocked else ("PARTIALLY_PAID" if paid_amount > 0 else ("UNPAID" if due_amount > 0 else "QUOTED")),
        "contact_unlocked": contact_unlocked,
        "landlord_contact": (
            rental_contacts.landlord_contact_for_viewing(viewing)
            if include_contact and contact_unlocked
            else None
        ),
        "appointment": (
            {
                "scheduled_for": appointment.scheduled_for.isoformat(),
                "status": appointment.status,
            }
            if appointment
            else None
        ),
        "application_reference": application.reference if application else None,
        "application_status": application.status if application else None,
        "latest_payment": _rental_payment_summary(latest_tx) if latest_tx else None,
    }


def _rental_payment_summary(tx: RentalTransaction) -> dict:
    return {
        "reference": tx.reference,
        "purpose": tx.purpose,
        "amount": str(tx.amount),
        "currency": tx.currency,
        "phone": tx.phone,
        "status": tx.status,
        "status_display": tx.get_status_display(),
        "confirmed": tx.status == RentalTransaction.STATUS_SUCCESSFUL,
        "failure_reason": tx.failure_reason,
        "flagged_for_review": tx.flagged_for_review,
        "review_reason": tx.review_reason,
        "expires_at": tx.expires_at.isoformat() if tx.expires_at else None,
    }


def _rental_application_summary(app: RentalApplication, *, include_contact: bool = False) -> dict:
    reservation, finder = rental_contacts.viewing_fee_records(app.viewing_request)
    fee_rows = [
        _rental_fee_summary(fee)
        for fee in (reservation, finder)
        if fee is not None
    ]
    ledger = rental_services.RentalSettlementLedger.objects.filter(rental_application=app).first()
    ledger_summary = None
    if ledger:
        balances = rental_services.ledger_balances(ledger)
        ledger_summary = {
            "ledger_id": ledger.pk,
            "status": ledger.status,
            "status_display": ledger.get_status_display(),
            "gross_tenant_payment": str(ledger.gross_tenant_payment),
            "roomza_finder_fee": str(ledger.roomza_finder_fee),
            "roomza_listing_fee": str(ledger.roomza_listing_fee),
            "landlord_payable": str(ledger.landlord_payable),
            "available_balance": str(balances["available_balance"]),
            "currency": ledger.currency,
        }
    contact_unlocked = rental_contacts.viewing_payment_complete(app.viewing_request)
    return {
        "application_id": app.id,
        "reference": app.reference,
        "status": app.status,
        "status_display": app.get_status_display(),
        "property_id": app.rental_property_id,
        "property_slug": app.rental_property.slug,
        "property_title": app.rental_property.title,
        "viewing_reference": app.viewing_request.reference,
        "tenant_completion_confirmed": bool(app.tenant_completion_confirmed_at),
        "landlord_completion_confirmed": bool(app.landlord_completion_confirmed_at),
        "landlord_completion_note": app.landlord_completion_note,
        "tenant_completion_note": app.tenant_completion_note,
        "completed_at": app.completed_at.isoformat() if app.completed_at else None,
        "finder_fee_due": app.finder_fee_due,
        "fees": fee_rows,
        "settlement": ledger_summary,
        "contact_unlocked": contact_unlocked,
        "landlord_contact": (
            rental_contacts.landlord_contact_for_viewing(app.viewing_request)
            if include_contact and contact_unlocked
            else None
        ),
    }


def _rental_property_for_tool(property_id=None, slug=None, *, include_non_public: bool = False) -> RentalProperty:
    qs = RentalProperty.objects.select_related("landlord", "landlord__customer", "location").prefetch_related("photos")
    if not include_non_public:
        qs = qs.filter(moderation_status="APPROVED", archived_at__isnull=True)
    if property_id not in (None, ""):
        try:
            prop = qs.filter(pk=int(property_id)).first()
        except (TypeError, ValueError):
            prop = None
    elif slug:
        prop = qs.filter(slug=str(slug)).first()
    else:
        raise ToolError("Provide property_id or slug.", code="missing_property")
    if not prop or (not include_non_public and not prop.is_published):
        raise ToolError("Rental property not found.", code="property_not_found")
    return prop


def _parse_rental_viewing_datetime(kwargs: dict):
    raw_dt = kwargs.get("preferred_datetime")
    if raw_dt:
        try:
            parsed = datetime.fromisoformat(str(raw_dt).replace("Z", "+00:00"))
        except ValueError as exc:
            raise ToolError("preferred_datetime must be ISO date-time.", code="invalid_viewing_time") from exc
        if timezone.is_naive(parsed):
            parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
        return parsed
    date_raw = kwargs.get("preferred_date")
    time_raw = kwargs.get("preferred_time")
    if not date_raw or not time_raw:
        raise ToolError("Provide preferred_datetime or preferred_date and preferred_time.", code="missing_viewing_time")
    try:
        parsed_date = date.fromisoformat(str(date_raw)[:10])
        time_match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(time_raw).strip())
        if not time_match:
            raise ValueError("time")
        hour, minute = int(time_match.group(1)), int(time_match.group(2))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError("time")
        parsed = datetime(parsed_date.year, parsed_date.month, parsed_date.day, hour, minute)
    except ValueError as exc:
        raise ToolError("Use preferred_date YYYY-MM-DD and preferred_time HH:MM.", code="invalid_viewing_time") from exc
    return timezone.make_aware(parsed, timezone.get_current_timezone())


def _resolve_rental_location(value) -> Location:
    raw = str(value or "").strip()
    if not raw:
        raise ToolError("Provide the Eswatini location/town for the rental property.", code="missing_location")
    if raw.isdigit():
        location = Location.objects.filter(pk=int(raw)).first()
    else:
        location = (
            Location.objects.filter(slug__iexact=raw).first()
            or Location.objects.filter(name__icontains=raw).first()
            or Location.objects.filter(region__icontains=raw).first()
        )
    if not location:
        raise ToolError(
            f"Location '{raw}' was not found in ROOMZA Eswatini locations. Ask the landlord to confirm the town/area.",
            code="invalid_location",
        )
    return location


def _decimal_arg(value, field_name: str) -> Decimal:
    try:
        return Decimal(str(value).replace(",", "").replace("E", "").strip())
    except Exception as exc:
        raise ToolError(f"{field_name} must be a valid number.", code="invalid_number") from exc


def tool_search_rental_properties(context: ToolContext, **kwargs) -> dict:
    qs = (
        RentalProperty.objects.filter(
            moderation_status="APPROVED",
            archived_at__isnull=True,
            availability_status__in=["AVAILABLE", "RESERVED"],
        )
        .select_related("landlord", "location")
        .prefetch_related("photos")
    )
    location = str(kwargs.get("location") or "").strip()
    if location:
        qs = qs.filter(
            Q(location__slug__iexact=location)
            | Q(location__name__icontains=location)
            | Q(town__icontains=location)
            | Q(neighbourhood__icontains=location)
        )
    if kwargs.get("property_type"):
        qs = qs.filter(property_type=str(kwargs["property_type"]).upper())
    if kwargs.get("furnished"):
        qs = qs.filter(furnished=str(kwargs["furnished"]).upper())
    if kwargs.get("bedrooms") not in (None, ""):
        try:
            qs = qs.filter(bedrooms=int(kwargs["bedrooms"]))
        except (TypeError, ValueError):
            pass
    if kwargs.get("min_bedrooms") not in (None, ""):
        try:
            qs = qs.filter(bedrooms__gte=int(kwargs["min_bedrooms"]))
        except (TypeError, ValueError):
            pass
    for key, lookup in (("min_rent", "monthly_rent__gte"), ("max_rent", "monthly_rent__lte"), ("budget", "monthly_rent__lte")):
        if kwargs.get(key) not in (None, ""):
            try:
                qs = qs.filter(**{lookup: _decimal_arg(kwargs[key], key)})
            except ToolError:
                pass
    search = str(kwargs.get("search") or "").strip()
    if search:
        qs = qs.filter(
            Q(title__icontains=search)
            | Q(description__icontains=search)
            | Q(town__icontains=search)
            | Q(neighbourhood__icontains=search)
            | Q(location__name__icontains=search)
        )
    qs = qs.order_by("-featured", "-created_at")[:10]
    cards = [_rental_property_card(prop) for prop in qs]
    context.update_state(
        last_rental_search={
            "location": location,
            "result_property_ids": [card["property_id"] for card in cards],
        },
        workflow_stage="rental_search",
    )
    return {
        "ok": True,
        "results_count": len(cards),
        "properties": cards,
        "message": (
            "Present only these real rental listings and their actual monthly prices. "
            "Do not claim a property is available beyond the returned availability_status."
        ),
    }


def tool_get_rental_property_details(context: ToolContext, **kwargs) -> dict:
    prop = _rental_property_for_tool(kwargs.get("property_id"), kwargs.get("slug"))
    data = _rental_property_card(prop, include_description=True)
    data["fees"] = quote_rental_fees(prop)
    return {"ok": True, "property": data}


def tool_calculate_rental_fees(context: ToolContext, **kwargs) -> dict:
    prop = _rental_property_for_tool(kwargs.get("property_id"), kwargs.get("slug"))
    raw_types = kwargs.get("fee_types") or []
    if isinstance(raw_types, str):
        raw_types = [item.strip().upper() for item in raw_types.split(",") if item.strip()]
    fee_types = [str(item).upper() for item in raw_types] or None
    try:
        quotes = quote_rental_fees(prop, fee_types)
    except ValueError as exc:
        raise ToolError(str(exc), code="invalid_fee_type") from exc
    return {
        "ok": True,
        "property_id": prop.id,
        "property_slug": prop.slug,
        "monthly_rent": str(prop.monthly_rent),
        "currency": prop.currency,
        "fees": quotes,
        "message": "Explain these configured fees and refund terms before any payment. Never invent fee amounts.",
    }


def tool_request_property_viewing(context: ToolContext, **kwargs) -> dict:
    customer = _rental_customer(context, require_verified=True)
    prop = _rental_property_for_tool(kwargs.get("property_id"), kwargs.get("slug"))
    preferred = _parse_rental_viewing_datetime(kwargs)
    try:
        viewing = rental_services.create_viewing_request(
            customer,
            prop,
            preferred_datetime=preferred,
            actor_user=customer.user,
        )
    except rental_services.RentalError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    viewing = (
        ViewingRequest.objects.select_related(
            "tenant",
            "rental_property",
            "rental_property__landlord",
            "reservation_fee",
            "reservation_fee__fee_rule",
            "appointment",
            "application",
        )
        .prefetch_related("reservation_fee__transactions")
        .get(pk=viewing.pk)
    )
    context.update_state(
        last_viewing_reference=viewing.reference,
        workflow_stage="rental_viewing_awaiting_landlord",
    )
    return {
        "ok": True,
        "viewing_request": _rental_viewing_summary(viewing, include_contact=True),
        "response_window_seconds": max(
            int(getattr(settings, "RENTAL_VIEWING_RESPONSE_TIMEOUT_SECONDS", 300) or 300), 30
        ),
        "message": (
            "Viewing request created. The landlord has five minutes to confirm availability on WhatsApp. "
            "Do not promise the viewing until the landlord confirms and the reservation fee is paid."
        ),
    }


def tool_check_viewing_status(context: ToolContext, **kwargs) -> dict:
    customer = _rental_customer(context, require_verified=False)
    reference = str(kwargs.get("viewing_reference") or "").strip().upper()
    if not reference:
        reference = str((context.conversation.state or {}).get("last_viewing_reference") or "").strip().upper()
    if not reference:
        raise ToolError("Provide viewing_reference.", code="missing_reference")
    rental_services.expire_overdue_viewing_requests()
    viewing = (
        ViewingRequest.objects.select_related(
            "tenant",
            "rental_property",
            "rental_property__landlord",
            "reservation_fee",
            "reservation_fee__fee_rule",
            "appointment",
            "application",
        )
        .prefetch_related("reservation_fee__transactions")
        .filter(reference=reference, tenant=customer)
        .first()
    )
    if not viewing:
        raise ToolError("No viewing request with that reference belongs to your account.", code="viewing_not_found")
    return {"ok": True, "viewing_request": _rental_viewing_summary(viewing, include_contact=True)}


def tool_get_customer_rental_requests(context: ToolContext, **kwargs) -> dict:
    customer = _rental_customer(context, require_verified=False)
    rental_services.expire_overdue_viewing_requests()
    viewings = (
        ViewingRequest.objects.select_related(
            "tenant",
            "rental_property",
            "rental_property__landlord",
            "reservation_fee",
            "reservation_fee__fee_rule",
            "appointment",
            "application",
        )
        .prefetch_related("reservation_fee__transactions")
        .filter(tenant=customer)
        .order_by("-created_at")[:10]
    )
    applications = (
        RentalApplication.objects.select_related(
            "rental_property", "rental_property__landlord", "tenant", "viewing_request"
        )
        .prefetch_related("fees")
        .filter(tenant=customer)
        .order_by("-created_at")[:10]
    )
    return {
        "ok": True,
        "viewing_requests": [_rental_viewing_summary(viewing, include_contact=True) for viewing in viewings],
        "rental_applications": [_rental_application_summary(app, include_contact=True) for app in applications],
    }


def _find_rental_fee_for_customer(customer, kwargs: dict) -> RentalFee:
    fee_id = kwargs.get("fee_id")
    if fee_id not in (None, ""):
        try:
            fee = RentalFee.objects.select_related("rental_property", "landlord", "tenant", "rental_application", "viewing_request").filter(pk=int(fee_id)).first()
        except (TypeError, ValueError):
            fee = None
        if not fee:
            raise ToolError("Rental fee not found.", code="fee_not_found")
        if not fee.payer_customer or fee.payer_customer.pk != customer.pk:
            raise ToolError("You can only pay fees assigned to your own account.", code="forbidden_fee")
        return fee
    viewing_ref = str(kwargs.get("viewing_reference") or "").strip().upper()
    if viewing_ref:
        viewing = ViewingRequest.objects.select_related("reservation_fee").filter(reference=viewing_ref, tenant=customer).first()
        if not viewing:
            raise ToolError("Viewing request not found for your account.", code="viewing_not_found")
        reservation, finder = rental_contacts.viewing_fee_records(viewing)
        fee = reservation or finder
        if not fee:
            raise ToolError("This viewing request has no payable tenant fees.", code="fee_not_found")
        return RentalFee.objects.select_related("rental_property", "landlord", "tenant", "viewing_request").get(pk=fee.pk)
    app_ref = str(kwargs.get("application_reference") or "").strip().upper()
    if app_ref:
        application = RentalApplication.objects.select_related("rental_property", "landlord", "tenant", "viewing_request").filter(reference=app_ref, tenant=customer).first()
        if not application:
            raise ToolError("Rental application not found for your account.", code="application_not_found")
        reservation, finder = rental_contacts.viewing_fee_records(application.viewing_request)
        fee = finder or reservation
        if not fee:
            raise ToolError("No finder's fee is recorded for that rental application.", code="fee_not_found")
        return RentalFee.objects.select_related("rental_property", "landlord", "tenant", "viewing_request").get(pk=fee.pk)
    raise ToolError("Provide fee_id, viewing_reference or application_reference.", code="missing_fee")


def tool_initiate_rental_payment(context: ToolContext, **kwargs) -> dict:
    customer = _rental_customer(context, require_verified=True)
    fee = _find_rental_fee_for_customer(customer, kwargs)
    phone = str(kwargs.get("phone") or customer.whatsapp_number or customer.phone or "").strip()
    if not phone:
        raise ToolError("Provide the MTN MoMo phone number for the payment prompt.", code="missing_phone")
    try:
        tx = rental_payments.initiate_rental_momo_payment(
            fee=fee,
            phone=phone,
            idempotency_key=kwargs.get("idempotency_key"),
            actor_customer=customer,
        )
    except rental_payments.RentalPaymentError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    context.update_state(
        last_rental_payment_reference=tx.reference,
        last_rental_fee_id=fee.id,
        workflow_stage="rental_payment_pending",
    )
    allocations = list(tx.allocations.select_related("rental_fee"))
    return {
        "ok": True,
        "payment": _rental_payment_summary(tx),
        "fee": {
            "fee_id": fee.id,
            "fee_type": fee.fee_type,
            "amount": str(fee.amount),
            "currency": fee.currency,
            "status": fee.status,
            "description": fee.description,
        },
        "fees": [_rental_fee_summary(item.rental_fee) for item in allocations] or [_rental_fee_summary(fee)],
        "contact_unlocked": False,
        "message": (
            "Rental payment request accepted by MTN MoMo for customer approval. It is NOT paid yet; "
            "only check_rental_payment_status with confirmed=true proves payment, and landlord contact "
            "remains hidden until verified successful payment of all required tenant fees."
        ),
    }


def tool_check_rental_payment_status(context: ToolContext, **kwargs) -> dict:
    customer = _rental_customer(context, require_verified=False)
    reference = str(kwargs.get("payment_reference") or "").strip()
    if not reference:
        reference = str((context.conversation.state or {}).get("last_rental_payment_reference") or "").strip()
    fee_id = kwargs.get("fee_id") or (context.conversation.state or {}).get("last_rental_fee_id")
    tx = None
    if reference:
        tx = RentalTransaction.objects.select_related("rental_fee", "rental_fee__rental_property").filter(
            reference=reference, payer_customer=customer
        ).first()
    elif fee_id:
        try:
            fee = RentalFee.objects.select_related("rental_property", "tenant", "landlord", "landlord__customer").filter(pk=int(fee_id)).first()
        except (TypeError, ValueError):
            fee = None
        if fee and fee.payer_customer and fee.payer_customer.pk == customer.pk:
            tx = (
                RentalTransaction.objects.select_related("rental_fee", "rental_fee__rental_property")
                .filter(Q(rental_fee=fee) | Q(allocations__rental_fee=fee), payer_customer=customer)
                .distinct()
                .order_by("-created_at")
                .first()
            )
    if not tx:
        raise ToolError("No rental payment transaction found for your account.", code="payment_not_found")
    if tx.status in (RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING, RentalTransaction.STATUS_EXPIRED):
        tx = rental_payments.refresh_rental_transaction(tx, source="whatsapp")
    fee_ids = list(tx.allocations.values_list("rental_fee_id", flat=True)) or [tx.rental_fee_id]
    fees = list(RentalFee.objects.select_related("rental_property", "viewing_request", "rental_application").filter(pk__in=fee_ids))
    confirmed = tx.status == RentalTransaction.STATUS_SUCCESSFUL and all(
        item.status in (RentalFee.STATUS_PAID, RentalFee.STATUS_WAIVED) for item in fees
    )
    viewing = None
    for item in fees:
        if item.viewing_request_id:
            viewing = item.viewing_request
            break
    contact_unlocked = bool(confirmed and viewing and rental_contacts.viewing_payment_complete(viewing))
    primary_fee = next((item for item in fees if item.pk == tx.rental_fee_id), fees[0] if fees else None)
    return {
        "ok": True,
        "payment": _rental_payment_summary(tx),
        "fees": [_rental_fee_summary(item) for item in fees],
        "fee_status": primary_fee.status if primary_fee else None,
        "confirmed": confirmed,
        "contact_unlocked": contact_unlocked,
        "landlord_contact": (
            rental_contacts.landlord_contact_for_viewing(viewing)
            if contact_unlocked and viewing
            else None
        ),
        "viewing_reference": viewing.reference if viewing else None,
        "application_reference": (
            primary_fee.rental_application.reference if primary_fee and primary_fee.rental_application_id else None
        ),
        "message": (
            "Payment is independently verified and confirmed. Landlord contact is unlocked for this paying tenant."
            if confirmed
            else "Payment is not confirmed as completed. Do not tell the customer it is paid and do not reveal landlord contact details."
        ),
    }


def tool_cancel_eligible_reservation(context: ToolContext, **kwargs) -> dict:
    customer = _rental_customer(context, require_verified=False)
    reference = str(kwargs.get("reference") or kwargs.get("viewing_reference") or kwargs.get("booking_reference") or "").strip().upper()
    if not reference:
        raise ToolError("Provide the reservation or viewing reference to cancel.", code="missing_reference")
    reason = str(kwargs.get("reason") or kwargs.get("note") or "").strip()
    if reference.startswith("RMZV-"):
        try:
            viewing = rental_services.cancel_viewing_request(customer, reference, reason=reason, actor_user=customer.user)
        except rental_services.RentalError as exc:
            raise ToolError(str(exc), code=exc.code) from exc
        return {
            "ok": True,
            "reference": viewing.reference,
            "status": viewing.status,
            "message": (
                "Viewing request cancelled. Refunds for any verified paid tenant fees are not automatic payouts: "
                "ROOMZA creates refund requests under the configured fee policy for administrator review and manual processing."
            ),
        }
    if reference.startswith("RMZA-"):
        application = RentalApplication.objects.select_related("rental_property", "rental_property__landlord").filter(
            reference=reference, tenant=customer
        ).first()
        if not application:
            raise ToolError("Rental application not found for your account.", code="application_not_found")
        try:
            application = rental_services.cancel_rental_application(
                application.pk, actor_role="TENANT", customer=customer, reason=reason, actor_user=customer.user
            )
        except rental_services.RentalError as exc:
            raise ToolError(str(exc), code=exc.code) from exc
        return {"ok": True, "reference": application.reference, "status": application.status, "message": "Rental application cancelled."}
    if reference.startswith("RMZ-"):
        result = tool_cancel_booking(context, booking_reference=reference)
        return result
    raise ToolError("Provide a ROOMZA viewing, rental application or booking reference.", code="invalid_reference")


def _property_data_from_landlord_kwargs(kwargs: dict, *, partial: bool = False) -> dict:
    data = {}
    if kwargs.get("title") not in (None, ""):
        data["title"] = str(kwargs["title"]).strip()[:180]
    if kwargs.get("description") not in (None, ""):
        data["description"] = str(kwargs["description"]).strip()
    if kwargs.get("location") not in (None, ""):
        data["location"] = _resolve_rental_location(kwargs["location"])
    if kwargs.get("town") not in (None, ""):
        data["town"] = str(kwargs["town"]).strip()[:120]
    if kwargs.get("neighbourhood") not in (None, ""):
        data["neighbourhood"] = str(kwargs["neighbourhood"]).strip()[:160]
    if kwargs.get("address_hint") not in (None, ""):
        data["address_hint"] = str(kwargs["address_hint"]).strip()[:240]
    if kwargs.get("property_type") not in (None, ""):
        value = str(kwargs["property_type"]).strip().upper()
        if value not in dict(RentalProperty.PROPERTY_TYPE_CHOICES):
            raise ToolError("Property type must be HOUSE, APARTMENT, TOWNHOUSE, ROOM, COTTAGE or OTHER.", code="invalid_property_type")
        data["property_type"] = value
    if kwargs.get("monthly_rent") not in (None, ""):
        rent = _decimal_arg(kwargs["monthly_rent"], "monthly_rent")
        if rent <= 0:
            raise ToolError("Monthly rent must be greater than zero.", code="invalid_rent")
        data["monthly_rent"] = rent
    if kwargs.get("bedrooms") not in (None, ""):
        try:
            data["bedrooms"] = int(kwargs["bedrooms"])
        except (TypeError, ValueError) as exc:
            raise ToolError("bedrooms must be a whole number.", code="invalid_bedrooms") from exc
    if kwargs.get("bathrooms") not in (None, ""):
        data["bathrooms"] = _decimal_arg(kwargs["bathrooms"], "bathrooms")
    if kwargs.get("furnished") not in (None, ""):
        value = str(kwargs["furnished"]).strip().upper().replace("-", "_").replace(" ", "_")
        aliases = {"YES": "FURNISHED", "NO": "UNFURNISHED", "SEMI": "SEMI_FURNISHED"}
        value = aliases.get(value, value)
        if value not in dict(RentalProperty.FURNISHED_CHOICES):
            raise ToolError("Furnished status must be FURNISHED, SEMI_FURNISHED or UNFURNISHED.", code="invalid_furnished")
        data["furnished"] = value
    if kwargs.get("amenities") is not None:
        amenities = kwargs.get("amenities")
        if isinstance(amenities, str):
            amenities = [item.strip() for item in amenities.split(",") if item.strip()]
        if isinstance(amenities, list):
            data["amenities"] = [str(item).strip()[:80] for item in amenities if str(item).strip()][:60]
    if kwargs.get("ownership_authorization") not in (None, ""):
        data["ownership_authorization"] = str(kwargs["ownership_authorization"]).strip()
    elif kwargs.get("authorization_confirmed") is True:
        data["ownership_authorization"] = f"Landlord confirmed ownership/authorisation of the property via WhatsApp on {timezone.localdate().isoformat()}."
    if not partial:
        missing = []
        required = ["title", "description", "location", "property_type", "monthly_rent", "bedrooms", "bathrooms", "furnished"]
        for key in required:
            if key not in data:
                missing.append(key)
        if not data.get("ownership_authorization"):
            missing.append("ownership_authorization or authorization_confirmed")
        if missing:
            raise ToolError(
                "Ask the landlord for the missing property details before creating the draft: " + ", ".join(missing) + ".",
                code="missing_property_fields",
            )
        if len(data.get("description") or "") < 20:
            raise ToolError("Ask for a fuller property description before creating the listing.", code="description_too_short")
    return data


def tool_create_property_listing(context: ToolContext, **kwargs) -> dict:
    landlord, customer = _rental_landlord(context)
    data = _property_data_from_landlord_kwargs(kwargs, partial=False)
    extracted = {
        "title": data["title"],
        "description": data["description"],
        "location": data["location"].name,
        "town": data.get("town", ""),
        "neighbourhood": data.get("neighbourhood", ""),
        "property_type": data["property_type"],
        "monthly_rent": str(data["monthly_rent"]),
        "bedrooms": data["bedrooms"],
        "bathrooms": str(data["bathrooms"]),
        "furnished": data["furnished"],
        "amenities": data.get("amenities", []),
        "ownership_authorization_recorded": bool(data.get("ownership_authorization")),
    }
    if kwargs.get("confirm_details") is not True:
        return {
            "ok": True,
            "needs_confirmation": True,
            "draft_property": extracted,
            "message": "Show the landlord this extracted property summary and ask them to confirm it before calling create_property_listing again with confirm_details=true.",
        }
    try:
        prop = rental_services.create_rental_property(landlord, data=data, actor_user=customer.user)
    except rental_services.RentalError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    context.update_state(
        last_landlord_property_id=prop.id,
        workflow_stage="landlord_listing_draft",
    )
    return {
        "ok": True,
        "property": _rental_property_card(prop, include_description=True) | {"moderation_status": prop.moderation_status},
        "message": (
            "Draft rental listing created and NOT published. Ask the landlord for property photographs. "
            "After photos are attached and the landlord confirms all information, call update_property_listing with submit_for_moderation=true."
        ),
    }


def tool_update_property_listing(context: ToolContext, **kwargs) -> dict:
    landlord, customer = _rental_landlord(context)
    prop = None
    if kwargs.get("property_id") not in (None, ""):
        try:
            prop = RentalProperty.objects.select_related("landlord", "location").filter(
                pk=int(kwargs["property_id"]), landlord=landlord
            ).first()
        except (TypeError, ValueError):
            prop = None
    elif kwargs.get("slug"):
        prop = RentalProperty.objects.select_related("landlord", "location").filter(slug=str(kwargs["slug"]), landlord=landlord).first()
    if not prop:
        raise ToolError("Rental property not found for your landlord account.", code="property_not_found")
    submit = bool(kwargs.get("submit_for_moderation"))
    data = _property_data_from_landlord_kwargs(kwargs, partial=True)
    if not data and not submit:
        raise ToolError("Provide property fields to update or set submit_for_moderation=true.", code="missing_updates")
    if submit and kwargs.get("confirm_details") is not True:
        raise ToolError(
            "Confirm the extracted property details with the landlord first, then submit with confirm_details=true.",
            code="confirmation_required",
        )
    try:
        if data:
            prop = rental_services.update_rental_property(prop, data=data, actor_user=customer.user)
        if submit:
            prop = rental_services.submit_rental_property(prop, actor_user=customer.user)
    except rental_services.RentalError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    prop.refresh_from_db()
    return {
        "ok": True,
        "property": _rental_property_card(prop, include_description=True) | {
            "moderation_status": prop.moderation_status,
            "availability_status": prop.availability_status,
            "rejection_reason": prop.rejection_reason,
        },
        "message": (
            "Listing submitted for ROOMZA moderation. It is NOT published until an administrator approves it."
            if submit
            else "Draft listing updated. It remains unpublished."
        ),
    }


def tool_upload_property_photos(context: ToolContext, **kwargs) -> dict:
    from django.core.files.base import ContentFile
    from apps.whatsapp.models import WhatsAppMessage

    landlord, customer = _rental_landlord(context)
    try:
        prop = RentalProperty.objects.select_related("landlord", "location").filter(
            pk=int(kwargs.get("property_id")), landlord=landlord
        ).first()
    except (TypeError, ValueError):
        prop = None
    if not prop:
        raise ToolError("Provide a property_id belonging to your landlord account.", code="property_not_found")
    qs = WhatsAppMessage.objects.filter(
        conversation=context.conversation, direction=WhatsAppMessage.DIRECTION_INBOUND
    ).exclude(media_file="").order_by("-created_at")
    if kwargs.get("message_id") not in (None, ""):
        try:
            qs = qs.filter(pk=int(kwargs["message_id"]))
        except (TypeError, ValueError):
            qs = qs.none()
    message = qs.first()
    if not message or not message.media_file:
        raise ToolError("Ask the landlord to send a property photo on WhatsApp first.", code="photo_required")
    mime = (message.media_mime_type or "image/jpeg").lower()
    if mime not in {"image/jpeg", "image/png", "image/webp"}:
        raise ToolError("Property photos must be JPG, PNG or WEBP images.", code="invalid_photo_type")
    try:
        message.media_file.open("rb")
        content = message.media_file.read()
    finally:
        try:
            message.media_file.close()
        except Exception:
            pass
    filename = f"whatsapp-rental-{message.pk}.{'png' if 'png' in mime else ('webp' if 'webp' in mime else 'jpg')}"
    upload = ContentFile(content, name=filename)
    try:
        photo = rental_services.add_rental_property_photo(
            prop,
            image_file=upload,
            content_type=mime,
            caption=str(kwargs.get("caption") or "")[:200],
            actor_user=customer.user,
        )
    except rental_services.RentalError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    prop.refresh_from_db()
    return {
        "ok": True,
        "photo_id": photo.id,
        "photo_count": prop.photos.count(),
        "message": "Property photo stored securely and attached to the draft listing. Ask for more photos or confirm details before submitting.",
    }


def tool_report_property_unavailable(context: ToolContext, **kwargs) -> dict:
    landlord, customer = _rental_landlord(context)
    try:
        property_id = int(kwargs.get("property_id"))
    except (TypeError, ValueError) as exc:
        raise ToolError("Provide the property_id.", code="missing_property") from exc
    try:
        incident = rental_services.report_property_unavailable(
            landlord,
            property_id,
            note=str(kwargs.get("note") or kwargs.get("reason") or ""),
            viewing_reference=str(kwargs.get("viewing_reference") or ""),
            actor_user=customer.user,
        )
    except rental_services.RentalError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    return {
        "ok": True,
        "incident_id": incident.id,
        "incident_type": incident.incident_type,
        "status": incident.status,
        "message": (
            "Property marked unavailable and a landlord incident was recorded for ROOMZA review. "
            "Any tenant viewing linked to this report has been notified and may request a refund; do not promise a refund outcome."
        ),
    }


def tool_get_landlord_properties(context: ToolContext, **kwargs) -> dict:
    landlord, _customer = _rental_landlord(context)
    qs = RentalProperty.objects.filter(landlord=landlord).select_related("location", "landlord").prefetch_related("photos").order_by("-created_at")
    cards = []
    for prop in qs:
        card = _rental_property_card(prop, include_description=True)
        card["rejection_reason"] = prop.rejection_reason
        cards.append(card)
    return {"ok": True, "properties_count": len(cards), "properties": cards}


def tool_update_property_availability(context: ToolContext, **kwargs) -> dict:
    landlord, customer = _rental_landlord(context)
    try:
        prop = RentalProperty.objects.select_related("landlord", "location").filter(pk=int(kwargs.get("property_id")), landlord=landlord).first()
    except (TypeError, ValueError):
        prop = None
    if not prop:
        raise ToolError("Rental property not found for your landlord account.", code="property_not_found")
    status_value = str(kwargs.get("availability_status") or "").strip().upper()
    try:
        prop = rental_services.set_rental_property_availability(prop, status_value, actor_user=customer.user)
    except rental_services.RentalError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    return {"ok": True, "property": _rental_property_card(prop), "message": f"Property availability updated to {prop.availability_status}."}


def _tool_landlord_respond(context: ToolContext, response: str, kwargs: dict) -> dict:
    landlord, customer = _rental_landlord(context)
    reference = str(kwargs.get("viewing_reference") or kwargs.get("reference") or "").strip().upper()
    if not reference:
        raise ToolError("Provide viewing_reference.", code="missing_reference")
    try:
        viewing, outcome = rental_services.respond_to_viewing_request(
            reference,
            response,
            channel="WHATSAPP",
            note=str(kwargs.get("note") or ""),
            actor_user=customer.user,
            actor_landlord=landlord,
        )
    except rental_services.RentalError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    if outcome in ("expired", "expired_late"):
        notification_failed = rental_notifications.landlord_notification_failed(viewing)
        raise ToolError(
            (
                "The confirmation prompt could not be confirmed as delivered, so this viewing request expired without a missed-response penalty. A late response cannot approve it."
                if notification_failed
                else "The five-minute landlord response window has expired. Late responses cannot approve an expired request; the missed response was recorded."
            ),
            code="viewing_expired",
        )
    viewing = (
        ViewingRequest.objects.select_related(
            "tenant",
            "rental_property",
            "rental_property__landlord",
            "reservation_fee",
            "reservation_fee__fee_rule",
            "appointment",
            "application",
        )
        .prefetch_related("reservation_fee__transactions")
        .get(pk=viewing.pk)
    )
    message = {
        "available": "Availability confirmed. The tenant has been sent the reservation fee payment details. The viewing is not confirmed until payment is independently verified.",
        "available_waived": "Availability confirmed and the reservation fee is waived; the viewing appointment is confirmed and the tenant has been notified.",
        "unavailable": "Property marked unavailable for this request. The viewing request was declined and the tenant has been notified.",
        "contact_me": "The request is recorded as Contact me. The viewing is not confirmed; ROOMZA support should follow up.",
        "already_responded": "This viewing request was already answered with the same response.",
    }.get(outcome, "Viewing response recorded.")
    return {"ok": True, "outcome": outcome, "viewing_request": _rental_viewing_summary(viewing), "message": message}


def tool_confirm_property_availability(context: ToolContext, **kwargs) -> dict:
    return _tool_landlord_respond(context, ViewingRequest.RESPONSE_AVAILABLE, kwargs)


def tool_reject_viewing_request(context: ToolContext, **kwargs) -> dict:
    return _tool_landlord_respond(context, ViewingRequest.RESPONSE_UNAVAILABLE, kwargs)


def tool_get_landlord_viewing_requests(context: ToolContext, **kwargs) -> dict:
    landlord, _customer = _rental_landlord(context)
    rental_services.expire_overdue_viewing_requests()
    qs = (
        ViewingRequest.objects.select_related(
            "tenant",
            "rental_property",
            "rental_property__landlord",
            "reservation_fee",
            "reservation_fee__fee_rule",
            "appointment",
            "application",
        )
        .prefetch_related("reservation_fee__transactions")
        .filter(rental_property__landlord=landlord)
        .order_by("-created_at")
    )
    status_filter = str(kwargs.get("status") or "").strip().upper()
    if status_filter:
        qs = qs.filter(status=status_filter)
    return {"ok": True, "viewing_requests": [_rental_viewing_summary(v) for v in qs[:20]]}


def tool_get_landlord_rental_activity(context: ToolContext, **kwargs) -> dict:
    landlord, _customer = _rental_landlord(context)
    applications = (
        RentalApplication.objects.select_related(
            "rental_property", "rental_property__landlord", "tenant", "viewing_request"
        )
        .prefetch_related("fees")
        .filter(rental_property__landlord=landlord)
        .order_by("-created_at")[:20]
    )
    fees = RentalFee.objects.select_related("rental_property").filter(landlord=landlord).order_by("-created_at")[:20]
    return {
        "ok": True,
        "landlord": {
            "business_name": landlord.business_name,
            "status": landlord.status,
            "reliability_score": str(landlord.reliability_score),
            "response_rate": str(landlord.response_rate),
            "missed_viewing_responses": landlord.missed_viewing_responses,
            "successful_rentals": landlord.successful_rentals,
        },
        "rental_applications": [_rental_application_summary(app) for app in applications],
        "fees": [
            {
                "fee_id": fee.id,
                "fee_type": fee.fee_type,
                "property_title": fee.rental_property.title,
                "amount": str(fee.amount),
                "currency": fee.currency,
                "status": fee.status,
                "description": fee.description,
            }
            for fee in fees
        ],
    }


def tool_confirm_rental_completion(context: ToolContext, **kwargs) -> dict:
    landlord, customer = _rental_landlord(context)
    application = None
    if kwargs.get("application_id") not in (None, ""):
        try:
            application = RentalApplication.objects.select_related("rental_property", "rental_property__landlord").filter(
                pk=int(kwargs["application_id"]), rental_property__landlord=landlord
            ).first()
        except (TypeError, ValueError):
            application = None
    elif kwargs.get("application_reference"):
        application = RentalApplication.objects.select_related("rental_property", "rental_property__landlord").filter(
            reference=str(kwargs["application_reference"]).strip().upper(),
            rental_property__landlord=landlord,
        ).first()
    if not application:
        raise ToolError("Rental application not found for your landlord account.", code="application_not_found")
    try:
        application = rental_services.confirm_rental_completion(
            application.pk,
            role="LANDLORD",
            customer=customer,
            actor_user=customer.user,
            evidence_note=str(kwargs.get("note") or ""),
        )
    except rental_services.RentalError as exc:
        raise ToolError(str(exc), code=exc.code) from exc
    application = (
        RentalApplication.objects.select_related(
            "rental_property", "rental_property__landlord", "tenant", "viewing_request"
        )
        .get(pk=application.pk)
    )
    return {
        "ok": True,
        "rental_application": _rental_application_summary(application),
        "message": (
            "Landlord completion confirmation recorded. The landlord cannot mark the rental successful or release "
            "settlement funds on the tenant's behalf. The tenant must confirm the completed rental in their ROOMZA "
            "account before the settlement ledger and manual settlement become eligible."
        ),
    }


TOOL_HANDLERS = {
    "search_rooms": tool_search_rooms,
    "get_room_details": tool_get_room_details,
    "calculate_booking_price": tool_calculate_booking_price,
    "create_booking": tool_create_booking,
    "get_customer_profile": tool_get_customer_profile,
    "start_registration": tool_start_registration,
    "check_payment_status": tool_check_payment_status,
    "initiate_payment": tool_initiate_payment,
    "get_customer_bookings": tool_get_customer_bookings,
    "cancel_booking": tool_cancel_booking,
    "contact_support": tool_contact_support,
    "list_locations": tool_list_locations,
    "register_landlord_profile": tool_register_landlord_profile,
    "search_rental_properties": tool_search_rental_properties,
    "get_rental_property_details": tool_get_rental_property_details,
    "calculate_rental_fees": tool_calculate_rental_fees,
    "request_property_viewing": tool_request_property_viewing,
    "check_viewing_status": tool_check_viewing_status,
    "get_customer_rental_requests": tool_get_customer_rental_requests,
    "initiate_rental_payment": tool_initiate_rental_payment,
    "check_rental_payment_status": tool_check_rental_payment_status,
    "cancel_eligible_reservation": tool_cancel_eligible_reservation,
    "create_property_listing": tool_create_property_listing,
    "update_property_listing": tool_update_property_listing,
    "upload_property_photos": tool_upload_property_photos,
    "report_property_unavailable": tool_report_property_unavailable,
    "get_landlord_properties": tool_get_landlord_properties,
    "update_property_availability": tool_update_property_availability,
    "confirm_property_availability": tool_confirm_property_availability,
    "reject_viewing_request": tool_reject_viewing_request,
    "get_landlord_viewing_requests": tool_get_landlord_viewing_requests,
    "get_landlord_rental_activity": tool_get_landlord_rental_activity,
    "confirm_rental_completion": tool_confirm_rental_completion,
}


def execute_tool(name: str, arguments: dict | None, context: ToolContext) -> dict:
    handler = TOOL_HANDLERS.get(name)
    if not handler:
        return {"ok": False, "error": {"code": "unknown_tool", "message": f"Unknown tool: {name}"}}
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return {"ok": False, "error": {"code": "invalid_arguments", "message": "Tool arguments must be an object."}}
    try:
        return handler(context, **arguments)
    except ToolError as exc:
        return {"ok": False, "error": {"code": exc.code, "message": str(exc)}}
    except TypeError as exc:
        return {"ok": False, "error": {"code": "invalid_arguments", "message": f"Invalid arguments: {exc}"}}
    except Exception:
        logger.exception("WhatsApp tool %s failed", name)
        return {
            "ok": False,
            "error": {"code": "internal_error", "message": "The request could not be completed right now."},
        }


def _fn(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required or [],
                "additionalProperties": False,
            },
        },
    }


TOOL_DEFINITIONS = [
    _fn(
        "list_locations",
        "List the Eswatini locations where ROOMZA has active suites.",
        {},
    ),
    _fn(
        "search_rooms",
        "Search the real ROOMZA database for available rooms and actual prices for a date, time, duration and optional budget.",
        {
            "location": {"type": "string", "description": "Eswatini location name/slug, e.g. Ngwane Park, Kwaluseni, or empty for any."},
            "check_in_date": {"type": "string", "description": "Date in YYYY-MM-DD (local Eswatini date)."},
            "check_in_time": {"type": "string", "description": "24-hour start time HH:MM for hourly bookings; omit for overnight."},
            "duration": {"type": "integer", "minimum": 1, "maximum": 30, "description": "Hours for HOURLY bookings, nights for OVERNIGHT bookings."},
            "booking_type": {"type": "string", "enum": ["HOURLY", "OVERNIGHT"]},
            "budget": {"type": "number", "description": "Optional maximum total price in SZL."},
        },
        ["check_in_date", "duration", "booking_type"],
    ),
    _fn(
        "get_room_details",
        "Retrieve full details, amenities, location, photos and pricing for one room.",
        {"room_id": {"type": "integer"}},
        ["room_id"],
    ),
    _fn(
        "calculate_booking_price",
        "Calculate the authoritative ROOMZA price using backend pricing rules.",
        {
            "room_id": {"type": "integer"},
            "booking_type": {"type": "string", "enum": ["HOURLY", "OVERNIGHT"]},
            "duration": {"type": "integer", "minimum": 1, "maximum": 30},
            "date": {"type": "string", "description": "YYYY-MM-DD"},
            "check_in_time": {"type": "string", "description": "HH:MM for hourly bookings"},
        },
        ["room_id", "booking_type", "duration", "date"],
    ),
    _fn(
        "create_booking",
        "Create a temporary HOLD reservation for the authenticated, identity-verified customer after checking real availability.",
        {
            "room_id": {"type": "integer"},
            "customer_id": {"type": "integer", "description": "Must match the authenticated customer resolved from WhatsApp."},
            "check_in": {"type": "string", "description": "ISO date for overnight (YYYY-MM-DD) or ISO date-time with hour for hourly (YYYY-MM-DDTHH:MM)."},
            "duration": {"type": "integer", "minimum": 1, "maximum": 30},
            "booking_type": {"type": "string", "enum": ["HOURLY", "OVERNIGHT"]},
            "guests_count": {"type": "integer", "minimum": 1, "maximum": 12},
        },
        ["room_id", "check_in", "duration", "booking_type"],
    ),
    _fn(
        "get_customer_profile",
        "Get the authenticated customer's account-link, registration and identity verification status.",
        {"whatsapp_number": {"type": "string"}},
    ),
    _fn(
        "start_registration",
        "Generate a secure, unique, time-limited link so the customer can register, log in, link this WhatsApp number and complete identity verification. Pass known booking details so the hold can resume after authentication.",
        {
            "whatsapp_number": {"type": "string"},
            "full_name": {"type": "string", "description": "Optional full name already supplied in chat."},
            "email": {"type": "string", "description": "Optional email already supplied in chat."},
            "room_id": {"type": "integer", "description": "Room the customer wants to hold, if known."},
            "booking_type": {"type": "string", "enum": ["HOURLY", "OVERNIGHT"]},
            "check_in": {"type": "string", "description": "YYYY-MM-DD for overnight or YYYY-MM-DDTHH:MM for hourly."},
            "duration": {"type": "integer", "minimum": 1, "maximum": 30},
            "guests_count": {"type": "integer", "minimum": 1, "maximum": 12},
        },
    ),
    _fn(
        "check_payment_status",
        "Check the real MTN MoMo payment status for the authenticated customer's booking and verify confirmation.",
        {"booking_reference": {"type": "string"}},
        ["booking_reference"],
    ),
    _fn(
        "initiate_payment",
        "Initiate an MTN MoMo payment request for the authenticated customer's booking. Does not confirm payment.",
        {
            "booking_reference": {"type": "string"},
            "customer_phone_number": {"type": "string", "description": "MTN MoMo number to receive the approval prompt."},
            "payment_method": {"type": "string", "enum": ["MTN_MOMO"]},
        },
        ["booking_reference", "customer_phone_number", "payment_method"],
    ),
    _fn(
        "get_customer_bookings",
        "List the authenticated customer's bookings.",
        {"customer_id": {"type": "integer"}},
    ),
    _fn(
        "cancel_booking",
        "Cancel the authenticated customer's booking if cancellation rules allow it.",
        {
            "booking_reference": {"type": "string"},
            "customer_id": {"type": "integer"},
        },
        ["booking_reference"],
    ),
    _fn(
        "contact_support",
        "Escalate an unusual issue, dispute, complaint, failed verification or refund request to a human ROOMZA administrator.",
        {
            "reason": {"type": "string"},
            "customer_id": {"type": "integer"},
            "booking_reference": {"type": "string"},
            "details": {"type": "string"},
        },
        ["reason"],
    ),
    _fn(
        "register_landlord_profile",
        "Register or update the authenticated, already verified ROOMZA customer's landlord profile after they explicitly accept landlord terms. Still requires admin verification for landlord status; does not publish any property.",
        {
            "business_name": {"type": "string"},
            "contact_phone": {"type": "string"},
            "preferred_contact": {"type": "string", "enum": ["WHATSAPP", "PHONE", "EMAIL"]},
            "terms_accepted": {"type": "boolean", "description": "True only after the landlord explicitly accepts the terms in chat."},
            "terms_version": {"type": "string"},
        },
        ["terms_accepted"],
    ),
    _fn(
        "search_rental_properties",
        "Search real published ROOMZA long-term rental properties by location, budget, bedrooms, furnishing and type. Public; no login needed.",
        {
            "location": {"type": "string", "description": "Eswatini location, town or neighbourhood, or empty for all."},
            "property_type": {"type": "string", "enum": ["HOUSE", "APARTMENT", "TOWNHOUSE", "ROOM", "COTTAGE", "OTHER"]},
            "furnished": {"type": "string", "enum": ["FURNISHED", "SEMI_FURNISHED", "UNFURNISHED"]},
            "bedrooms": {"type": "integer", "minimum": 0, "description": "Exact number of bedrooms requested."},
            "min_bedrooms": {"type": "integer", "minimum": 0},
            "min_rent": {"type": "number", "description": "Minimum monthly rent in SZL."},
            "max_rent": {"type": "number", "description": "Maximum monthly rent in SZL."},
            "budget": {"type": "number", "description": "Tenant's maximum monthly budget in SZL."},
            "search": {"type": "string", "description": "Optional free-text keywords/amenities."},
        },
    ),
    _fn(
        "get_rental_property_details",
        "Get full real details and configured fee quotes for one published rental property.",
        {
            "property_id": {"type": "integer"},
            "slug": {"type": "string"},
        },
    ),
    _fn(
        "calculate_rental_fees",
        "Calculate configured ROOMZA rental viewing reservation, finder's and landlord listing fees using backend fee rules.",
        {
            "property_id": {"type": "integer"},
            "slug": {"type": "string"},
            "fee_types": {"type": "array", "items": {"type": "string", "enum": ["VIEWING_RESERVATION", "TENANT_FINDER", "LANDLORD_LISTING"]}},
        },
    ),
    _fn(
        "request_property_viewing",
        "Request a rental viewing for the authenticated verified customer. Backend sends a 5-minute WhatsApp confirmation prompt to the landlord; viewing is not reserved until the tenant pays the disclosed reservation fee after confirmation.",
        {
            "property_id": {"type": "integer"},
            "slug": {"type": "string"},
            "preferred_datetime": {"type": "string", "description": "ISO date-time with timezone, e.g. 2026-12-23T14:00:00+02:00."},
            "preferred_date": {"type": "string", "description": "YYYY-MM-DD alternative to preferred_datetime."},
            "preferred_time": {"type": "string", "description": "HH:MM alternative to preferred_datetime."},
        },
    ),
    _fn(
        "check_viewing_status",
        "Check the authenticated customer's rental viewing request status, fee, payment and appointment.",
        {"viewing_reference": {"type": "string", "description": "RMZV-... reference; defaults to saved conversation state."}},
    ),
    _fn(
        "get_customer_rental_requests",
        "List the authenticated customer's rental viewing requests and rental applications.",
        {},
    ),
    _fn(
        "initiate_rental_payment",
        "Initiate a separate MTN MoMo rental payment for a payable viewing reservation fee or finder's fee belonging to the authenticated verified customer. Does not confirm payment.",
        {
            "fee_id": {"type": "integer"},
            "viewing_reference": {"type": "string"},
            "application_reference": {"type": "string"},
            "phone": {"type": "string", "description": "MTN MoMo number to receive the approval prompt."},
            "idempotency_key": {"type": "string"},
        },
    ),
    _fn(
        "check_rental_payment_status",
        "Independently check/refresh MTN MoMo status for the authenticated customer's rental fee payment.",
        {
            "payment_reference": {"type": "string"},
            "fee_id": {"type": "integer"},
        },
    ),
    _fn(
        "cancel_eligible_reservation",
        "Cancel the authenticated customer's eligible rental viewing request, rental application or short-stay booking.",
        {
            "reference": {"type": "string", "description": "RMZV- viewing, RMZA- application or RMZ- booking reference."},
            "reason": {"type": "string"},
        },
        ["reference"],
    ),
    _fn(
        "create_property_listing",
        "Draft a rental property listing for the authenticated landlord. Requires all real property details from the landlord and explicit confirm_details=true after showing the extracted summary. Creates an unpublished DRAFT; never publishes directly.",
        {
            "confirm_details": {"type": "boolean", "description": "Set true only after the landlord confirms the extracted property summary."},
            "title": {"type": "string"},
            "description": {"type": "string"},
            "location": {"type": "string", "description": "Eswatini location name/slug or town."},
            "town": {"type": "string"},
            "neighbourhood": {"type": "string"},
            "address_hint": {"type": "string"},
            "property_type": {"type": "string", "enum": ["HOUSE", "APARTMENT", "TOWNHOUSE", "ROOM", "COTTAGE", "OTHER"]},
            "monthly_rent": {"type": "number", "description": "Monthly rent in SZL."},
            "bedrooms": {"type": "integer", "minimum": 0},
            "bathrooms": {"type": "number", "minimum": 0},
            "furnished": {"type": "string", "enum": ["FURNISHED", "SEMI_FURNISHED", "UNFURNISHED"]},
            "amenities": {"type": "array", "items": {"type": "string"}},
            "ownership_authorization": {"type": "string", "description": "Ownership/authorisation details supplied by the landlord."},
            "authorization_confirmed": {"type": "boolean", "description": "True only when the landlord explicitly confirmed ownership/authorisation in chat."},
        },
    ),
    _fn(
        "update_property_listing",
        "Update the authenticated landlord's own draft/rejected rental listing fields and optionally submit it for moderation. Never publishes directly; requires confirm_details=true when submitting.",
        {
            "property_id": {"type": "integer"},
            "slug": {"type": "string"},
            "confirm_details": {"type": "boolean"},
            "submit_for_moderation": {"type": "boolean"},
            "title": {"type": "string"},
            "description": {"type": "string"},
            "location": {"type": "string"},
            "town": {"type": "string"},
            "neighbourhood": {"type": "string"},
            "address_hint": {"type": "string"},
            "property_type": {"type": "string", "enum": ["HOUSE", "APARTMENT", "TOWNHOUSE", "ROOM", "COTTAGE", "OTHER"]},
            "monthly_rent": {"type": "number"},
            "bedrooms": {"type": "integer", "minimum": 0},
            "bathrooms": {"type": "number", "minimum": 0},
            "furnished": {"type": "string", "enum": ["FURNISHED", "SEMI_FURNISHED", "UNFURNISHED"]},
            "amenities": {"type": "array", "items": {"type": "string"}},
            "ownership_authorization": {"type": "string"},
            "authorization_confirmed": {"type": "boolean"},
        },
    ),
    _fn(
        "upload_property_photos",
        "Attach the landlord's latest inbound WhatsApp photo (or a specified message_id) to their own draft rental listing in secure private storage.",
        {
            "property_id": {"type": "integer"},
            "message_id": {"type": "integer", "description": "Optional WhatsAppMessage id from this conversation."},
            "caption": {"type": "string"},
        },
        ["property_id"],
    ),
    _fn(
        "report_property_unavailable",
        "Record that a landlord's property is no longer available (including after previously confirming a viewing). Marks the property unavailable, records a reviewable incident and notifies any linked tenant; never promises a refund outcome.",
        {
            "property_id": {"type": "integer"},
            "viewing_reference": {"type": "string", "description": "Optional RMZV-... viewing reference affected."},
            "note": {"type": "string", "description": "Landlord's factual explanation."},
        },
        ["property_id", "note"],
    ),
    _fn(
        "get_landlord_properties",
        "List all rental listings belonging to the authenticated landlord with status, photo count and performance.",
        {},
    ),
    _fn(
        "update_property_availability",
        "Update availability of the authenticated landlord's own rental listing to AVAILABLE, UNAVAILABLE or RENTED.",
        {
            "property_id": {"type": "integer"},
            "availability_status": {"type": "string", "enum": ["AVAILABLE", "UNAVAILABLE", "RENTED"]},
        },
        ["property_id", "availability_status"],
    ),
    _fn(
        "confirm_property_availability",
        "Landlord confirms their property is still available for a viewing request. Enforces the backend 5-minute deadline; late responses are rejected.",
        {
            "viewing_reference": {"type": "string"},
            "note": {"type": "string"},
        },
        ["viewing_reference"],
    ),
    _fn(
        "reject_viewing_request",
        "Landlord says the property is no longer available for a viewing request. Enforces the backend 5-minute deadline.",
        {
            "viewing_reference": {"type": "string"},
            "note": {"type": "string"},
        },
        ["viewing_reference"],
    ),
    _fn(
        "get_landlord_viewing_requests",
        "List viewing requests for the authenticated landlord's own properties, including deadlines and responses.",
        {"status": {"type": "string"}},
    ),
    _fn(
        "get_landlord_rental_activity",
        "View the authenticated landlord's rental applications, fees, reliability and response history.",
        {},
    ),
    _fn(
        "confirm_rental_completion",
        "Landlord confirms a rental agreement was completed for an application on their property. Success/finder fee follows configured backend conditions; never confirms based only on a viewing.",
        {
            "application_id": {"type": "integer"},
            "application_reference": {"type": "string"},
            "note": {"type": "string"},
        },
    ),
]
