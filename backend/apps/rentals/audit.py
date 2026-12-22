"""Small audit helper for sensitive rental decisions."""

from __future__ import annotations

from .models import RentalAuditLog


def log_rental_audit(
    action: str,
    *,
    actor=None,
    object_type: str = "",
    object_id=None,
    message: str = "",
    payload: dict | None = None,
) -> RentalAuditLog:
    return RentalAuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action[:100],
        object_type=object_type[:80],
        object_id=str(object_id or "")[:80],
        message=str(message or "")[:4000],
        payload=payload or {},
    )
