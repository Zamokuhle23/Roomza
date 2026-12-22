import secrets
import string
import uuid
from django.conf import settings
from django.db import models
from apps.properties.models import Property


def generate_booking_reference() -> str:
    alphabet = string.ascii_uppercase + string.digits
    code = "".join(secrets.choice(alphabet) for _ in range(6))
    return f"RMZ-{code}"


class Customer(models.Model):
    IDENTITY_STATUS_CHOICES = [
        ("NOT_STARTED", "Not started"),
        ("PENDING", "Pending verification"),
        ("VERIFIED", "Verified"),
        ("FAILED", "Verification failed"),
        ("MANUAL_REVIEW", "Manual review required"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="roomza_customer",
    )
    full_name = models.CharField(max_length=160)
    email = models.EmailField()
    email_verified_at = models.DateTimeField(null=True, blank=True)
    phone = models.CharField(max_length=40)
    whatsapp_number = models.CharField(max_length=40, blank=True, db_index=True)
    notes = models.TextField(blank=True)

    # Identity verification is intentionally minimal: no raw document numbers or biometrics are stored.
    identity_status = models.CharField(max_length=20, choices=IDENTITY_STATUS_CHOICES, default="NOT_STARTED", db_index=True)
    identity_provider = models.CharField(max_length=32, blank=True)
    identity_reference = models.CharField(max_length=160, blank=True)
    identity_result = models.JSONField(default=dict, blank=True)
    identity_consent_at = models.DateTimeField(null=True, blank=True)
    identity_verified_at = models.DateTimeField(null=True, blank=True)
    residential_address_encrypted = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def has_account(self) -> bool:
        return bool(self.user_id)

    @property
    def identity_verified(self) -> bool:
        return self.identity_status == "VERIFIED"

    @property
    def can_book(self) -> bool:
        return self.has_account and self.identity_verified

    @property
    def initials(self) -> str:
        parts = [part for part in self.full_name.split() if part]
        return "".join(part[0].upper() for part in parts[:2]) or "G"

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} ({self.phone})"


class AvailabilityBlock(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="availability_blocks")
    start_datetime = models.DateTimeField()
    end_datetime = models.DateTimeField()
    reason = models.CharField(max_length=240, default="Administrative hold / Maintenance")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_datetime"]

    def __str__(self):
        return f"Block {self.property.title}: {self.start_datetime:%Y-%m-%d %H:%M} - {self.end_datetime:%Y-%m-%d %H:%M}"


class Booking(models.Model):
    BOOKING_TYPE_CHOICES = [
        ("HOURLY", "Hourly"),
        ("OVERNIGHT", "Overnight"),
    ]
    STATUS_CHOICES = [
        ("HOLD", "Temporary Payment Hold"),
        ("PENDING", "Pending Confirmation"),
        ("CONFIRMED", "Confirmed"),
        ("CANCELLED", "Cancelled"),
        ("EXPIRED", "Hold Expired"),
        ("COMPLETED", "Completed"),
    ]
    PAYMENT_STATUS_CHOICES = [
        ("UNPAID", "Unpaid"),
        ("PENDING", "Pending"),
        ("PAID", "Paid"),
        ("FAILED", "Failed"),
        ("REFUNDED", "Refunded"),
    ]

    reference = models.CharField(max_length=20, unique=True, editable=False)
    access_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    property = models.ForeignKey(Property, on_delete=models.PROTECT, related_name="bookings")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="bookings")

    booking_type = models.CharField(max_length=16, choices=BOOKING_TYPE_CHOICES)
    start_datetime = models.DateTimeField(db_index=True)
    end_datetime = models.DateTimeField(db_index=True)
    duration_hours = models.PositiveIntegerField(null=True, blank=True)
    nights = models.PositiveIntegerField(null=True, blank=True)
    guests_count = models.PositiveSmallIntegerField(default=1)

    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total_price = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=8, default="SZL")

    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="PENDING", db_index=True)
    hold_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    payment_status = models.CharField(max_length=16, choices=PAYMENT_STATUS_CHOICES, default="UNPAID")
    payment_reference = models.CharField(max_length=120, blank=True)

    access_password = models.CharField(max_length=64, blank=True)
    access_instructions = models.TextField(blank=True)
    special_requests = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["property", "status", "start_datetime", "end_datetime"]),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            ref = generate_booking_reference()
            while Booking.objects.filter(reference=ref).exists():
                ref = generate_booking_reference()
            self.reference = ref
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} — {self.property.title} ({self.status})"
