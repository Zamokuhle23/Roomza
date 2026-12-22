from __future__ import annotations

import logging
import re
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.bookings.availability import get_occupied_intervals, intervals_overlap, release_expired_holds
from apps.bookings.models import Booking
from apps.core.providers import ManualSmartLockProvider

from .models import PaymentLog, PaymentTransaction
from .momo import (
    MomoCollectionsClient,
    MomoConfigurationError,
    MomoDisbursementClient,
    MomoError,
    MomoRequestError,
    normalize_msisdn,
)

logger = logging.getLogger("roomza.payments")


class PaymentError(Exception):
    def __init__(self, message: str, *, code: str = "payment_error", status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def log_payment(
    transaction_obj: PaymentTransaction | None,
    event: str,
    message: str = "",
    *,
    payload: dict | None = None,
    level: str = "INFO",
    booking_id: int | None = None,
) -> PaymentLog:
    try:
        return PaymentLog.objects.create(
            transaction=transaction_obj,
            booking_id=booking_id or (transaction_obj.booking_id if transaction_obj else None),
            level=level,
            event=event,
            message=message[:2000],
            payload=payload or {},
        )
    except Exception:  # Logging must never break payment processing.
        logger.exception("Failed to persist payment log event=%s", event)
        return PaymentLog(event=event, message=message)


def build_callback_url(reference_id: str | uuid.UUID | None = None) -> str | None:
    base = str(getattr(settings, "MOMO_CALLBACK_URL", "") or "").strip()
    if not base:
        return None
    parsed = urlparse(base)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if reference_id is not None:
        query["reference_id"] = str(reference_id)
    secret = str(getattr(settings, "MOMO_CALLBACK_SECRET", "") or "")
    if secret:
        query["secret"] = secret
    return urlunparse(parsed._replace(query=urlencode(query)))


def _hold_minutes() -> int:
    try:
        return max(int(getattr(settings, "MOMO_HOLD_MINUTES", 10)), 1)
    except (TypeError, ValueError):
        return 10


def _collections_client() -> MomoCollectionsClient:
    return MomoCollectionsClient()


def _disbursement_client() -> MomoDisbursementClient:
    return MomoDisbursementClient()


def is_momo_configured() -> bool:
    return _collections_client().is_configured()


def is_refund_configured() -> bool:
    return _disbursement_client().is_configured()


def _queue_whatsapp_payment_notification(booking_id: int, tx_id: int | None, status: str) -> None:
    """Send a WhatsApp status update after the payment transaction commits. Never breaks payment flow."""
    def _dispatch():
        try:
            from apps.whatsapp.services import notify_booking_payment_by_ids

            notify_booking_payment_by_ids(booking_id, tx_id, status)
        except Exception:
            logger.exception("WhatsApp payment notification dispatch failed for booking %s", booking_id)

    transaction.on_commit(_dispatch)


def initiate_momo_payment(
    *,
    booking: Booking,
    phone: str,
    idempotency_key: str | None = None,
) -> PaymentTransaction:
    try:
        normalized_phone = normalize_msisdn(phone)
    except ValueError as exc:
        raise PaymentError(str(exc), code="invalid_phone") from exc

    idempotency_key = (idempotency_key or "").strip() or None
    now = timezone.now()

    with transaction.atomic():
        booking_locked = (
            Booking.objects.select_for_update()
            .select_related("property", "customer")
            .get(pk=booking.pk)
        )

        if booking_locked.status == "HOLD" and booking_locked.hold_expires_at and booking_locked.hold_expires_at <= now:
            booking_locked.status = "EXPIRED"
            booking_locked.save(update_fields=["status", "updated_at"])
            log_payment(None, "hold.expired", "Temporary booking hold expired before payment initiation.", booking_id=booking_locked.id, level="WARNING")

        if booking_locked.status == "CONFIRMED":
            existing = booking_locked.payments.filter(status=PaymentTransaction.STATUS_SUCCESSFUL).order_by("-created_at").first()
            if existing:
                return existing
            raise PaymentError("This booking is already confirmed.", code="already_confirmed", status_code=409)

        if booking_locked.status not in ("HOLD", "PENDING"):
            raise PaymentError(
                "This temporary reservation has expired or been cancelled. Please start a new booking.",
                code="hold_unavailable",
                status_code=409,
            )

        if idempotency_key:
            existing = PaymentTransaction.objects.filter(idempotency_key=idempotency_key).first()
            if existing:
                if existing.booking_id != booking_locked.id:
                    raise PaymentError("This idempotency key was already used for another booking.", code="idempotency_conflict", status_code=409)
                return existing

        existing_active = booking_locked.payments.filter(
            status__in=[PaymentTransaction.STATUS_INITIATED, PaymentTransaction.STATUS_PENDING]
        ).order_by("-created_at").first()
        if existing_active:
            return existing_active

        existing_success = booking_locked.payments.filter(status=PaymentTransaction.STATUS_SUCCESSFUL).first()
        if existing_success:
            return existing_success

        client = _collections_client()
        if not client.is_configured():
            raise MomoConfigurationError(
                "MTN MoMo is not configured on this server. Add the MoMo sandbox/production credentials to backend/.env."
            )

        expires_at = booking_locked.hold_expires_at or (now + timedelta(minutes=_hold_minutes()))
        if expires_at <= now:
            expires_at = now + timedelta(minutes=_hold_minutes())

        tx = PaymentTransaction.objects.create(
            booking=booking_locked,
            reference="",
            momo_reference_id=uuid.uuid4(),
            amount=booking_locked.total_price,
            currency=str(getattr(settings, "MOMO_CURRENCY", "SZL") or "SZL"),
            phone=normalized_phone,
            status=PaymentTransaction.STATUS_INITIATED,
            idempotency_key=idempotency_key,
            expires_at=expires_at,
        )
        tx.external_id = tx.reference
        tx.request_payload = {
            "reference_id": str(tx.momo_reference_id),
            "amount": str(tx.amount),
            "currency": tx.currency,
            "external_id": tx.external_id,
            "phone": tx.phone,
            "booking_reference": booking_locked.reference,
        }
        tx.save()

        booking_locked.payment_status = "PENDING"
        booking_locked.payment_reference = tx.reference
        booking_locked.save(update_fields=["payment_status", "payment_reference", "updated_at"])

        log_payment(
            tx,
            "payment.created",
            f"Payment transaction created for booking {booking_locked.reference}.",
            payload={"payment_reference": tx.reference, "momo_reference_id": str(tx.momo_reference_id)},
        )

    try:
        result = client.request_to_pay(
            reference_id=str(tx.momo_reference_id),
            amount=str(tx.amount),
            currency=tx.currency,
            phone=tx.phone,
            external_id=tx.external_id,
            payer_message=f"ROOMZA booking {booking.reference}",
            payee_note=f"Suite payment {booking.reference}",
            callback_url=build_callback_url(tx.momo_reference_id),
        )
    except Exception as exc:
        logger.warning("MoMo Request to Pay failed for %s: %s", tx.reference, exc)
        with transaction.atomic():
            tx_locked = PaymentTransaction.objects.select_for_update().get(pk=tx.pk)
            booking_locked = Booking.objects.select_for_update().get(pk=tx.booking_id)
            tx_locked.status = PaymentTransaction.STATUS_FAILED
            tx_locked.failure_reason = str(exc)
            tx_locked.response_payload = {"error": str(exc)}
            tx_locked.save()
            if booking_locked.status in ("HOLD", "PENDING"):
                booking_locked.status = "CANCELLED"
                booking_locked.payment_status = "FAILED"
                booking_locked.save(update_fields=["status", "payment_status", "updated_at"])
            log_payment(tx_locked, "request_to_pay.failed", str(exc), payload={"error": str(exc)}, level="ERROR")
        if isinstance(exc, MomoError):
            raise PaymentError(str(exc), code="initiation_failed", status_code=502) from exc
        raise PaymentError("Could not initiate the MTN MoMo payment request. Please try again.", code="initiation_failed", status_code=502) from exc

    with transaction.atomic():
        tx_locked = PaymentTransaction.objects.select_for_update().get(pk=tx.pk)
        tx_locked.status = PaymentTransaction.STATUS_PENDING
        tx_locked.initiated_at = timezone.now()
        tx_locked.response_payload = result
        tx_locked.save()
        log_payment(
            tx_locked,
            "request_to_pay.accepted",
            "MTN MoMo accepted the Request to Pay (HTTP 202). Awaiting customer approval.",
            payload=result,
        )
        return tx_locked


def _verify_remote_payload(tx: PaymentTransaction, remote: dict) -> list[str]:
    errors: list[str] = []

    remote_amount = remote.get("amount")
    if remote_amount is None:
        errors.append("MTN status response is missing the amount.")
    else:
        try:
            if Decimal(str(remote_amount)).quantize(Decimal("0.01")) != tx.amount.quantize(Decimal("0.01")):
                errors.append(f"Amount mismatch: expected {tx.amount}, received {remote_amount}.")
        except (InvalidOperation, ValueError):
            errors.append(f"Amount mismatch: expected {tx.amount}, received {remote_amount}.")

    remote_currency = remote.get("currency")
    if not remote_currency:
        errors.append("MTN status response is missing the currency.")
    elif str(remote_currency).upper() != tx.currency.upper():
        errors.append(f"Currency mismatch: expected {tx.currency}, received {remote_currency}.")

    remote_external = remote.get("externalId")
    if not remote_external:
        errors.append("MTN status response is missing the external reference.")
    elif str(remote_external) != tx.external_id:
        errors.append(f"Reference mismatch: expected {tx.external_id}, received {remote_external}.")

    payer = remote.get("payer")
    if isinstance(payer, dict) and payer.get("partyId"):
        remote_digits = re.sub(r"\D", "", str(payer["partyId"]))
        if remote_digits and remote_digits != tx.phone and not remote_digits.endswith(tx.phone) and not tx.phone.endswith(remote_digits):
            errors.append("Payer MSISDN does not match the payment transaction phone number.")

    return errors


def _confirm_booking_for_payment(booking: Booking, tx: PaymentTransaction) -> None:
    pin = booking.access_password
    instructions = booking.access_instructions
    if not pin:
        provider = ManualSmartLockProvider()
        cred = provider.provision_access(
            device_id=booking.property.smart_lock_device_id or "manual",
            valid_from=booking.start_datetime,
            valid_until=booking.end_datetime,
            guest_name=booking.customer.full_name,
        )
        pin = cred.code
        if not instructions:
            instructions = booking.property.default_access_instructions or cred.instructions
    booking.status = "CONFIRMED"
    booking.payment_status = "PAID"
    booking.payment_reference = tx.reference
    booking.hold_expires_at = None
    booking.access_password = pin
    if instructions:
        booking.access_instructions = instructions
    booking.save()


def _reason_message(remote: dict, default: str = "Payment was rejected or failed.") -> str:
    reason = remote.get("reason")
    if isinstance(reason, dict):
        return str(reason.get("message") or reason.get("code") or default)
    if reason:
        return str(reason)
    return default


def reconcile_transaction(tx_id: int, remote_payload: dict, *, source: str = "status") -> PaymentTransaction:
    remote_status = str((remote_payload or {}).get("status") or "").upper().strip()
    now = timezone.now()

    with transaction.atomic():
        tx = PaymentTransaction.objects.select_for_update().get(pk=tx_id)
        booking = (
            Booking.objects.select_for_update()
            .select_related("property", "customer")
            .get(pk=tx.booking_id)
        )

        tx.raw_status_payload = remote_payload or {}
        tx.momo_status = remote_status[:32]
        tx.verified_at = now
        financial_id = (remote_payload or {}).get("financialTransactionId")
        if financial_id:
            tx.momo_financial_transaction_id = str(financial_id)[:120]

        if tx.status in (PaymentTransaction.STATUS_REFUNDED, PaymentTransaction.STATUS_REFUND_PENDING):
            tx.save()
            return tx

        if remote_status == "SUCCESSFUL":
            if tx.status == PaymentTransaction.STATUS_SUCCESSFUL:
                tx.save()
                return tx

            mismatches = _verify_remote_payload(tx, remote_payload or {})
            if mismatches:
                tx.status = PaymentTransaction.STATUS_REQUIRES_REVIEW
                tx.flagged_for_review = True
                tx.review_reason = " ".join(mismatches)
                tx.save()
                log_payment(
                    tx,
                    "verification.mismatch",
                    "MTN reported SUCCESSFUL but the payment details did not match the transaction.",
                    payload={"mismatches": mismatches, "remote": remote_payload, "source": source},
                    level="ERROR",
                )
                _queue_whatsapp_payment_notification(booking.id, tx.id, "REVIEW")
                return tx

            hold_valid = booking.status in ("HOLD", "PENDING") and (
                booking.hold_expires_at is None or booking.hold_expires_at > now
            )

            conflict = False
            if not hold_valid:
                occupied = get_occupied_intervals(
                    booking.property,
                    booking.start_datetime,
                    booking.end_datetime,
                    exclude_booking_id=booking.id,
                )
                conflict = any(
                    intervals_overlap(booking.start_datetime, booking.end_datetime, occ_start, occ_end)
                    for occ_start, occ_end, _kind in occupied
                )

            if hold_valid or not conflict:
                _confirm_booking_for_payment(booking, tx)
                was_late = not hold_valid
                if was_late:
                    tx.late_payment_detected_at = now
                tx.status = PaymentTransaction.STATUS_SUCCESSFUL
                tx.completed_at = now
                tx.failure_reason = ""
                tx.flagged_for_review = False
                tx.review_reason = ""
                tx.save()
                log_payment(
                    tx,
                    "payment.confirmed",
                    "MTN MoMo payment verified as SUCCESSFUL. Booking confirmed and access PIN provisioned."
                    + (" (late payment accepted because the slot was still free)" if was_late else ""),
                    payload={"source": source, "late": was_late, "remote": remote_payload},
                )
                _queue_whatsapp_payment_notification(booking.id, tx.id, "CONFIRMED")
            else:
                tx.status = PaymentTransaction.STATUS_LATE_PAYMENT
                tx.flagged_for_review = True
                tx.late_payment_detected_at = now
                tx.review_reason = (
                    "Payment succeeded after the temporary hold expired and the suite time slot was already "
                    "allocated to another booking or block. Refund or manual resolution required."
                )
                if booking.status in ("HOLD", "PENDING"):
                    booking.status = "EXPIRED"
                booking.payment_status = "PAID"
                booking.save(update_fields=["status", "payment_status", "updated_at"])
                tx.save()
                log_payment(
                    tx,
                    "payment.late",
                    "Late successful payment detected after the suite slot was reallocated. Flagged for administrator intervention.",
                    payload={"source": source, "remote": remote_payload},
                    level="WARNING",
                )
                _queue_whatsapp_payment_notification(booking.id, tx.id, "LATE")
        elif remote_status in ("FAILED", "REJECTED", "CANCELLED"):
            if tx.status in (PaymentTransaction.STATUS_SUCCESSFUL, PaymentTransaction.STATUS_LATE_PAYMENT):
                tx.save()
                return tx
            tx.status = PaymentTransaction.STATUS_FAILED
            tx.failure_reason = _reason_message(remote_payload or {})
            tx.completed_at = now
            update_fields = ["updated_at"]
            if booking.status in ("HOLD", "PENDING"):
                booking.status = "CANCELLED"
                update_fields.append("status")
            if booking.payment_status in ("UNPAID", "PENDING"):
                booking.payment_status = "FAILED"
                update_fields.append("payment_status")
            if len(update_fields) > 1:
                booking.save(update_fields=update_fields)
            tx.save()
            log_payment(
                tx,
                "payment.failed",
                tx.failure_reason,
                payload={"source": source, "remote": remote_payload},
                level="WARNING",
            )
            _queue_whatsapp_payment_notification(booking.id, tx.id, "FAILED")
        elif remote_status == "EXPIRED":
            if tx.status in (PaymentTransaction.STATUS_SUCCESSFUL, PaymentTransaction.STATUS_LATE_PAYMENT):
                tx.save()
                return tx
            tx.status = PaymentTransaction.STATUS_EXPIRED
            tx.failure_reason = _reason_message(remote_payload or {}, "Payment request expired before customer approval.")
            tx.completed_at = now
            update_fields = ["updated_at"]
            if booking.status in ("HOLD", "PENDING"):
                booking.status = "EXPIRED"
                update_fields.append("status")
            if booking.payment_status in ("UNPAID", "PENDING"):
                booking.payment_status = "FAILED"
                update_fields.append("payment_status")
            if len(update_fields) > 1:
                booking.save(update_fields=update_fields)
            tx.save()
            log_payment(
                tx,
                "payment.expired",
                tx.failure_reason,
                payload={"source": source, "remote": remote_payload},
                level="WARNING",
            )
            _queue_whatsapp_payment_notification(booking.id, tx.id, "EXPIRED")
        elif remote_status == "PENDING":
            if tx.status in (PaymentTransaction.STATUS_INITIATED, PaymentTransaction.STATUS_PENDING):
                tx.status = PaymentTransaction.STATUS_PENDING
                if tx.expires_at and now >= tx.expires_at:
                    tx.status = PaymentTransaction.STATUS_EXPIRED
                    tx.failure_reason = "Payment request expired before customer approval."
                    tx.completed_at = now
                    update_fields = ["updated_at"]
                    if booking.status in ("HOLD", "PENDING"):
                        booking.status = "EXPIRED"
                        update_fields.append("status")
                    if booking.payment_status in ("UNPAID", "PENDING"):
                        booking.payment_status = "FAILED"
                        update_fields.append("payment_status")
                    if len(update_fields) > 1:
                        booking.save(update_fields=update_fields)
                    log_payment(
                        tx,
                        "payment.expired",
                        tx.failure_reason,
                        payload={"source": source, "remote": remote_payload},
                        level="WARNING",
                    )
                    _queue_whatsapp_payment_notification(booking.id, tx.id, "EXPIRED")
            tx.save()
        else:
            log_payment(
                tx,
                "status.unknown",
                f"Unrecognised MTN MoMo status: {remote_status or 'empty'}",
                payload={"source": source, "remote": remote_payload},
                level="WARNING",
            )
            tx.save()

        return tx


def refresh_payment_transaction(
    tx: PaymentTransaction,
    *,
    source: str = "status",
    force: bool = False,
) -> PaymentTransaction:
    if tx.status == PaymentTransaction.STATUS_REFUND_PENDING:
        return refresh_refund_status(tx, source=source)

    if not force and tx.status not in (
        PaymentTransaction.STATUS_INITIATED,
        PaymentTransaction.STATUS_PENDING,
        PaymentTransaction.STATUS_EXPIRED,
    ):
        return tx

    if tx.status in (
        PaymentTransaction.STATUS_SUCCESSFUL,
        PaymentTransaction.STATUS_REFUNDED,
        PaymentTransaction.STATUS_REFUND_PENDING,
        PaymentTransaction.STATUS_REFUND_FAILED,
        PaymentTransaction.STATUS_LATE_PAYMENT,
        PaymentTransaction.STATUS_REQUIRES_REVIEW,
    ):
        return tx

    client = _collections_client()
    if not client.is_configured():
        if tx.is_pending and tx.expires_at and tx.expires_at <= timezone.now():
            return _expire_transaction(tx.pk) or tx
        log_payment(
            tx,
            "verification.skipped",
            "MTN MoMo credentials are not configured; payment status could not be independently verified.",
            level="WARNING",
        )
        return tx

    try:
        remote_payload = client.get_transaction_status(str(tx.momo_reference_id))
    except MomoError as exc:
        log_payment(
            tx,
            "verification.error",
            f"Could not verify payment status with MTN MoMo: {exc}",
            payload={"error": str(exc), "source": source},
            level="ERROR",
        )
        return tx

    return reconcile_transaction(tx.pk, remote_payload, source=source)


def _expire_transaction(tx_id: int, *, reason: str = "Payment window expired before payment was completed.") -> PaymentTransaction | None:
    now = timezone.now()
    with transaction.atomic():
        tx = PaymentTransaction.objects.select_for_update().filter(pk=tx_id).first()
        if not tx:
            return None
        if tx.status not in (PaymentTransaction.STATUS_INITIATED, PaymentTransaction.STATUS_PENDING):
            return tx
        booking = Booking.objects.select_for_update().get(pk=tx.booking_id)
        tx.status = PaymentTransaction.STATUS_EXPIRED
        tx.failure_reason = reason
        tx.completed_at = now
        tx.save()
        update_fields = ["updated_at"]
        if booking.status in ("HOLD", "PENDING"):
            booking.status = "EXPIRED"
            update_fields.append("status")
        if booking.payment_status in ("UNPAID", "PENDING"):
            booking.payment_status = "FAILED"
            update_fields.append("payment_status")
        if len(update_fields) > 1:
            booking.save(update_fields=update_fields)
        log_payment(tx, "payment.timeout", reason, level="WARNING")
        _queue_whatsapp_payment_notification(booking.id, tx.id, "EXPIRED")
        return tx


def expire_overdue_payments(now=None) -> int:
    now = now or timezone.now()
    release_expired_holds()

    overdue_ids = list(
        PaymentTransaction.objects.filter(
            status__in=[PaymentTransaction.STATUS_INITIATED, PaymentTransaction.STATUS_PENDING],
            expires_at__isnull=False,
            expires_at__lte=now,
        ).values_list("id", flat=True)
    )

    client = _collections_client()
    expired_count = 0
    for tx_id in overdue_ids:
        tx = PaymentTransaction.objects.filter(pk=tx_id).first()
        if not tx:
            continue
        if client.is_configured():
            try:
                tx = refresh_payment_transaction(tx, source="timeout")
            except Exception as exc:
                logger.warning("Timeout reconciliation failed for %s: %s", tx.reference, exc)
        if tx.status in (PaymentTransaction.STATUS_INITIATED, PaymentTransaction.STATUS_PENDING):
            tx = _expire_transaction(tx.pk) or tx
        if tx.status == PaymentTransaction.STATUS_EXPIRED:
            expired_count += 1
    return expired_count


def process_pending_payments(limit: int = 100) -> dict:
    now = timezone.now()
    client = _collections_client()
    checked = 0
    if client.is_configured():
        recent_cutoff = now - timedelta(hours=24)
        candidates = list(
            PaymentTransaction.objects.filter(
                (
                    models_q_status_pending()
                    | models_q_status_expired_recent(recent_cutoff)
                    | models_q_status_refund_pending()
                )
            )
            .order_by("created_at")[:limit]
        )
        for tx in candidates:
            try:
                refresh_payment_transaction(tx, source="poll")
                checked += 1
            except Exception as exc:
                logger.warning("Polling failed for payment %s: %s", tx.reference, exc)
    expired = expire_overdue_payments(now=now)
    return {"checked": checked, "expired": expired}


def models_q_status_pending():
    from django.db.models import Q

    return Q(status__in=[PaymentTransaction.STATUS_INITIATED, PaymentTransaction.STATUS_PENDING])


def models_q_status_expired_recent(cutoff):
    from django.db.models import Q

    return Q(
        status=PaymentTransaction.STATUS_EXPIRED,
        expires_at__gte=cutoff,
        flagged_for_review=False,
    )


def models_q_status_refund_pending():
    from django.db.models import Q

    return Q(status=PaymentTransaction.STATUS_REFUND_PENDING)


def request_refund(tx: PaymentTransaction, *, reason: str = "", admin_user=None) -> PaymentTransaction:
    if tx.status == PaymentTransaction.STATUS_REFUNDED:
        return tx
    if tx.status == PaymentTransaction.STATUS_REFUND_PENDING:
        return refresh_refund_status(tx, source="admin")

    if tx.status not in (
        PaymentTransaction.STATUS_SUCCESSFUL,
        PaymentTransaction.STATUS_LATE_PAYMENT,
        PaymentTransaction.STATUS_REQUIRES_REVIEW,
        PaymentTransaction.STATUS_REFUND_FAILED,
    ):
        raise PaymentError("Only successful, late or flagged payments can be refunded.", code="refund_not_allowed", status_code=409)

    client = _disbursement_client()
    if not client.is_configured():
        raise MomoConfigurationError(
            "MTN MoMo Disbursements/refunds are not configured. Set MOMO_DISBURSEMENT_SUBSCRIPTION_KEY, "
            "MOMO_DISBURSEMENT_API_USER and MOMO_DISBURSEMENT_API_KEY in backend/.env."
        )

    now = timezone.now()
    with transaction.atomic():
        tx_locked = PaymentTransaction.objects.select_for_update().get(pk=tx.pk)
        if tx_locked.status in (PaymentTransaction.STATUS_REFUNDED, PaymentTransaction.STATUS_REFUND_PENDING):
            return tx_locked
        refund_ref = uuid.uuid4()
        tx_locked.refund_reference_id = refund_ref
        tx_locked.refund_status = "INITIATING"
        tx_locked.refund_reason = reason or tx_locked.refund_reason
        tx_locked.refund_requested_at = tx_locked.refund_requested_at or now
        tx_locked.save()
        log_payment(
            tx_locked,
            "refund.requested",
            f"Refund requested by {getattr(admin_user, 'username', 'admin') or 'admin'}.",
            payload={"reason": reason, "refund_reference_id": str(refund_ref)},
        )

    try:
        result = client.refund(
            reference_id=str(refund_ref),
            amount=str(tx_locked.amount),
            currency=tx_locked.currency,
            external_id=tx_locked.reference,
            payer_message=f"ROOMZA refund {tx_locked.reference}",
            payee_note=(reason or "ROOMZA refund")[:160],
            reference_id_to_refund=str(tx_locked.momo_reference_id),
        )
    except Exception as exc:
        with transaction.atomic():
            tx_locked = PaymentTransaction.objects.select_for_update().get(pk=tx.pk)
            tx_locked.status = PaymentTransaction.STATUS_REFUND_FAILED
            tx_locked.refund_status = "FAILED"
            tx_locked.refund_payload = {"error": str(exc)}
            tx_locked.refund_reason = f"{tx_locked.refund_reason} {exc}".strip()
            tx_locked.save()
            log_payment(tx_locked, "refund.failed", str(exc), payload={"error": str(exc)}, level="ERROR")
        raise PaymentError(f"MTN MoMo refund failed: {exc}", code="refund_failed", status_code=502) from exc

    with transaction.atomic():
        tx_locked = PaymentTransaction.objects.select_for_update().get(pk=tx.pk)
        tx_locked.status = PaymentTransaction.STATUS_REFUND_PENDING
        tx_locked.refund_status = "PENDING"
        tx_locked.refund_payload = result
        tx_locked.save()
        log_payment(tx_locked, "refund.accepted", "MTN MoMo accepted the refund request.", payload=result)
        return tx_locked


def refresh_refund_status(tx: PaymentTransaction, *, source: str = "status") -> PaymentTransaction:
    if tx.status != PaymentTransaction.STATUS_REFUND_PENDING or not tx.refund_reference_id:
        return tx
    client = _disbursement_client()
    if not client.is_configured():
        return tx
    try:
        remote = client.get_refund_status(str(tx.refund_reference_id))
    except MomoError as exc:
        log_payment(tx, "refund.verification_error", str(exc), payload={"error": str(exc), "source": source}, level="ERROR")
        return tx

    remote_status = str(remote.get("status") or "").upper().strip()
    now = timezone.now()
    with transaction.atomic():
        tx_locked = PaymentTransaction.objects.select_for_update().get(pk=tx.pk)
        booking = Booking.objects.select_for_update().get(pk=tx_locked.booking_id)
        tx_locked.refund_status = remote_status[:32]
        tx_locked.refund_payload = {"request": tx_locked.refund_payload, "status": remote}
        if remote_status == "SUCCESSFUL":
            tx_locked.status = PaymentTransaction.STATUS_REFUNDED
            tx_locked.refund_completed_at = now
            booking.payment_status = "REFUNDED"
            if booking.status == "CONFIRMED":
                booking.status = "CANCELLED"
            booking.save(update_fields=["status", "payment_status", "updated_at"])
            log_payment(tx_locked, "refund.completed", "MTN MoMo refund completed successfully.", payload=remote)
            _queue_whatsapp_payment_notification(booking.id, tx_locked.id, "REFUNDED")
        elif remote_status in ("FAILED", "REJECTED"):
            tx_locked.status = PaymentTransaction.STATUS_REFUND_FAILED
            tx_locked.refund_reason = _reason_message(remote, "Refund failed at MTN MoMo.")
            log_payment(tx_locked, "refund.failed", tx_locked.refund_reason, payload=remote, level="WARNING")
            _queue_whatsapp_payment_notification(booking.id, tx_locked.id, "REFUND_FAILED")
        tx_locked.save()
        return tx_locked
