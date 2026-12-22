from rest_framework import serializers
from apps.properties.serializers import PropertyPublicSerializer
from .models import AvailabilityBlock, Booking, Customer


class CustomerSerializer(serializers.ModelSerializer):
    bookings_count = serializers.SerializerMethodField()
    has_account = serializers.BooleanField(read_only=True)

    class Meta:
        model = Customer
        fields = ["id", "full_name", "email", "phone", "notes", "has_account", "bookings_count", "created_at"]

    def get_bookings_count(self, obj) -> int:
        return obj.bookings.count()


class AvailabilityBlockSerializer(serializers.ModelSerializer):
    property_title = serializers.CharField(source="property.title", read_only=True)

    class Meta:
        model = AvailabilityBlock
        fields = ["id", "property", "property_title", "start_datetime", "end_datetime", "reason", "created_at"]


class BookingCreateSerializer(serializers.Serializer):
    property_slug = serializers.SlugField()
    booking_type = serializers.ChoiceField(choices=["HOURLY", "OVERNIGHT"])
    date = serializers.DateField()
    start_hour = serializers.IntegerField(min_value=0, max_value=23, required=False)
    duration_hours = serializers.IntegerField(min_value=1, max_value=24, required=False)
    nights = serializers.IntegerField(min_value=1, max_value=30, required=False)
    guests_count = serializers.IntegerField(min_value=1, max_value=12, default=1)
    special_requests = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        btype = attrs["booking_type"]
        if btype == "HOURLY":
            if "start_hour" not in attrs or "duration_hours" not in attrs:
                raise serializers.ValidationError(
                    "Hourly bookings require both start_hour and duration_hours."
                )
        elif btype == "OVERNIGHT":
            if "nights" not in attrs:
                attrs["nights"] = 1
        return attrs


class BookingPublicSerializer(serializers.ModelSerializer):
    property = PropertyPublicSerializer(read_only=True)
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    customer_email = serializers.EmailField(source="customer.email", read_only=True)
    customer_phone = serializers.CharField(source="customer.phone", read_only=True)
    access_password = serializers.SerializerMethodField()
    access_instructions = serializers.SerializerMethodField()
    access_unlocked = serializers.SerializerMethodField()

    class Meta:
        model = Booking
        fields = [
            "id",
            "reference",
            "access_token",
            "property",
            "customer_name",
            "customer_email",
            "customer_phone",
            "booking_type",
            "start_datetime",
            "end_datetime",
            "duration_hours",
            "nights",
            "guests_count",
            "unit_price",
            "total_price",
            "currency",
            "status",
            "hold_expires_at",
            "payment_status",
            "special_requests",
            "access_unlocked",
            "access_password",
            "access_instructions",
            "created_at",
        ]

    def get_access_unlocked(self, obj) -> bool:
        return obj.status in ("CONFIRMED", "COMPLETED") and bool(obj.access_password)

    def get_access_password(self, obj) -> str | None:
        # Security guarantee: never expose access password before confirmation
        if self.context.get("allow_access_reveal") and obj.status in ("CONFIRMED", "COMPLETED") and obj.access_password:
            return obj.access_password
        return None

    def get_access_instructions(self, obj) -> str | None:
        if self.context.get("allow_access_reveal") and obj.status in ("CONFIRMED", "COMPLETED") and obj.access_password:
            return obj.access_instructions or obj.property.default_access_instructions
        return None


class BookingAdminSerializer(serializers.ModelSerializer):
    property_title = serializers.CharField(source="property.title", read_only=True)
    location_name = serializers.CharField(source="property.location.name", read_only=True)
    customer_detail = CustomerSerializer(source="customer", read_only=True)

    class Meta:
        model = Booking
        fields = [
            "id",
            "reference",
            "access_token",
            "property",
            "property_title",
            "location_name",
            "customer",
            "customer_detail",
            "booking_type",
            "start_datetime",
            "end_datetime",
            "duration_hours",
            "nights",
            "guests_count",
            "unit_price",
            "total_price",
            "currency",
            "status",
            "hold_expires_at",
            "payment_status",
            "payment_reference",
            "access_password",
            "access_instructions",
            "special_requests",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["reference", "access_token", "created_at", "updated_at"]
