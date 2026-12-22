import calendar
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from apps.properties.models import Property
from .models import AvailabilityBlock, Booking


ACTIVE_BOOKING_STATUSES = ("PENDING", "CONFIRMED")


def release_expired_holds(prop: Property | None = None) -> int:
    """Release expired temporary payment holds so their time slots become available again."""
    now = timezone.now()
    qs = Booking.objects.filter(status="HOLD", hold_expires_at__lte=now)
    if prop is not None:
        qs = qs.filter(property=prop)
    return qs.update(status="EXPIRED", updated_at=now)


def compute_booking_window_and_price(
    prop: Property,
    booking_type: str,
    target_date: date,
    start_hour: int | None = None,
    duration_hours: int | None = None,
    nights: int | None = None,
) -> tuple[datetime, datetime, Decimal, Decimal, int | None, int | None]:
    """Validate booking parameters and compute authoritative interval & SZL price."""
    if booking_type == "HOURLY":
        if not prop.allows_hourly:
            raise ValueError("Hourly reservations are not enabled for this suite.")
        if start_hour is None or duration_hours is None:
            raise ValueError("Hourly bookings require both start_hour and duration_hours.")
        open_hour = getattr(settings, "ROOMZA_HOURLY_OPEN_HOUR", 7)
        close_hour = getattr(settings, "ROOMZA_HOURLY_CLOSE_HOUR", 22)
        if duration_hours < prop.min_hours or duration_hours > prop.max_hours:
            raise ValueError(f"Hourly bookings must be between {prop.min_hours} and {prop.max_hours} hours.")
        if start_hour < open_hour or (start_hour + duration_hours) > close_hour:
            raise ValueError(f"Hourly stays operate between {open_hour:02d}:00 and {close_hour:02d}:00.")
        start_dt = make_aware_dt(target_date, start_hour)
        end_dt = make_aware_dt(target_date, start_hour + duration_hours)
        unit_price = prop.hourly_rate
        total_price = (unit_price * Decimal(duration_hours)).quantize(Decimal("0.01"))
        return start_dt, end_dt, unit_price, total_price, duration_hours, None

    if not prop.allows_overnight:
        raise ValueError("Overnight reservations are not enabled for this suite.")
    num_nights = nights or 1
    checkin_hour = getattr(settings, "ROOMZA_OVERNIGHT_CHECKIN_HOUR", 19)
    checkout_hour = getattr(settings, "ROOMZA_OVERNIGHT_CHECKOUT_HOUR", 7)
    start_dt = make_aware_dt(target_date, checkin_hour)
    end_dt = make_aware_dt(target_date + timedelta(days=num_nights), checkout_hour)
    unit_price = prop.overnight_rate
    total_price = (unit_price * Decimal(num_nights)).quantize(Decimal("0.01"))
    return start_dt, end_dt, unit_price, total_price, None, num_nights


def make_aware_dt(target_date: date, hour: int, minute: int = 0) -> datetime:
    tz = timezone.get_current_timezone()
    naive = datetime.combine(target_date, time(hour=hour, minute=minute))
    return timezone.make_aware(naive, tz)


def get_occupied_intervals(
    prop: Property,
    range_start: datetime,
    range_end: datetime,
    exclude_booking_id: int | None = None,
) -> list[tuple[datetime, datetime, str]]:
    buffer_delta = timedelta(minutes=prop.turnaround_minutes or 0)
    intervals: list[tuple[datetime, datetime, str]] = []

    now = timezone.now()
    bookings_qs = Booking.objects.filter(
        Q(status__in=ACTIVE_BOOKING_STATUSES) | Q(status="HOLD", hold_expires_at__gt=now),
        property=prop,
        start_datetime__lt=range_end + buffer_delta,
        end_datetime__gt=range_start - buffer_delta,
    )
    if exclude_booking_id:
        bookings_qs = bookings_qs.exclude(id=exclude_booking_id)

    for b in bookings_qs.only("start_datetime", "end_datetime", "booking_type"):
        intervals.append((b.start_datetime - buffer_delta, b.end_datetime + buffer_delta, b.booking_type))

    blocks_qs = AvailabilityBlock.objects.filter(
        property=prop,
        start_datetime__lt=range_end,
        end_datetime__gt=range_start,
    )
    for blk in blocks_qs.only("start_datetime", "end_datetime", "reason"):
        intervals.append((blk.start_datetime, blk.end_datetime, "BLOCKED"))

    return intervals


def intervals_overlap(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and a_end > b_start


def check_availability_interval(
    prop: Property,
    start_dt: datetime,
    end_dt: datetime,
    exclude_booking_id: int | None = None,
) -> tuple[bool, str | None]:
    now = timezone.now()
    if start_dt <= now - timedelta(minutes=5):
        return False, "Selected start time is in the past."
    if end_dt <= start_dt:
        return False, "End time must be after start time."

    occupied = get_occupied_intervals(prop, start_dt, end_dt, exclude_booking_id=exclude_booking_id)
    for occ_start, occ_end, kind in occupied:
        if intervals_overlap(start_dt, end_dt, occ_start, occ_end):
            if kind == "BLOCKED":
                return False, "This suite is blocked for maintenance or private hold during the selected time."
            return False, "This suite already has an overlapping reservation for the selected dates or hours."
    return True, None


def compute_hourly_slots(prop: Property, target_date: date) -> list[dict]:
    open_hour = getattr(settings, "ROOMZA_HOURLY_OPEN_HOUR", 7)
    close_hour = getattr(settings, "ROOMZA_HOURLY_CLOSE_HOUR", 22)
    day_start = make_aware_dt(target_date, open_hour)
    day_end = make_aware_dt(target_date, close_hour)
    occupied = get_occupied_intervals(prop, day_start, day_end)
    now = timezone.now()

    slots = []
    for hour in range(open_hour, close_hour):
        slot_start = make_aware_dt(target_date, hour)
        slot_end = make_aware_dt(target_date, hour + 1)

        if not prop.allows_hourly:
            available = False
            reason = "Hourly stays disabled"
        elif slot_start <= now:
            available = False
            reason = "Past time"
        else:
            available = True
            reason = None
            for occ_start, occ_end, kind in occupied:
                if intervals_overlap(slot_start, slot_end, occ_start, occ_end):
                    available = False
                    reason = "Maintenance" if kind == "BLOCKED" else "Booked"
                    break

        max_consecutive = 0
        if available:
            max_limit = min(prop.max_hours, close_hour - hour)
            for duration in range(1, max_limit + 1):
                candidate_end = make_aware_dt(target_date, hour + duration)
                blocked = any(
                    intervals_overlap(slot_start, candidate_end, occ_start, occ_end)
                    for occ_start, occ_end, _ in occupied
                )
                if blocked:
                    break
                max_consecutive = duration

        if max_consecutive < prop.min_hours:
            available = False

        slots.append(
            {
                "hour": hour,
                "label": f"{hour:02d}:00",
                "end_label": f"{hour + 1:02d}:00",
                "start_iso": slot_start.isoformat(),
                "available": available,
                "reason": reason,
                "max_consecutive_hours": max_consecutive if available else 0,
            }
        )
    return slots


def compute_month_calendar(prop: Property, year: int, month: int) -> list[dict]:
    _, num_days = calendar.monthrange(year, month)
    first_day = date(year, month, 1)
    last_day = date(year, month, num_days)

    checkin_hour = getattr(settings, "ROOMZA_OVERNIGHT_CHECKIN_HOUR", 19)
    checkout_hour = getattr(settings, "ROOMZA_OVERNIGHT_CHECKOUT_HOUR", 7)
    open_hour = getattr(settings, "ROOMZA_HOURLY_OPEN_HOUR", 7)
    close_hour = getattr(settings, "ROOMZA_HOURLY_CLOSE_HOUR", 22)

    range_start = make_aware_dt(first_day, 0)
    range_end = make_aware_dt(last_day + timedelta(days=1), checkout_hour)
    occupied = get_occupied_intervals(prop, range_start, range_end)

    today = timezone.localdate()
    now = timezone.now()
    days = []

    for day_num in range(1, num_days + 1):
        d = date(year, month, day_num)
        is_past = d < today

        # Overnight check-in at 19:00 on d until 07:00 on d+1
        ov_start = make_aware_dt(d, checkin_hour)
        ov_end = make_aware_dt(d + timedelta(days=1), checkout_hour)
        overnight_available = (
            prop.allows_overnight
            and not is_past
            and ov_start > now - timedelta(minutes=5)
            and not any(intervals_overlap(ov_start, ov_end, os, oe) for os, oe, _ in occupied)
        )

        # Count available 1-hour slots
        free_hours = 0
        if prop.allows_hourly and not is_past:
            for hour in range(open_hour, close_hour):
                s_start = make_aware_dt(d, hour)
                s_end = make_aware_dt(d, hour + 1)
                if s_start <= now:
                    continue
                if not any(intervals_overlap(s_start, s_end, os, oe) for os, oe, _ in occupied):
                    free_hours += 1

        if is_past:
            day_status = "past"
        elif overnight_available and free_hours > 0:
            day_status = "available"
        elif overnight_available or free_hours > 0:
            day_status = "partial"
        else:
            day_status = "booked"

        days.append(
            {
                "date": d.isoformat(),
                "day": day_num,
                "is_past": is_past,
                "overnight_available": overnight_available,
                "available_hourly_slots": free_hours,
                "hourly_available": free_hours >= prop.min_hours,
                "status": day_status,
            }
        )
    return days
