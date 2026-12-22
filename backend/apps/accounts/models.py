import hashlib
import hmac

from django.conf import settings
from django.db import models


class EmailLoginCode(models.Model):
    PURPOSE_LOGIN = "LOGIN"
    PURPOSE_CHOICES = [(PURPOSE_LOGIN, "Email login")]

    customer = models.ForeignKey(
        "bookings.Customer",
        on_delete=models.CASCADE,
        related_name="email_login_codes",
    )
    email = models.EmailField(db_index=True)
    purpose = models.CharField(max_length=20, choices=PURPOSE_CHOICES, default=PURPOSE_LOGIN)
    code_hash = models.CharField(max_length=64)
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    used_at = models.DateTimeField(null=True, blank=True)
    requested_ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["customer", "created_at"]),
            models.Index(fields=["email", "created_at"]),
        ]

    @staticmethod
    def hash_code(code: str) -> str:
        return hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            str(code).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def set_code(self, code: str) -> None:
        self.code_hash = self.hash_code(code)

    def matches_code(self, code: str) -> bool:
        return hmac.compare_digest(self.code_hash, self.hash_code(code))

    def __str__(self) -> str:
        return f"Email login code for {self.email} ({self.purpose})"
