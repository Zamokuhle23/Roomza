from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.bookings.models import Customer
from apps.core.storage import private_storage


class WhatsAppConversation(models.Model):
    phone_number = models.CharField(max_length=40, unique=True)
    profile_name = models.CharField(max_length=160, blank=True)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="whatsapp_conversations",
    )
    # Persistent workflow state: selected location/room/date/duration/price/booking ref/payment/registration stage.
    state = models.JSONField(default=dict, blank=True)

    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    human_takeover = models.BooleanField(default=False, db_index=True)
    takeover_at = models.DateTimeField(null=True, blank=True)
    assigned_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="whatsapp_conversations",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_message_at", "-updated_at"]

    @property
    def is_expired(self) -> bool:
        return bool(self.expires_at and self.expires_at <= timezone.now())

    def __str__(self):
        return f"WhatsApp {self.phone_number}"


class WhatsAppMessage(models.Model):
    DIRECTION_INBOUND = "INBOUND"
    DIRECTION_OUTBOUND = "OUTBOUND"
    DIRECTION_CHOICES = [(DIRECTION_INBOUND, "Inbound"), (DIRECTION_OUTBOUND, "Outbound")]

    STATUS_RECEIVED = "received"
    STATUS_PROCESSED = "processed"
    STATUS_QUEUED = "queued"
    STATUS_SENT = "sent"
    STATUS_DELIVERED = "delivered"
    STATUS_READ = "read"
    STATUS_FAILED = "failed"
    STATUS_IGNORED = "ignored"
    STATUS_CHOICES = [
        (STATUS_RECEIVED, "Received"),
        (STATUS_PROCESSED, "Processed"),
        (STATUS_QUEUED, "Queued"),
        (STATUS_SENT, "Sent"),
        (STATUS_DELIVERED, "Delivered"),
        (STATUS_READ, "Read"),
        (STATUS_FAILED, "Failed"),
        (STATUS_IGNORED, "Ignored"),
    ]

    conversation = models.ForeignKey(WhatsAppConversation, on_delete=models.CASCADE, related_name="messages")
    wa_message_id = models.CharField(max_length=200, unique=True, null=True, blank=True, db_index=True)
    direction = models.CharField(max_length=12, choices=DIRECTION_CHOICES, db_index=True)
    message_type = models.CharField(max_length=24, default="text")
    body = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)

    media_id = models.CharField(max_length=240, blank=True)
    media_mime_type = models.CharField(max_length=120, blank=True)
    media_file = models.FileField(upload_to="whatsapp/media/", storage=private_storage, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_RECEIVED, db_index=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["conversation", "created_at"])]

    def save(self, *args, **kwargs):
        if self.wa_message_id == "":
            self.wa_message_id = None
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.direction} {self.message_type} ({self.status})"


class SupportEscalation(models.Model):
    STATUS_OPEN = "OPEN"
    STATUS_IN_PROGRESS = "IN_PROGRESS"
    STATUS_RESOLVED = "RESOLVED"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_IN_PROGRESS, "In progress"),
        (STATUS_RESOLVED, "Resolved"),
    ]

    conversation = models.ForeignKey(WhatsAppConversation, on_delete=models.CASCADE, related_name="escalations")
    customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="support_escalations")
    booking_reference = models.CharField(max_length=40, blank=True)
    reason = models.CharField(max_length=240)
    details = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    assigned_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="support_escalations",
    )
    resolution_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Escalation #{self.pk}: {self.reason} ({self.status})"
