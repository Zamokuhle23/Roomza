"""
Extensible provider interfaces for ROOMZA:
1. SmartLockProvider — abstracts access code provisioning (manual today, automated smart locks tomorrow).
2. PaymentGatewayAdapter — abstracts payment processing (pay-on-arrival/manual today, MoMo/e-Mali/Card later).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
import secrets
import string


@dataclass
class AccessCredentialResult:
    code: str
    instructions: str
    provider_name: str
    external_key_id: str | None = None


class BaseSmartLockProvider(ABC):
    provider_name: str = "base"

    @abstractmethod
    def provision_access(self, *, device_id: str, valid_from, valid_until, guest_name: str) -> AccessCredentialResult:
        raise NotImplementedError

    @abstractmethod
    def revoke_access(self, *, device_id: str, external_key_id: str | None) -> bool:
        raise NotImplementedError


class ManualSmartLockProvider(BaseSmartLockProvider):
    """Default ROOMZA provider: administrator assigns or generates a verified 6-digit PIN."""

    provider_name = "manual"

    @staticmethod
    def generate_pin(length: int = 6) -> str:
        return "".join(secrets.choice(string.digits) for _ in range(length))

    def provision_access(self, *, device_id: str, valid_from, valid_until, guest_name: str) -> AccessCredentialResult:
        pin = self.generate_pin()
        return AccessCredentialResult(
            code=pin,
            instructions=(
                f"Enter PIN {pin}# on the smart keypad at the suite entrance. "
                "Your code is active 15 minutes before check-in."
            ),
            provider_name=self.provider_name,
        )

    def revoke_access(self, *, device_id: str, external_key_id: str | None) -> bool:
        return True


class FutureWebhookSmartLockProvider(BaseSmartLockProvider):
    """Placeholder adapter for future TTLock / August / Yale / MQTT smart-lock API integration."""

    provider_name = "smart_lock_api"

    def provision_access(self, *, device_id: str, valid_from, valid_until, guest_name: str) -> AccessCredentialResult:
        raise NotImplementedError("Automated smart-lock API integration is not yet configured.")

    def revoke_access(self, *, device_id: str, external_key_id: str | None) -> bool:
        raise NotImplementedError("Automated smart-lock API integration is not yet configured.")


def get_smart_lock_provider(provider_name: str) -> BaseSmartLockProvider:
    if provider_name == "smart_lock_api":
        return FutureWebhookSmartLockProvider()
    return ManualSmartLockProvider()


class BasePaymentAdapter(ABC):
    adapter_name: str = "base"

    @abstractmethod
    def initiate_payment(self, *, booking_reference: str, amount: str, currency: str, customer_phone: str) -> dict:
        raise NotImplementedError


class ManualReservationPaymentAdapter(BasePaymentAdapter):
    """Default adapter while payment gateway integration is deferred."""

    adapter_name = "manual_confirmation"

    def initiate_payment(self, *, booking_reference: str, amount: str, currency: str, customer_phone: str) -> dict:
        return {
            "adapter": self.adapter_name,
            "status": "UNPAID",
            "message": "Reservation recorded. Payment is settled upon confirmation or arrival.",
        }
