from datetime import date, timedelta
from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.services import get_customer_for_user
from apps.core.providers import ManualSmartLockProvider
from apps.locations.models import Location
from apps.properties.models import Property
from .availability import (
    check_availability_interval,
    compute_booking_window_and_price,
    compute_hourly_slots,
    compute_month_calendar,
    make_aware_dt,
    release_expired_holds,
)
from .models import AvailabilityBlock, Booking, Customer
from .serializers import (
    AvailabilityBlockSerializer,
    BookingAdminSerializer,
    BookingCreateSerializer,
    BookingPublicSerializer,
    CustomerSerializer,
)


def _require_linked_customer(request):
    customer = get_customer_for_user(request.user)
    if not customer:
        return None, Response(
            {
                "detail": "A ROOMZA customer account is required. Please log in or register first.",
                "code": "customer_account_required",
            },
            status=status.HTTP_403_FORBIDDEN,
        )
    return customer, None


class PropertyAvailabilityView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, slug: str):
        prop = get_object_or_404(Property, slug=slug, is_active=True)

        today = timezone.localdate()
        date_str = request.query_params.get("date")
        month_str = request.query_params.get("month")

        if date_str:
            try:
                target_date = date.fromisoformat(date_str)
            except ValueError:
                return Response({"detail": "Invalid date format. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            target_date = today

        if month_str:
            try:
                year_s, month_s = month_str.split("-")
                year, month = int(year_s), int(month_s)
                if not (1 <= month <= 12):
                    raise ValueError
            except ValueError:
                return Response({"detail": "Invalid month format. Use YYYY-MM."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            year, month = target_date.year, target_date.month

        return Response(
            {
                "property_slug": prop.slug,
                "hourly_rate": str(prop.hourly_rate),
                "overnight_rate": str(prop.overnight_rate),
                "allows_hourly": prop.allows_hourly,
                "allows_overnight": prop.allows_overnight,
                "min_hours": prop.min_hours,
                "max_hours": prop.max_hours,
                "selected_date": target_date.isoformat(),
                "month": f"{year:04d}-{month:02d}",
                "month_days": compute_month_calendar(prop, year, month),
                "hourly_slots": compute_hourly_slots(prop, target_date),
            }
        )


class CreateBookingView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        customer, error_response = _require_linked_customer(request)
        if error_response:
            return error_response
        if not customer.identity_verified:
            return Response(
                {
                    "detail": "Identity verification must be completed before a booking can be created.",
                    "code": "identity_verification_required",
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = BookingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            prop = get_object_or_404(
                Property.objects.select_for_update(),
                slug=data["property_slug"],
                is_active=True,
            )

            release_expired_holds(prop)

            if data["guests_count"] > prop.max_guests:
                return Response(
                    {"detail": f"Maximum {prop.max_guests} guests permitted for this suite."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            btype = data["booking_type"]
            target_date = data["date"]
            try:
                start_dt, end_dt, unit_price, total_price, duration_hours, nights = (
                    compute_booking_window_and_price(
                        prop,
                        btype,
                        target_date,
                        start_hour=data.get("start_hour"),
                        duration_hours=data.get("duration_hours"),
                        nights=data.get("nights"),
                    )
                )
            except ValueError as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

            is_available, conflict_reason = check_availability_interval(prop, start_dt, end_dt)
            if not is_available:
                return Response({"detail": conflict_reason}, status=status.HTTP_409_CONFLICT)

            hold_minutes = max(int(getattr(settings, "MOMO_HOLD_MINUTES", 10)), 1)
            booking = Booking.objects.create(
                property=prop,
                customer=customer,
                booking_type=btype,
                start_datetime=start_dt,
                end_datetime=end_dt,
                duration_hours=duration_hours,
                nights=nights,
                guests_count=data["guests_count"],
                unit_price=unit_price,
                total_price=total_price,
                currency=getattr(settings, "ROOMZA_CURRENCY", "SZL"),
                status="HOLD",
                hold_expires_at=timezone.now() + timedelta(minutes=hold_minutes),
                payment_status="UNPAID",
                special_requests=data.get("special_requests", ""),
            )

        out = BookingPublicSerializer(booking, context={"request": request, "allow_access_reveal": False}).data
        return Response(out, status=status.HTTP_201_CREATED)


class BookingLookupView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        customer, error_response = _require_linked_customer(request)
        if error_response:
            return error_response
        token = request.query_params.get("token", "").strip()
        reference = request.query_params.get("reference", "").strip().upper()

        booking = None
        queryset = Booking.objects.select_related("property", "property__location", "customer").filter(
            customer=customer
        )
        if token:
            booking = queryset.filter(access_token=token).first()
        elif reference:
            booking = queryset.filter(reference=reference).first()
        else:
            return Response(
                {"detail": "Provide a booking confirmation token or booking reference."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not booking:
            return Response(
                {"detail": "No reservation matched those details."},
                status=status.HTTP_404_NOT_FOUND,
            )

        data = BookingPublicSerializer(
            booking,
            context={"request": request, "allow_access_reveal": True},
        ).data
        return Response(data)


class AdminOverviewView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        total_revenue = (
            Booking.objects.filter(status__in=["CONFIRMED", "COMPLETED"]).aggregate(total=Sum("total_price"))["total"]
            or Decimal("0.00")
        )
        pending_revenue = (
            Booking.objects.filter(status="PENDING").aggregate(total=Sum("total_price"))["total"]
            or Decimal("0.00")
        )
        counts = Booking.objects.aggregate(
            total=Count("id"),
            pending=Count("id", filter=Q(status="PENDING")),
            confirmed=Count("id", filter=Q(status="CONFIRMED")),
            completed=Count("id", filter=Q(status="COMPLETED")),
            cancelled=Count("id", filter=Q(status="CANCELLED")),
            hourly=Count("id", filter=Q(booking_type="HOURLY")),
            overnight=Count("id", filter=Q(booking_type="OVERNIGHT")),
        )

        location_stats = list(
            Location.objects.annotate(
                property_count=Count("properties", distinct=True),
                booking_count=Count("properties__bookings", distinct=True),
                revenue=Sum(
                    "properties__bookings__total_price",
                    filter=Q(properties__bookings__status__in=["CONFIRMED", "COMPLETED"]),
                ),
            )
            .order_by("display_order")
            .values("id", "name", "slug", "property_count", "booking_count", "revenue")
        )

        recent_bookings = BookingAdminSerializer(
            Booking.objects.select_related("property", "property__location", "customer")[:8],
            many=True,
        ).data

        return Response(
            {
                "currency": getattr(settings, "ROOMZA_CURRENCY", "SZL"),
                "currency_symbol": getattr(settings, "ROOMZA_CURRENCY_SYMBOL", "E"),
                "total_revenue": str(total_revenue),
                "pending_revenue": str(pending_revenue),
                "bookings": counts,
                "active_properties": Property.objects.filter(is_active=True).count(),
                "total_properties": Property.objects.count(),
                "active_locations": Location.objects.filter(is_active=True).count(),
                "total_customers": Customer.objects.count(),
                "location_breakdown": [
                    {
                        **row,
                        "revenue": str(row["revenue"] or Decimal("0.00")),
                    }
                    for row in location_stats
                ],
                "recent_bookings": recent_bookings,
            }
        )


class AdminBookingViewSet(viewsets.ModelViewSet):
    queryset = Booking.objects.select_related("property", "property__location", "customer").all()
    serializer_class = BookingAdminSerializer
    permission_classes = [permissions.IsAdminUser]

    def get_queryset(self):
        qs = super().get_queryset()
        status_filter = self.request.query_params.get("status")
        property_id = self.request.query_params.get("property")
        search = self.request.query_params.get("search")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        if property_id:
            qs = qs.filter(property_id=property_id)
        if search:
            qs = qs.filter(
                Q(reference__icontains=search)
                | Q(customer__full_name__icontains=search)
                | Q(customer__email__icontains=search)
                | Q(customer__phone__icontains=search)
                | Q(property__title__icontains=search)
            )
        return qs

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        booking = self.get_object()
        pin = (request.data.get("access_password") or "").strip()
        instructions = (request.data.get("access_instructions") or "").strip()

        if not pin and not booking.access_password:
            provider = ManualSmartLockProvider()
            cred = provider.provision_access(
                device_id=booking.property.smart_lock_device_id or "manual",
                valid_from=booking.start_datetime,
                valid_until=booking.end_datetime,
                guest_name=booking.customer.full_name,
            )
            pin = cred.code
            if not instructions:
                instructions = booking.property.default_access_instructions or cred.instructions

        booking.status = "CONFIRMED"
        if pin:
            booking.access_password = pin
        if instructions:
            booking.access_instructions = instructions
        if request.data.get("payment_status"):
            booking.payment_status = request.data["payment_status"]
        booking.save()
        return Response(self.get_serializer(booking).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        booking = self.get_object()
        booking.status = "CANCELLED"
        booking.save(update_fields=["status", "updated_at"])
        return Response(self.get_serializer(booking).data)

    @action(detail=True, methods=["post"], url_path="generate-pin")
    def generate_pin(self, request, pk=None):
        booking = self.get_object()
        pin = ManualSmartLockProvider.generate_pin()
        booking.access_password = pin
        if not booking.access_instructions:
            booking.access_instructions = booking.property.default_access_instructions
        booking.save(update_fields=["access_password", "access_instructions", "updated_at"])
        return Response(self.get_serializer(booking).data)


class AdminAvailabilityBlockViewSet(viewsets.ModelViewSet):
    queryset = AvailabilityBlock.objects.select_related("property").all()
    serializer_class = AvailabilityBlockSerializer
    permission_classes = [permissions.IsAdminUser]


class AdminCustomerViewSet(viewsets.ModelViewSet):
    queryset = Customer.objects.all()
    serializer_class = CustomerSerializer
    permission_classes = [permissions.IsAdminUser]
