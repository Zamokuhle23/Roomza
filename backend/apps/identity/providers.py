"""Identity verification provider abstraction for ROOMZA.

No provider is enabled by default. `manual` routes submitted registrations to
ROOMZA compliance review. Third-party biometric/document providers can be
enabled by adding credentials and confirming that they support Eswatini
national identity documents and meet applicable regulatory requirements.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass, field

from django.conf import settings

logger = logging.getLogger("roomza.identity")


class IdentityProviderError(Exception):
    pass


class IdentityProviderNotConfigured(IdentityProviderError):
    pass


@dataclass
class IdentityStartResult:
    reference: str
    status: str
    summary: dict = field(default_factory=dict)


class BaseIdentityProvider:
    name: str = "base"
    display_name: str = "Base"
    # None means "not confirmed for Eswatini national ID documents".
    supports_eswatini_ids: bool | None = None
    notes: str = ""

    def is_configured(self) -> bool:
        return True

    def start_verification(self, session) -> IdentityStartResult:
        raise NotImplementedError

    def verify_webhook_signature(self, raw_body: bytes, headers) -> bool:
        secret = str(getattr(settings, "IDENTITY_WEBHOOK_SECRET", "") or "")
        if not secret:
            return False
        provided = (
            headers.get("X-Identity-Signature")
            or headers.get("X-Webhook-Signature")
            or headers.get("X-SmileID-Signature")
            or headers.get("X-Hook-Signature")
            or ""
        )
        provided = str(provided).strip()
        if provided.lower().startswith("sha256="):
            provided = provided[7:]
        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return bool(provided) and hmac.compare_digest(expected, provided.lower())

    def normalize_callback(self, payload: dict) -> dict:
        reference = (
            payload.get("provider_reference")
            or payload.get("reference")
            or payload.get("session_id")
            or payload.get("id")
            or ""
        )
        raw_status = str(
            payload.get("status")
            or payload.get("result")
            or payload.get("decision")
            or ""
        ).strip().upper()
        mapping = {
            "VERIFIED": "VERIFIED",
            "APPROVED": "VERIFIED",
            "SUCCESS": "VERIFIED",
            "SUCCESSFUL": "VERIFIED",
            "COMPLETED": "VERIFIED",
            "PASSED": "VERIFIED",
            "FAILED": "FAILED",
            "REJECTED": "FAILED",
            "DECLINED": "FAILED",
            "ERROR": "FAILED",
            "PENDING": "PENDING",
            "IN_PROGRESS": "PENDING",
            "PROCESSING": "PENDING",
            "MANUAL_REVIEW": "MANUAL_REVIEW",
            "REVIEW": "MANUAL_REVIEW",
            "INCONCLUSIVE": "MANUAL_REVIEW",
        }
        status = mapping.get(raw_status, "MANUAL_REVIEW")
        reason = str(payload.get("reason") or payload.get("message") or "")[:500]
        summary = {
            "provider": self.name,
            "raw_status": raw_status,
            "reason": reason,
            "simulated": bool(payload.get("simulated", False)),
        }
        return {"reference": str(reference), "status": status, "reason": reason, "summary": summary}


class ManualReviewProvider(BaseIdentityProvider):
    """Default safe workflow: documents are queued for authorised human review."""

    name = "manual"
    display_name = "ROOMZA compliance manual review"
    supports_eswatini_ids = True
    notes = "No automated biometric processing. An authorised ROOMZA administrator reviews submitted documents."

    def start_verification(self, session) -> IdentityStartResult:
        reference = f"manual-{uuid.uuid4().hex[:16]}"
        return IdentityStartResult(
            reference=reference,
            status="MANUAL_REVIEW",
            summary={
                "provider": self.name,
                "message": "Submitted for manual compliance review. No automated identity check has been performed.",
            },
        )


class MockIdentityProvider(BaseIdentityProvider):
    """Explicit test/sandbox only provider. Never enabled in production."""

    name = "mock"
    display_name = "Mock identity provider (sandbox only)"
    supports_eswatini_ids = None
    notes = "Test-only simulator. Results are NOT real identity verification."

    def is_configured(self) -> bool:
        return bool(getattr(settings, "DEBUG", False) and getattr(settings, "IDENTITY_ALLOW_MOCK", False))

    def start_verification(self, session) -> IdentityStartResult:
        if not self.is_configured():
            raise IdentityProviderNotConfigured(
                "Mock identity provider is disabled. Set DEBUG=True and IDENTITY_ALLOW_MOCK=True in a non-production environment."
            )
        reference = f"mock-{uuid.uuid4().hex[:16]}"
        return IdentityStartResult(
            reference=reference,
            status="PENDING",
            summary={
                "provider": self.name,
                "simulated": True,
                "message": "Sandbox mock verification started; not a real identity check.",
            },
        )


class SmileIDProvider(BaseIdentityProvider):
    name = "smileid"
    display_name = "Smile ID"
    supports_eswatini_ids = None
    notes = (
        "Smile ID provides document verification, biometric KYC and liveness across Africa. "
        "Eswatini national ID support and live agent/API access must be confirmed with Smile ID before activation."
    )

    def is_configured(self) -> bool:
        return bool(getattr(settings, "IDENTITY_API_KEY", "") and getattr(settings, "IDENTITY_PARTNER_ID", ""))

    def start_verification(self, session) -> IdentityStartResult:
        raise IdentityProviderNotConfigured(
            "Smile ID is selected but not implemented/enabled. Production activation requires approved Smile ID "
            "credentials, a confirmed Eswatini ID document workflow and data-protection sign-off. "
            "Use IDENTITY_PROVIDER=manual until then."
        )


class DiditProvider(BaseIdentityProvider):
    name = "didit"
    display_name = "Didit"
    supports_eswatini_ids = None
    notes = (
        "Didit offers global document verification and liveness through session/webhook APIs. "
        "Eswatini national ID acceptance must be confirmed with Didit before activation."
    )

    def is_configured(self) -> bool:
        return bool(getattr(settings, "IDENTITY_API_KEY", ""))

    def start_verification(self, session) -> IdentityStartResult:
        raise IdentityProviderNotConfigured(
            "Didit is selected but not implemented/enabled. Confirm Eswatini document coverage and provide approved "
            "credentials before activation. Use IDENTITY_PROVIDER=manual until then."
        )


class SumsubProvider(BaseIdentityProvider):
    name = "sumsub"
    display_name = "Sumsub"
    supports_eswatini_ids = None
    notes = (
        "Sumsub offers KYC/KYB and liveness workflows. Eswatini national ID support and pricing/onboarding "
        "must be confirmed with Sumsub before activation."
    )

    def is_configured(self) -> bool:
        return bool(getattr(settings, "IDENTITY_API_KEY", ""))

    def start_verification(self, session) -> IdentityStartResult:
        raise IdentityProviderNotConfigured(
            "Sumsub is selected but not implemented/enabled. Confirm Eswatini document coverage and provide approved "
            "credentials before activation. Use IDENTITY_PROVIDER=manual until then."
        )


PROVIDERS: dict[str, type[BaseIdentityProvider]] = {
    "manual": ManualReviewProvider,
    "mock": MockIdentityProvider,
    "smileid": SmileIDProvider,
    "didit": DiditProvider,
    "sumsub": SumsubProvider,
}


def get_identity_provider(name: str | None = None) -> BaseIdentityProvider:
    key = str(name or getattr(settings, "IDENTITY_PROVIDER", "manual") or "manual").strip().lower()
    provider_cls = PROVIDERS.get(key)
    if not provider_cls:
        raise IdentityProviderNotConfigured(f"Unknown identity provider '{key}'.")
    return provider_cls()


def get_active_provider() -> tuple[BaseIdentityProvider, str | None]:
    """Return the configured provider, falling back to manual review when unavailable.

    The second tuple element is a human-readable reason when fallback occurred.
    """
    configured_name = str(getattr(settings, "IDENTITY_PROVIDER", "manual") or "manual").lower()
    try:
        provider = get_identity_provider(configured_name)
    except IdentityProviderNotConfigured as exc:
        return ManualReviewProvider(), str(exc)
    if not provider.is_configured():
        return (
            ManualReviewProvider(),
            f"Identity provider '{configured_name}' is not configured; registration was routed to manual review.",
        )
    return provider, None
