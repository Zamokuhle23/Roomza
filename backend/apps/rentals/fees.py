"""Configurable rental fee resolution, calculation and fee records."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import RentalFee, RentalFeeRule, RentalProperty


MONEY = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value or "0")).quantize(MONEY, rounding=ROUND_HALF_UP)


def _defaults_for(fee_type: str) -> dict:
    currency = getattr(settings, "RENTAL_DEFAULT_CURRENCY", "SZL")
    if fee_type == RentalFeeRule.FEE_VIEWING_RESERVATION:
        return {
            "amount": _money(getattr(settings, "RENTAL_VIEWING_RESERVATION_FEE", "100.00")),
            "percentage": Decimal("0.00"),
            "amount_type": RentalFeeRule.AMOUNT_FIXED,
            "currency": currency,
            "description": "Tenant viewing reservation fee",
            "refundable": True,
            "refund_percentage": Decimal("100.00"),
            "refund_window_hours": 0,
            "refund_policy_note": (
                "Refundable if the landlord cannot honour the confirmed viewing or ROOMZA cancels it. "
                "Refund requests are reviewed by ROOMZA before processing."
            ),
        }
    if fee_type == RentalFeeRule.FEE_TENANT_FINDER:
        raw_pct = str(getattr(settings, "RENTAL_FINDER_FEE_PERCENTAGE", "") or "").strip()
        try:
            pct = Decimal(raw_pct) if raw_pct else Decimal("0.00")
        except InvalidOperation:
            pct = Decimal("0.00")
        return {
            "amount": _money(getattr(settings, "RENTAL_TENANT_FINDER_FEE", "500.00")),
            "percentage": pct,
            "amount_type": RentalFeeRule.AMOUNT_PERCENTAGE if pct > 0 else RentalFeeRule.AMOUNT_FIXED,
            "currency": currency,
            "description": "Tenant finder's fee (paid with the reservation fee; earned only on confirmed successful rental)",
            "refundable": True,
            "refund_percentage": Decimal("100.00"),
            "refund_window_hours": 0,
            "refund_policy_note": (
                "Paid with the reservation fee to unlock landlord contact, but earned by ROOMZA only when the tenant "
                "confirms a successful rental under the configured conditions. If no qualifying rental completes, "
                "refund eligibility follows this rule and ROOMZA admin review."
            ),
        }
    raw_pct = str(getattr(settings, "RENTAL_LISTING_FEE_PERCENTAGE", "") or "").strip()
    try:
        pct = Decimal(raw_pct) if raw_pct else Decimal("0.00")
    except InvalidOperation:
        pct = Decimal("0.00")
    return {
        "amount": _money(getattr(settings, "RENTAL_LANDLORD_LISTING_FEE", "100.00")),
        "percentage": pct,
        "amount_type": RentalFeeRule.AMOUNT_PERCENTAGE if pct > 0 else RentalFeeRule.AMOUNT_FIXED,
        "currency": currency,
        "description": "Roomza listing fee deducted from a confirmed successful rental transaction",
        "refundable": False,
        "refund_percentage": Decimal("0.00"),
        "refund_window_hours": 0,
        "refund_policy_note": (
            "No upfront landlord listing fee is charged. This fee is deducted by ROOMZA from the tenant's successful "
            "rental payment when the tenant confirms the completed rental; adjustments require admin review."
        ),
    }


def resolve_fee_rule(fee_type: str, rental_property: RentalProperty | None = None) -> RentalFeeRule | None:
    base = RentalFeeRule.objects.filter(fee_type=fee_type, is_active=True)
    if rental_property is not None:
        property_rule = (
            base.filter(property=rental_property).order_by("-priority", "id").first()
        )
        if property_rule:
            return property_rule
        landlord_rule = (
            base.filter(property__isnull=True, landlord=rental_property.landlord)
            .order_by("-priority", "id")
            .first()
        )
        if landlord_rule:
            return landlord_rule
    return base.filter(property__isnull=True, landlord__isnull=True).order_by("-priority", "id").first()


def calculate_rule_amount(rule: RentalFeeRule | None, fee_type: str, monthly_rent: Decimal) -> Decimal:
    if rule is None:
        defaults = _defaults_for(fee_type)
        if defaults["amount_type"] == RentalFeeRule.AMOUNT_PERCENTAGE:
            return _money(monthly_rent * defaults["percentage"] / Decimal("100"))
        return _money(defaults["amount"])
    if rule.amount_type == RentalFeeRule.AMOUNT_PERCENTAGE:
        return _money(monthly_rent * rule.percentage / Decimal("100"))
    return _money(rule.fixed_amount)


def describe_fee(fee_type: str, rule: RentalFeeRule | None, monthly_rent: Decimal, amount: Decimal) -> str:
    if rule is not None:
        scope = (
            f"property-specific rule '{rule.name}'"
            if rule.property_id
            else (f"landlord rule '{rule.name}'" if rule.landlord_id else f"standard rule '{rule.name}'")
        )
        if rule.description:
            return f"{rule.description} — {scope}."
        return f"{rule.get_fee_type_display()} charged under {scope}."
    defaults = _defaults_for(fee_type)
    if defaults["amount_type"] == RentalFeeRule.AMOUNT_PERCENTAGE:
        return f"{defaults['description']} — {defaults['percentage']}% of monthly rent (E{amount})."
    return f"{defaults['description']} — fixed fee of E{amount}."


def fee_quote(fee_type: str, rental_property: RentalProperty) -> dict:
    if fee_type not in dict(RentalFeeRule.FEE_TYPE_CHOICES):
        raise ValueError("Unknown rental fee type.")
    rule = resolve_fee_rule(fee_type, rental_property)
    amount = calculate_rule_amount(rule, fee_type, rental_property.monthly_rent)
    if rule is not None:
        currency = rule.currency
        refundable = rule.refundable
        refund_percentage = rule.refund_percentage
        refund_window_hours = rule.refund_window_hours
        refund_policy_note = rule.refund_policy_note
        amount_type = rule.amount_type
        fixed_amount = rule.fixed_amount
        percentage = rule.percentage
    else:
        defaults = _defaults_for(fee_type)
        currency = defaults["currency"]
        refundable = defaults["refundable"]
        refund_percentage = defaults["refund_percentage"]
        refund_window_hours = defaults["refund_window_hours"]
        refund_policy_note = defaults["refund_policy_note"]
        amount_type = defaults["amount_type"]
        fixed_amount = defaults["amount"] if amount_type == RentalFeeRule.AMOUNT_FIXED else Decimal("0.00")
        percentage = defaults["percentage"]
    return {
        "fee_type": fee_type,
        "label": dict(RentalFeeRule.FEE_TYPE_CHOICES)[fee_type],
        "amount": str(amount),
        "currency": currency,
        "amount_type": amount_type,
        "fixed_amount": str(_money(fixed_amount)),
        "percentage": str(percentage),
        "description": describe_fee(fee_type, rule, rental_property.monthly_rent, amount),
        "rule_id": rule.id if rule else None,
        "rule_name": rule.name if rule else "",
        "refundable": refundable,
        "refund_percentage": str(refund_percentage),
        "refund_window_hours": refund_window_hours,
        "refund_policy_note": refund_policy_note,
    }


def quote_rental_fees(rental_property: RentalProperty, fee_types: list[str] | None = None) -> list[dict]:
    types = fee_types or [
        RentalFeeRule.FEE_VIEWING_RESERVATION,
        RentalFeeRule.FEE_TENANT_FINDER,
        RentalFeeRule.FEE_LANDLORD_LISTING,
    ]
    return [fee_quote(fee_type, rental_property) for fee_type in types]


def calculate_refund_entitlement(fee: RentalFee, *, now=None) -> tuple[Decimal, str]:
    """Return (eligible_amount, policy_note) without automatically approving a refund."""
    now = now or timezone.now()
    if fee.status != RentalFee.STATUS_PAID:
        return Decimal("0.00"), "Only paid fees can be refunded."
    rule = fee.fee_rule
    if rule is None:
        defaults = _defaults_for(fee.fee_type)
        refundable = defaults["refundable"]
        refund_percentage = defaults["refund_percentage"]
        refund_window_hours = defaults["refund_window_hours"]
        note = defaults["refund_policy_note"]
    else:
        refundable = rule.refundable
        refund_percentage = rule.refund_percentage
        refund_window_hours = rule.refund_window_hours or 0
        note = rule.refund_policy_note or "Refund eligibility follows the disclosed fee policy and admin review."
    if not refundable:
        return Decimal("0.00"), note or "This fee is non-refundable under the disclosed policy; admin may still review."
    if refund_window_hours and fee.paid_at and now > fee.paid_at + timedelta(hours=refund_window_hours):
        return Decimal("0.00"), f"The configured {refund_window_hours}-hour refund window has passed. {note}".strip()
    eligible = _money(fee.amount - fee.refunded_amount) * refund_percentage / Decimal("100")
    return _money(eligible), note


def ensure_viewing_reservation_fee(viewing) -> RentalFee:
    rental_property = viewing.rental_property
    fee_type = RentalFeeRule.FEE_VIEWING_RESERVATION
    rule = resolve_fee_rule(fee_type, rental_property)
    amount = calculate_rule_amount(rule, fee_type, rental_property.monthly_rent)
    description = describe_fee(fee_type, rule, rental_property.monthly_rent, amount)
    defaults = _defaults_for(fee_type)
    dedupe_key = f"viewing:{viewing.pk}:reservation"
    with transaction.atomic():
        fee, created = RentalFee.objects.get_or_create(
            dedupe_key=dedupe_key,
            defaults={
                "fee_type": fee_type,
                "payable_by": RentalFee.PAYABLE_BY_TENANT,
                "rental_property": rental_property,
                "landlord": rental_property.landlord,
                "tenant": viewing.tenant,
                "viewing_request": viewing,
                "fee_rule": rule,
                "description": description,
                "amount": amount,
                "currency": rule.currency if rule else defaults["currency"],
                "status": RentalFee.STATUS_QUOTED,
            },
        )
        if created or viewing.reservation_fee_id != fee.id:
            viewing.reservation_fee = fee
            viewing.reservation_fee_amount = fee.amount
            viewing.reservation_fee_currency = fee.currency
            viewing.reservation_fee_status = fee.status
            viewing.reservation_fee_description = fee.description
            viewing.save(
                update_fields=[
                    "reservation_fee",
                    "reservation_fee_amount",
                    "reservation_fee_currency",
                    "reservation_fee_status",
                    "reservation_fee_description",
                    "updated_at",
                ]
            )
    return fee


def activate_viewing_reservation_fee(viewing) -> RentalFee:
    fee = viewing.reservation_fee or ensure_viewing_reservation_fee(viewing)
    now = timezone.now()
    with transaction.atomic():
        fee = RentalFee.objects.select_for_update().get(pk=fee.pk)
        if fee.amount <= 0:
            fee.status = RentalFee.STATUS_WAIVED
            fee.waived_at = now
            fee.payable_at = None
        elif fee.status in (RentalFee.STATUS_QUOTED, RentalFee.STATUS_FAILED):
            fee.status = RentalFee.STATUS_PAYABLE
            fee.payable_at = now
        fee.save()
        viewing.reservation_fee = fee
        viewing.reservation_fee_status = fee.status
        viewing.save(update_fields=["reservation_fee", "reservation_fee_status", "updated_at"])
    return fee


def ensure_viewing_finder_fee(viewing) -> RentalFee:
    rental_property = viewing.rental_property
    fee_type = RentalFeeRule.FEE_TENANT_FINDER
    rule = resolve_fee_rule(fee_type, rental_property)
    amount = calculate_rule_amount(rule, fee_type, rental_property.monthly_rent)
    description = describe_fee(fee_type, rule, rental_property.monthly_rent, amount)
    defaults = _defaults_for(fee_type)
    return RentalFee.objects.get_or_create(
        dedupe_key=f"viewing:{viewing.pk}:finder",
        defaults={
            "fee_type": fee_type,
            "payable_by": RentalFee.PAYABLE_BY_TENANT,
            "rental_property": rental_property,
            "landlord": rental_property.landlord,
            "tenant": viewing.tenant,
            "viewing_request": viewing,
            "fee_rule": rule,
            "description": description,
            "amount": amount,
            "currency": rule.currency if rule else defaults["currency"],
            "status": RentalFee.STATUS_QUOTED,
        },
    )[0]


def activate_viewing_fee(fee: RentalFee, *, now=None) -> RentalFee:
    now = now or timezone.now()
    with transaction.atomic():
        fee = RentalFee.objects.select_for_update().get(pk=fee.pk)
        if fee.amount <= 0:
            if fee.status not in (RentalFee.STATUS_PAID, RentalFee.STATUS_REFUNDED):
                fee.status = RentalFee.STATUS_WAIVED
                fee.waived_at = fee.waived_at or now
                fee.payable_at = None
                fee.save(update_fields=["status", "waived_at", "payable_at", "updated_at"])
        elif fee.status in (RentalFee.STATUS_QUOTED, RentalFee.STATUS_FAILED):
            fee.status = RentalFee.STATUS_PAYABLE
            fee.payable_at = now
            fee.save(update_fields=["status", "payable_at", "updated_at"])
    return fee


def ensure_viewing_payment_fees(viewing) -> list[RentalFee]:
    reservation = ensure_viewing_reservation_fee(viewing)
    finder = ensure_viewing_finder_fee(viewing)
    return [reservation, finder]


def calculate_listing_fee(rental_property: RentalProperty) -> dict:
    fee_type = RentalFeeRule.FEE_LANDLORD_LISTING
    rule = resolve_fee_rule(fee_type, rental_property)
    amount = calculate_rule_amount(rule, fee_type, rental_property.monthly_rent)
    return {
        "amount": amount,
        "currency": rule.currency if rule else getattr(settings, "RENTAL_DEFAULT_CURRENCY", "SZL"),
        "rule": rule,
        "description": describe_fee(fee_type, rule, rental_property.monthly_rent, amount),
    }


def ensure_finder_fee(application) -> RentalFee:
    viewing = application.viewing_request
    fee = viewing.fees.filter(fee_type=RentalFeeRule.FEE_TENANT_FINDER).order_by("-created_at").first()
    if fee is None:
        fee = ensure_viewing_finder_fee(viewing)
    application.finder_fee_due = True
    application.save(update_fields=["finder_fee_due", "updated_at"])
    return fee
