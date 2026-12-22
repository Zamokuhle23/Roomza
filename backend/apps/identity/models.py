import uuid

from django.db import models
from django.utils import timezone

from apps.bookings.models import Customer
from apps.core.storage import private_storage


class RegistrationSession(models.Model):
    STATUS_CHOICES = [
        ("NOT_STARTED", "Not started"),
        ("PENDING", "Pending verification"),
        ("VERIFIED", "Verified"),
        ("FAILED", "Failed"),
        ("MANUAL_REVIEW", "Manual review required"),
    ]

    token = models.CharField(max_length=96, unique=True, editable=False, db_index=True)
    whatsapp_number = models.CharField(max_length=40, db_index=True)
    full_name = models.CharField(max_length=160, blank=True)
    email = models.EmailField(blank=True)
    residential_address_encrypted = models.TextField(blank=True)
    consent_at = models.DateTimeField(null=True, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="NOT_STARTED", db_index=True)
    provider = models.CharField(max_length=32, default="manual")
    provider_reference = models.CharField(max_length=160, blank=True, db_index=True)
    result_summary = models.JSONField(default=dict, blank=True)

    id_document = models.FileField(upload_to="identity/id_documents/", storage=private_storage, blank=True)
    id_document_content_type = models.CharField(max_length=80, blank=True)
    selfie = models.FileField(upload_to="identity/selfies/", storage=private_storage, blank=True)
    selfie_content_type = models.CharField(max_length=80, blank=True)
    documents_purged_at = models.DateTimeField(null=True, blank=True)

    customer = models.ForeignKey(
        Customer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="registration_sessions",
    )

    expires_at = models.DateTimeField(db_index=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["whatsapp_number", "status"]),
            models.Index(fields=["provider", "provider_reference"]),
        ]

    @property
    def is_expired(self) -> bool:
        return bool(self.expires_at and self.expires_at <= timezone.now())

    @property
    def is_terminal(self) -> bool:
        return self.status in ("VERIFIED", "FAILED")

    def __str__(self):
        return f"Registration {self.whatsapp_number} ({self.status})"


class IdentityAuditLog(models.Model):
    session = models.ForeignKey(
        RegistrationSession,
        on_delete=models.CASCADE,
        related_name="audit_logs",
        null=True,
        blank=True,
    )
    action = models.CharField(max_length=80)
    message = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.action} ({self.created_at:%Y-%m-%d %H:%M})"


def generate_registration_token() -> str:
    from django.utils.crypto import get_random_string

    return get_random_string(64, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
