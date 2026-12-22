import secrets
import string
import uuid
from decimal import Decimal

from django.db import models

from apps.bookings.models import Booking


def generate_payment_reference() -> str:
    alphabet = string.ascii_uppercase + string.digits
    code = "".join(secrets.choice(alphabet) for _ in range(10))
    return f"RMZP-{code}"


class PaymentTransaction(models.Model):
    PROVIDER_MTN_MOMO = "MTN_MOMO"
    PROVIDER_CHOICES = [(PROVIDER_MTN_MOMO, "MTN Mobile Money")]

    STATUS_INITIATED = "INITIATED"
    STATUS_PENDING = "PENDING"
    STATUS_SUCCESSFUL = "SUCCESSFUL"
    STATUS_FAILED = "FAILED"
    STATUS_EXPIRED = "EXPIRED"
    STATUS_LATE_PAYMENT = "LATE_PAYMENT"
    STATUS_REQUIRES_REVIEW = "REQUIRES_REVIEW"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_REFUND_PENDING = "REFUND_PENDING"
    STATUS_REFUNDED = "REFUNDED"
    STATUS_REFUND_FAILED = "REFUND_FAILED"

    STATUS_CHOICES = [
        (STATUS_INITIATED, "Initiated"),
        (STATUS_PENDING, "Pending customer approval"),
        (STATUS_SUCCESSFUL, "Successful"),
        (STATUS_FAILED, "Failed"),
        (STATUS_EXPIRED, "Expired"),
        (STATUS_LATE_PAYMENT, "Late payment - administrator action required"),
        (STATUS_REQUIRES_REVIEW, "Requires administrator review"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_REFUND_PENDING, "Refund pending"),
        (STATUS_REFUNDED, "Refunded"),
        (STATUS_REFUND_FAILED, "Refund failed"),
    ]

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="payments")
    provider = models.CharField(max_length=32, choices=PROVIDER_CHOICES, default=PROVIDER_MTN_MOMO)
    method = models.CharField(max_length=32, default=PROVIDER_MTN_MOMO)

    reference = models.CharField(max_length=40, unique=True, editable=False)
    momo_reference_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    momo_financial_transaction_id = models.CharField(max_length=120, blank=True)
    external_id = models.CharField(max_length=80, blank=True)

    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=8, default="SZL")
    phone = models.CharField(max_length=40)

    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_INITIATED, db_index=True)
    momo_status = models.CharField(max_length=32, blank=True)
    failure_reason = models.TextField(blank=True)
    idempotency_key = models.CharField(max_length=120, unique=True, null=True, blank=True)

    request_payload = models.JSONField(default=dict, blank=True)
    response_payload = models.JSONField(default=dict, blank=True)
    raw_status_payload = models.JSONField(default=dict, blank=True)
    callback_payload = models.JSONField(default=dict, blank=True)

    flagged_for_review = models.BooleanField(default=False)
    review_reason = models.TextField(blank=True)
    late_payment_detected_at = models.DateTimeField(null=True, blank=True)

    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    initiated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    refund_reference_id = models.UUIDField(null=True, blank=True)
    refund_status = models.CharField(max_length=32, blank=True)
    refund_reason = models.TextField(blank=True)
    refund_payload = models.JSONField(default=dict, blank=True)
    refund_requested_at = models.DateTimeField(null=True, blank=True)
    refund_completed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["booking", "status"]),
            models.Index(fields=["status", "expires_at"]),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            ref = generate_payment_reference()
            while PaymentTransaction.objects.filter(reference=ref).exists():
                ref = generate_payment_reference()
            self.reference = ref
        if not self.external_id:
            self.external_id = self.reference
        super().save(*args, **kwargs)

    @property
    def is_final(self) -> bool:
        return self.status in {
            self.STATUS_SUCCESSFUL,
            self.STATUS_FAILED,
            self.STATUS_EXPIRED,
            self.STATUS_CANCELLED,
            self.STATUS_REFUNDED,
        }

    @property
    def is_pending(self) -> bool:
        return self.status in {self.STATUS_INITIATED, self.STATUS_PENDING}

    def __str__(self):
        return f"{self.reference} — {self.booking.reference} ({self.status})"


class PaymentLog(models.Model):
    transaction = models.ForeignKey(
        PaymentTransaction,
        on_delete=models.CASCADE,
        related_name="logs",
        null=True,
        blank=True,
    )
    booking = models.ForeignKey(
        Booking,
        on_delete=models.CASCADE,
        related_name="payment_logs",
        null=True,
        blank=True,
    )
    level = models.CharField(max_length=16, default="INFO")
    event = models.CharField(max_length=80)
    message = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.event} ({self.level})"
