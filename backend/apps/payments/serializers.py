from rest_framework import serializers

from .models import PaymentLog, PaymentTransaction


class PaymentPublicSerializer(serializers.ModelSerializer):
    booking_reference = serializers.CharField(source="booking.reference", read_only=True)
    property_title = serializers.CharField(source="booking.property.title", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    booking_status = serializers.CharField(source="booking.status", read_only=True)
    booking_payment_status = serializers.CharField(source="booking.payment_status", read_only=True)

    class Meta:
        model = PaymentTransaction
        fields = [
            "id",
            "reference",
            "booking_reference",
            "property_title",
            "booking_status",
            "booking_payment_status",
            "provider",
            "method",
            "amount",
            "currency",
            "phone",
            "status",
            "status_display",
            "momo_status",
            "momo_reference_id",
            "financial_transaction_id",
            "failure_reason",
            "flagged_for_review",
            "review_reason",
            "expires_at",
            "initiated_at",
            "completed_at",
            "verified_at",
            "refund_status",
            "refund_reference_id",
            "refund_reason",
            "refund_requested_at",
            "refund_completed_at",
            "created_at",
            "updated_at",
        ]

    financial_transaction_id = serializers.CharField(source="momo_financial_transaction_id", read_only=True)


class PaymentLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentLog
        fields = ["id", "level", "event", "message", "payload", "created_at"]


class PaymentAdminSerializer(serializers.ModelSerializer):
    booking_reference = serializers.CharField(source="booking.reference", read_only=True)
    booking_status = serializers.CharField(source="booking.status", read_only=True)
    booking_payment_status = serializers.CharField(source="booking.payment_status", read_only=True)
    property_title = serializers.CharField(source="booking.property.title", read_only=True)
    location_name = serializers.CharField(source="booking.property.location.name", read_only=True)
    customer_name = serializers.CharField(source="booking.customer.full_name", read_only=True)
    customer_email = serializers.CharField(source="booking.customer.email", read_only=True)
    customer_phone = serializers.CharField(source="booking.customer.phone", read_only=True)
    booking_total_price = serializers.DecimalField(source="booking.total_price", max_digits=10, decimal_places=2, read_only=True)
    booking_currency = serializers.CharField(source="booking.currency", read_only=True)
    booking_start_datetime = serializers.DateTimeField(source="booking.start_datetime", read_only=True)
    booking_end_datetime = serializers.DateTimeField(source="booking.end_datetime", read_only=True)
    booking_booking_type = serializers.CharField(source="booking.booking_type", read_only=True)
    booking_duration_hours = serializers.IntegerField(source="booking.duration_hours", read_only=True)
    booking_nights = serializers.IntegerField(source="booking.nights", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    logs = PaymentLogSerializer(many=True, read_only=True)

    class Meta:
        model = PaymentTransaction
        fields = [
            "id",
            "reference",
            "booking",
            "booking_reference",
            "booking_status",
            "booking_payment_status",
            "property_title",
            "location_name",
            "customer_name",
            "customer_email",
            "customer_phone",
            "booking_total_price",
            "booking_currency",
            "booking_start_datetime",
            "booking_end_datetime",
            "booking_booking_type",
            "booking_duration_hours",
            "booking_nights",
            "provider",
            "method",
            "momo_reference_id",
            "momo_financial_transaction_id",
            "external_id",
            "amount",
            "currency",
            "phone",
            "status",
            "status_display",
            "momo_status",
            "failure_reason",
            "idempotency_key",
            "request_payload",
            "response_payload",
            "raw_status_payload",
            "callback_payload",
            "flagged_for_review",
            "review_reason",
            "late_payment_detected_at",
            "expires_at",
            "initiated_at",
            "completed_at",
            "verified_at",
            "refund_reference_id",
            "refund_status",
            "refund_reason",
            "refund_payload",
            "refund_requested_at",
            "refund_completed_at",
            "created_at",
            "updated_at",
            "logs",
        ]


class PaymentInitiateSerializer(serializers.Serializer):
    access_token = serializers.UUIDField(required=False)
    booking_token = serializers.UUIDField(required=False)
    booking_reference = serializers.CharField(max_length=40, required=False)
    phone = serializers.CharField(max_length=40)
    idempotency_key = serializers.CharField(max_length=120, required=False, allow_blank=True)

    def validate(self, attrs):
        has_token = attrs.get("access_token") or attrs.get("booking_token")
        has_reference = bool(attrs.get("booking_reference"))
        if not has_token and not has_reference:
            raise serializers.ValidationError(
                "Provide the booking access token or booking reference."
            )
        return attrs
