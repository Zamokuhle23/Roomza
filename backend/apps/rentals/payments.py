"""Rental-only MTN MoMo ledger.

No short-stay ``Booking`` or ``PaymentTransaction`` records are created or
modified here. Every financial mutation is idempotent and auditable.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.payments.momo import (
    MomoCollectionsClient,
    MomoError,
    normalize_msisdn,
)

from .audit import log_rental_audit
from .fees import ensure_viewing_payment_fees
from .models import (
    RentalFee,
    RentalFeeRule,
    RentalProperty,
    RentalTransaction,
    RentalTransactionAllocation,
    RentalTransactionLog,
    ViewingAppointment,
    ViewingRequest,
)

logger = logging.getLogger("roomza.rentals.payments")


class RentalPaymentError(Exception):
    def __init__(self, message: str, *, code: str = "rental_payment_error", status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def log_rental_payment(
    tx: RentalTransaction | None,
    event: str,
    message: str = "",
    *,
    payload: dict | None = None,
    level: str = "INFO",
    fee_id: int | None = None,
) -> RentalTransactionLog:
    try:
        return RentalTransactionLog.objects.create(
            transaction=tx,
            rental_fee_id=fee_id or (tx.rental_fee_id if tx else None),
            level=level,
            event=event,
            message=str(message or "")[:2000],
            payload=payload or {},
        )
    except Exception:
        logger.exception("Could not persist rental payment log event=%s", event)
        return RentalTransactionLog(event=event, message=str(message or ""))


def build_rental_callback_url(reference_id=None) -> str | None:
    base = str(getattr(settings, "RENTAL_MOMO_CALLBACK_URL", "") or "").strip()
    if not base:
        legacy = str(getattr(settings, "MOMO_CALLBACK_URL", "") or "").strip()
        if legacy:
            parsed = urlparse(legacy)
            base = urlunparse(parsed._replace(path="/api/rentals/payments/momo/callback/", params="", query="", fragment=""))
    if not base:
        return None
    parsed = urlparse(base)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if reference_id is not None:
        query["reference_id"] = str(reference_id)
    secret = str(
        getattr(settings, "RENTAL_MOMO_CALLBACK_SECRET", "")
        or getattr(settings, "MOMO_CALLBACK_SECRET", "")
        or ""
    )
    if secret:
        query["secret"] = secret
    return urlunparse(parsed._replace(query=urlencode(query)))


def _payment_window_minutes() -> int:
    try:
        return max(int(getattr(settings, "RENTAL_PAYMENT_WINDOW_MINUTES", 30)), 1)
    except (TypeError, ValueError):
        return 30


def _reason_message(remote: dict, default: str = "Payment was rejected or failed.") -> str:
    reason = (remote or {}).get("reason")
    if isinstance(reason, dict):
        return str(reason.get("message") or reason.get("code") or default)
    if reason:
        return str(reason)
    return default


def _verify_remote_payload(tx: RentalTransaction, remote: dict) -> list[str]:
    errors: list[str] = []
    remote_amount = (remote or {}).get("amount")
    if remote_amount is None:
        errors.append("MTN status response is missing the amount.")
    else:
        try:
            if Decimal(str(remote_amount)).quantize(Decimal("0.01")) != tx.amount.quantize(Decimal("0.01")):
                errors.append(f"Amount mismatch: expected {tx.amount}, received {remote_amount}.")
        except (InvalidOperation, ValueError):
            errors.append(f"Amount mismatch: expected {tx.amount}, received {remote_amount}.")
    remote_currency = (remote or {}).get("currency")
    if not remote_currency:
        errors.append("MTN status response is missing the currency.")
    elif str(remote_currency).upper() != tx.currency.upper():
        errors.append(f"Currency mismatch: expected {tx.currency}, received {remote_currency}.")
    remote_external = (remote or {}).get("externalId")
    if not remote_external:
        errors.append("MTN status response is missing the external reference.")
    elif str(remote_external) != tx.external_id:
        errors.append(f"Reference mismatch: expected {tx.external_id}, received {remote_external}.")
    payer = (remote or {}).get("payer")
    if isinstance(payer, dict) and payer.get("partyId"):
        remote_digits = re.sub(r"\D", "", str(payer["partyId"]))
        if remote_digits and remote_digits != tx.phone and not remote_digits.endswith(tx.phone) and not tx.phone.endswith(remote_digits):
            errors.append("Payer MSISDN does not match the payment transaction phone number.")
    return errors


def initiate_rental_momo_payment(
    *,
    fee: RentalFee,
    phone: str,
    idempotency_key: str | None = None,
    actor_customer=None,
) -> RentalTransaction:
    try:
        normalized_phone = normalize_msisdn(phone)
    except ValueError as exc:
        raise RentalPaymentError(str(exc), code="invalid_phone") from exc

    idempotency_key = (idempotency_key or "").strip() or None
    now = timezone.now()
    client = MomoCollectionsClient()
    if not client.is_configured():
        raise RentalPaymentError(
            "MTN MoMo is not configured on this server. Add the MoMo credentials to backend/.env.",
            code="momo_not_configured",
            status_code=503,
        )

    viewing = None
    with transaction.atomic():
        fee_locked = RentalFee.objects.select_for_update().select_related(
            "landlord", "landlord__customer", "tenant", "rental_property"
        ).get(pk=fee.pk)
        payer = fee_locked.payer_customer
        if actor_customer is not None and (not payer or payer.pk != actor_customer.pk):
            raise RentalPaymentError(
                "You can only pay rental fees assigned to your own account.",
                code="forbidden_fee",
                status_code=403,
            )
        if not payer:
            raise RentalPaymentError(
                "This fee has no payer account assigned.",
                code="fee_payer_missing",
                status_code=409,
            )

        group_fees = [fee_locked]
        if fee_locked.viewing_request_id and fee_locked.fee_type in (
            RentalFeeRule.FEE_VIEWING_RESERVATION,
            RentalFeeRule.FEE_TENANT_FINDER,
        ):
            viewing = (
                ViewingRequest.objects.select_for_update()
                .select_related("rental_property", "rental_property__landlord", "rental_property__landlord__customer", "tenant")
                .filter(pk=fee_locked.viewing_request_id)
                .first()
            )
            if not viewing or viewing.tenant_id != payer.pk:
                raise RentalPaymentError("This viewing fee is not assigned to your account.", code="forbidden_fee", status_code=403)
            if viewing.status != ViewingRequest.STATUS_LANDLORD_CONFIRMED:
                raise RentalPaymentError(
                    "This viewing request is no longer awaiting payment. Do not pay a viewing fee for a closed viewing request.",
                    code="viewing_not_payable",
                    status_code=409,
                )
            locked_property = (
                RentalProperty.objects.select_for_update()
                .select_related("landlord", "landlord__customer", "location")
                .get(pk=viewing.rental_property_id)
            )
            viewing.rental_property = locked_property
            if not viewing.rental_property.is_public:
                raise RentalPaymentError(
                    "This rental property is no longer available for viewing payment. Do not pay; if you already paid, request a refund from My Rentals.",
                    code="property_unavailable",
                    status_code=409,
                )
            ensured = ensure_viewing_payment_fees(viewing)
            group_fees = [
                RentalFee.objects.select_for_update()
                .select_related("rental_property", "landlord", "landlord__customer", "tenant")
                .get(pk=row.pk)
                for row in ensured
            ]

        disallowed = [
            item for item in group_fees if item.status not in (RentalFee.STATUS_PAYABLE, RentalFee.STATUS_PAID, RentalFee.STATUS_WAIVED)
        ]
        if disallowed:
            raise RentalPaymentError(
                "One or more rental fees for this payment are not currently payable.",
                code="fee_not_payable",
                status_code=409,
            )
        payable_fees = [item for item in group_fees if item.status == RentalFee.STATUS_PAYABLE and item.amount > 0]
        if not payable_fees:
            existing_success = (
                RentalTransaction.objects.filter(
                    Q(rental_fee__in=group_fees) | Q(allocations__rental_fee__in=group_fees),
                    status=RentalTransaction.STATUS_SUCCESSFUL,
                )
                .distinct()
                .order_by("-created_at")
                .first()
            )
            if existing_success:
                return existing_success
            if all(item.status == RentalFee.STATUS_WAIVED or item.amount <= 0 for item in group_fees):
                raise RentalPaymentError(
                    "The applicable rental fees have been waived and do not require payment.",
                    code="fee_waived",
                    status_code=409,
                )
            raise RentalPaymentError("This rental fee is already marked paid.", code="already_paid", status_code=409)

        def covers_any_fee(tx_obj, fees):
            covered_ids = {tx_obj.rental_fee_id}
            covered_ids.update(tx_obj.allocations.values_list("rental_fee_id", flat=True))
            return any(item.pk in covered_ids for item in fees)

        if idempotency_key:
            existing = RentalTransaction.objects.prefetch_related("allocations").filter(idempotency_key=idempotency_key).first()
            if existing:
                if not covers_any_fee(existing, group_fees):
                    raise RentalPaymentError(
                        "This idempotency key was already used for another rental fee.",
                        code="idempotency_conflict",
                        status_code=409,
                    )
                return existing

        group_transactions = RentalTransaction.objects.filter(
            Q(rental_fee__in=group_fees) | Q(allocations__rental_fee__in=group_fees)
        ).distinct()
        review_tx = group_transactions.filter(status=RentalTransaction.STATUS_REQUIRES_REVIEW).order_by("-created_at").first()
        if review_tx:
            raise RentalPaymentError(
                f"A previous payment request for this rental ({review_tx.reference}) requires ROOMZA administrator review. A new payment cannot be initiated until that review is resolved.",
                code="payment_under_review",
                status_code=409,
            )

        existing_active = group_transactions.filter(
            status__in=[RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING]
        ).order_by("-created_at").first()
        if existing_active:
            if existing_active.expires_at and existing_active.expires_at <= now:
                existing_active.status = RentalTransaction.STATUS_EXPIRED
                existing_active.failure_reason = "Previous payment request expired before approval."
                existing_active.completed_at = now
                existing_active.save()
                log_rental_payment(existing_active, "payment.previous_expired", existing_active.failure_reason, level="WARNING")
            else:
                return existing_active

        existing_success = group_transactions.filter(status=RentalTransaction.STATUS_SUCCESSFUL).order_by("-created_at").first()
        if existing_success and not payable_fees:
            return existing_success

        currencies = {item.currency for item in payable_fees}
        if len(currencies) > 1:
            raise RentalPaymentError(
                "The rental fees for this checkout have conflicting currencies. Contact ROOMZA support.",
                code="currency_mismatch",
                status_code=409,
            )
        total_amount = sum((item.amount for item in payable_fees), Decimal("0.00")).quantize(Decimal("0.01"))
        lead_fee = next((item for item in payable_fees if item.pk == fee_locked.pk), payable_fees[0])
        expires_at = now + timedelta(minutes=_payment_window_minutes())
        tx = RentalTransaction.objects.create(
            reference="",
            momo_reference_id=uuid.uuid4(),
            rental_fee=lead_fee,
            payer_customer=payer,
            purpose=lead_fee.fee_type,
            amount=total_amount,
            currency=lead_fee.currency,
            phone=normalized_phone,
            status=RentalTransaction.STATUS_INITIATED,
            idempotency_key=idempotency_key,
            expires_at=expires_at,
        )
        for item in payable_fees:
            RentalTransactionAllocation.objects.create(transaction=tx, rental_fee=item, amount=item.amount)
        tx.request_payload = {
            "reference_id": str(tx.momo_reference_id),
            "amount": str(tx.amount),
            "currency": tx.currency,
            "external_id": tx.external_id,
            "phone": tx.phone,
            "rental_fee_id": tx.rental_fee_id,
            "fee_allocations": [{"fee_type": item.fee_type, "rental_fee_id": item.pk, "amount": str(item.amount)} for item in payable_fees],
            "purpose": tx.purpose,
            "property": lead_fee.rental_property.title,
        }
        tx.save(update_fields=["request_payload"])
        log_rental_payment(
            tx,
            "rental_payment.created",
            f"Rental payment transaction created for {len(payable_fees)} fee(s), total {total_amount} {tx.currency}.",
            payload={"payment_reference": tx.reference, "momo_reference_id": str(tx.momo_reference_id), "fee_ids": [item.pk for item in payable_fees]},
        )
        if viewing:
            viewing.payment_expires_at = expires_at
            viewing.save(update_fields=["payment_expires_at", "updated_at"])

    try:
        result = client.request_to_pay(
            reference_id=str(tx.momo_reference_id),
            amount=str(tx.amount),
            currency=tx.currency,
            phone=tx.phone,
            external_id=tx.external_id,
            payer_message=f"ROOMZA rental {tx.get_purpose_display()}",
            payee_note=f"ROOMZA rental fee {tx.rental_fee_id}",
            callback_url=build_rental_callback_url(tx.momo_reference_id),
        )
    except Exception as exc:
        logger.warning("Rental MoMo Request to Pay failed for %s: %s", tx.reference, exc)
        with transaction.atomic():
            tx_locked = RentalTransaction.objects.select_for_update().get(pk=tx.pk)
            tx_locked.status = RentalTransaction.STATUS_FAILED
            tx_locked.failure_reason = str(exc)
            tx_locked.response_payload = {"error": str(exc)}
            tx_locked.completed_at = timezone.now()
            tx_locked.save()
            log_rental_payment(
                tx_locked,
                "request_to_pay.failed",
                str(exc),
                payload={"error": str(exc)},
                level="ERROR",
            )
        raise RentalPaymentError(
            "Could not initiate the MTN MoMo rental payment request. Please try again.",
            code="initiation_failed",
            status_code=502,
        ) from exc

    with transaction.atomic():
        tx_locked = RentalTransaction.objects.select_for_update().get(pk=tx.pk)
        tx_locked.status = RentalTransaction.STATUS_PENDING
        tx_locked.initiated_at = timezone.now()
        tx_locked.response_payload = result
        tx_locked.save()
        log_rental_payment(
            tx_locked,
            "request_to_pay.accepted",
            "MTN MoMo accepted the rental Request to Pay (HTTP 202). Awaiting customer approval.",
            payload=result,
        )
        return tx_locked


def _finalize_viewing_reservation(
    viewing: ViewingRequest,
    tx: RentalTransaction,
    now,
    reservation_status: str,
) -> ViewingAppointment:
    appointment, created = ViewingAppointment.objects.get_or_create(
        viewing_request=viewing,
        defaults={
            "scheduled_for": viewing.preferred_datetime,
            "status": ViewingAppointment.STATUS_SCHEDULED,
            "confirmed_at": now,
            "tenant_notified_at": now,
            "landlord_notified_at": now,
            "reminder_due_at": (
                viewing.preferred_datetime - timedelta(hours=1)
                if viewing.preferred_datetime - timedelta(hours=1) > now
                else None
            ),
        },
    )
    viewing.status = ViewingRequest.STATUS_VIEWING_RESERVED
    viewing.reservation_fee_status = reservation_status
    viewing.payment_expires_at = None
    viewing.contact_revealed_at = viewing.contact_revealed_at or now
    viewing.save(
        update_fields=[
            "status",
            "reservation_fee_status",
            "payment_expires_at",
            "contact_revealed_at",
            "updated_at",
        ]
    )
    return appointment


def reconcile_rental_transaction(tx_id: int, remote_payload: dict, *, source: str = "status") -> RentalTransaction:
    """Verify and apply a rental payment result exactly once."""
    remote_status = str((remote_payload or {}).get("status") or "").upper().strip()
    now = timezone.now()
    notification_event = ""
    viewing_for_notification = None
    fee_for_notification = None

    with transaction.atomic():
        tx = RentalTransaction.objects.select_for_update().select_related(
            "rental_fee", "rental_fee__rental_property", "rental_fee__tenant", "rental_fee__landlord", "payer_customer"
        ).get(pk=tx_id)
        allocation_fee_ids = list(tx.allocations.values_list("rental_fee_id", flat=True))
        fee_ids = set(allocation_fee_ids or [tx.rental_fee_id])
        fees_locked = list(
            RentalFee.objects.select_for_update()
            .select_related("rental_property", "landlord", "landlord__customer", "tenant", "viewing_request")
            .filter(pk__in=fee_ids)
        )
        fees_by_id = {item.pk: item for item in fees_locked}
        fee = fees_by_id.get(tx.rental_fee_id) or fees_locked[0]
        tx.raw_status_payload = remote_payload or {}
        tx.momo_status = remote_status[:32]
        tx.verified_at = now
        financial_id = (remote_payload or {}).get("financialTransactionId")
        if financial_id:
            tx.momo_financial_transaction_id = str(financial_id)[:120]

        if tx.status == RentalTransaction.STATUS_SUCCESSFUL:
            tx.save()
            return tx

        if remote_status == "SUCCESSFUL":
            if tx.status in (RentalTransaction.STATUS_FAILED, RentalTransaction.STATUS_EXPIRED, RentalTransaction.STATUS_CANCELLED):
                tx.status = RentalTransaction.STATUS_REQUIRES_REVIEW
                tx.flagged_for_review = True
                tx.review_reason = (
                    "MTN reported a successful payment after the rental payment request had already ended. "
                    "Administrator review is required before confirming any rental viewing or fee."
                )
                tx.save()
                log_rental_payment(
                    tx,
                    "verification.late_success",
                    tx.review_reason,
                    payload={"source": source, "remote": remote_payload},
                    level="WARNING",
                )
                notification_event = "review"
                fee_for_notification = fee
            else:
                mismatches = _verify_remote_payload(tx, remote_payload or {})
                if mismatches:
                    tx.status = RentalTransaction.STATUS_REQUIRES_REVIEW
                    tx.flagged_for_review = True
                    tx.review_reason = " ".join(mismatches)
                    tx.save()
                    log_rental_payment(
                        tx,
                        "verification.mismatch",
                        "MTN reported SUCCESSFUL but the rental payment details did not match.",
                        payload={"mismatches": mismatches, "source": source, "remote": remote_payload},
                        level="ERROR",
                    )
                    notification_event = "review"
                    fee_for_notification = fee
                else:
                    expired = tx.expires_at is not None and tx.expires_at <= now
                    viewing = None
                    viewing_fee = next((item for item in fees_locked if item.viewing_request_id), fee)
                    if viewing_fee.viewing_request_id:
                        viewing = ViewingRequest.objects.select_for_update().select_related("tenant", "rental_property").get(
                            pk=viewing_fee.viewing_request_id
                        )
                        viewing.rental_property = (
                            RentalProperty.objects.select_for_update()
                            .select_related("landlord", "landlord__customer", "location")
                            .get(pk=viewing.rental_property_id)
                        )
                    state_invalid = (
                        any(item.status != RentalFee.STATUS_PAYABLE for item in fees_locked)
                        or bool(viewing and viewing.status != ViewingRequest.STATUS_LANDLORD_CONFIRMED)
                        or bool(viewing and not viewing.rental_property.is_public)
                    )
                    if expired or state_invalid:
                        if (
                            viewing
                            and viewing.status == ViewingRequest.STATUS_VIEWING_RESERVED
                            and viewing.contact_revealed_at
                            and all(item.status == RentalFee.STATUS_PAID for item in fees_locked)
                        ):
                            tx.status = RentalTransaction.STATUS_SUCCESSFUL
                            tx.completed_at = tx.completed_at or now
                            tx.failure_reason = ""
                            tx.save()
                            return tx
                        tx.status = RentalTransaction.STATUS_REQUIRES_REVIEW
                        tx.flagged_for_review = True
                        tx.review_reason = (
                            "Payment succeeded after the rental payment window closed or after one or more fees/request "
                            "were no longer payable. Administrator review is required before confirming the viewing or "
                            "revealing landlord contact details."
                        )
                        tx.save()
                        log_rental_payment(
                            tx,
                            "payment.review_required",
                            tx.review_reason,
                            payload={"source": source, "remote": remote_payload, "expired": expired},
                            level="WARNING",
                        )
                        notification_event = "review"
                        fee_for_notification = fee
                    else:
                        tx.status = RentalTransaction.STATUS_SUCCESSFUL
                        tx.completed_at = now
                        tx.failure_reason = ""
                        tx.flagged_for_review = False
                        tx.review_reason = ""
                        tx.save()
                        for item in fees_locked:
                            item.status = RentalFee.STATUS_PAID
                            item.paid_at = now
                            item.save(update_fields=["status", "paid_at", "updated_at"])
                        if viewing:
                            reservation = (
                                viewing.fees.filter(fee_type=RentalFeeRule.FEE_VIEWING_RESERVATION)
                                .order_by("-created_at")
                                .first()
                            )
                            finder = (
                                viewing.fees.filter(fee_type=RentalFeeRule.FEE_TENANT_FINDER)
                                .order_by("-created_at")
                                .first()
                            )
                            payment_complete = bool(
                                reservation
                                and finder
                                and reservation.status in (RentalFee.STATUS_PAID, RentalFee.STATUS_WAIVED)
                                and finder.status in (RentalFee.STATUS_PAID, RentalFee.STATUS_WAIVED)
                            )
                            if payment_complete:
                                appointment = _finalize_viewing_reservation(
                                    viewing,
                                    tx,
                                    now,
                                    reservation.status if reservation else RentalFee.STATUS_PAID,
                                )
                                log_rental_payment(
                                    tx,
                                    "rental_payment.confirmed",
                                    "MTN MoMo payment verified. Viewing reserved, appointment created and landlord contact disclosed to the paying tenant.",
                                    payload={
                                        "source": source,
                                        "appointment_id": appointment.id,
                                        "fee_ids": sorted(fees_by_id),
                                        "contact_revealed": True,
                                    },
                                )
                                log_rental_audit(
                                    "viewing.landlord_contact_revealed",
                                    object_type="ViewingRequest",
                                    object_id=viewing.pk,
                                    message=f"Landlord contact disclosed to tenant after verified payment for {viewing.reference}.",
                                    payload={
                                        "viewing_reference": viewing.reference,
                                        "tenant_id": viewing.tenant_id,
                                        "fee_ids": sorted(fees_by_id),
                                        "payment_reference": tx.reference,
                                    },
                                )
                                notification_event = "viewing_reserved"
                                viewing_for_notification = viewing
                            else:
                                viewing.payment_expires_at = None
                                viewing.save(update_fields=["payment_expires_at", "updated_at"])
                                log_rental_payment(
                                    tx,
                                    "rental_payment.partial_tenant_fee",
                                    "Verified payment recorded; additional tenant viewing fees are still payable before landlord contact can be disclosed.",
                                    payload={"source": source, "fee_ids": sorted(fees_by_id)},
                                )
                                notification_event = "fee_paid"
                                fee_for_notification = fee
                        else:
                            log_rental_payment(
                                tx,
                                "rental_payment.confirmed",
                                f"MTN MoMo payment verified for {fee.get_fee_type_display()}.",
                                payload={"source": source, "fee_ids": sorted(fees_by_id)},
                            )
                            notification_event = "fee_paid"
                            fee_for_notification = fee
        elif remote_status in ("FAILED", "REJECTED", "CANCELLED"):
            if tx.status in (RentalTransaction.STATUS_SUCCESSFUL, RentalTransaction.STATUS_REQUIRES_REVIEW):
                tx.save()
                return tx
            tx.status = RentalTransaction.STATUS_FAILED
            tx.failure_reason = _reason_message(remote_payload or {})
            tx.completed_at = now
            tx.save()
            log_rental_payment(
                tx,
                "rental_payment.failed",
                tx.failure_reason,
                payload={"source": source, "remote": remote_payload},
                level="WARNING",
            )
            notification_event = "failed"
            fee_for_notification = fee
        elif remote_status == "EXPIRED":
            if tx.status in (RentalTransaction.STATUS_SUCCESSFUL, RentalTransaction.STATUS_REQUIRES_REVIEW):
                tx.save()
                return tx
            tx.status = RentalTransaction.STATUS_EXPIRED
            tx.failure_reason = _reason_message(remote_payload or {}, "Payment request expired before customer approval.")
            tx.completed_at = now
            tx.save()
            log_rental_payment(
                tx,
                "rental_payment.expired",
                tx.failure_reason,
                payload={"source": source, "remote": remote_payload},
                level="WARNING",
            )
            notification_event = "expired"
            fee_for_notification = fee
        elif remote_status == "PENDING":
            if tx.status in (RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING):
                tx.status = RentalTransaction.STATUS_PENDING
                if tx.expires_at and tx.expires_at <= now:
                    tx.status = RentalTransaction.STATUS_EXPIRED
                    tx.failure_reason = "Payment request expired before customer approval."
                    tx.completed_at = now
                    notification_event = "expired"
                    fee_for_notification = fee
                tx.save()
            else:
                tx.save()
        else:
            log_rental_payment(
                tx,
                "status.unknown",
                f"Unrecognised MTN MoMo status: {remote_status or 'empty'}",
                payload={"source": source, "remote": remote_payload},
                level="WARNING",
            )
            tx.save()

    if notification_event:
        try:
            from . import notifications

            if notification_event == "viewing_reserved" and viewing_for_notification is not None:
                notifications.notify_landlord_viewing_reserved(viewing_for_notification)
                notifications.notify_tenant_viewing_reserved(viewing_for_notification)
            elif notification_event in ("failed", "expired", "review", "fee_paid") and fee_for_notification is not None:
                notifications.notify_rental_payment_update(fee_for_notification, notification_event)
        except Exception:
            logger.exception("Rental payment notification dispatch failed for transaction %s", tx_id)

    return tx


def refresh_rental_transaction(
    tx: RentalTransaction,
    *,
    source: str = "status",
    force: bool = False,
) -> RentalTransaction:
    if not force and tx.status not in (
        RentalTransaction.STATUS_INITIATED,
        RentalTransaction.STATUS_PENDING,
        RentalTransaction.STATUS_EXPIRED,
    ):
        return tx
    if tx.status == RentalTransaction.STATUS_SUCCESSFUL:
        return tx
    if tx.status == RentalTransaction.STATUS_REQUIRES_REVIEW and not force:
        return tx
    client = MomoCollectionsClient()
    if not client.is_configured():
        if tx.is_pending and tx.expires_at and tx.expires_at <= timezone.now():
            with transaction.atomic():
                locked = RentalTransaction.objects.select_for_update().get(pk=tx.pk)
                if locked.status in (RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING):
                    locked.status = RentalTransaction.STATUS_EXPIRED
                    locked.failure_reason = "Payment window expired before payment was completed."
                    locked.completed_at = timezone.now()
                    locked.save()
            tx.refresh_from_db()
        return tx
    try:
        remote_payload = client.get_transaction_status(str(tx.momo_reference_id))
    except MomoError as exc:
        log_rental_payment(
            tx,
            "verification.error",
            f"Could not verify rental payment status with MTN MoMo: {exc}",
            payload={"error": str(exc), "source": source},
            level="ERROR",
        )
        return tx
    return reconcile_rental_transaction(tx.pk, remote_payload, source=source)


def poll_pending_rental_transactions(limit: int = 100, now=None) -> dict:
    """Refresh active rental transactions with MTN, then expire overdue requests.

    Safe to re-run: successful/final transactions are skipped and callbacks are idempotent.
    """
    now = now or timezone.now()
    limit = min(max(int(limit or 100), 1), 500)
    ids = list(
        RentalTransaction.objects.filter(
            status__in=[RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING]
        )
        .order_by("created_at")
        .values_list("id", flat=True)[:limit]
    )
    checked = 0
    errors = 0
    for tx_id in ids:
        tx = RentalTransaction.objects.select_related("rental_fee").filter(pk=tx_id).first()
        if not tx:
            continue
        checked += 1
        try:
            if tx.expires_at and tx.expires_at <= now:
                refresh_rental_transaction(tx, source="poll", force=False)
            else:
                refresh_rental_transaction(tx, source="poll", force=False)
        except Exception as exc:
            errors += 1
            logger.warning("Rental payment poll failed for %s: %s", tx.reference, exc)
            log_rental_payment(tx, "poll.error", str(exc), payload={"error": str(exc)}, level="ERROR")
    expired = expire_overdue_rental_transactions(now)
    return {"checked": checked, "errors": errors, "expired": expired}


def expire_overdue_rental_transactions(now=None) -> int:
    now = now or timezone.now()
    ids = list(
        RentalTransaction.objects.filter(
            status__in=[RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING],
            expires_at__isnull=False,
            expires_at__lte=now,
        ).values_list("id", flat=True)
    )
    expired_count = 0
    client = MomoCollectionsClient()
    for tx_id in ids:
        tx = RentalTransaction.objects.filter(pk=tx_id).first()
        if not tx:
            continue
        if client.is_configured():
            try:
                tx = refresh_rental_transaction(tx, source="timeout")
            except Exception as exc:
                logger.warning("Rental timeout reconciliation failed for %s: %s", tx.reference, exc)
        if tx.status in (RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING):
            with transaction.atomic():
                locked = RentalTransaction.objects.select_for_update().get(pk=tx.pk)
                if locked.status in (RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING):
                    locked.status = RentalTransaction.STATUS_EXPIRED
                    locked.failure_reason = "Payment window expired before payment was completed."
                    locked.completed_at = now
                    locked.save()
                    log_rental_payment(locked, "rental_payment.expired", locked.failure_reason, level="WARNING")
                    expired_count += 1
    return expired_count
