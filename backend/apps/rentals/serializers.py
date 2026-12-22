"""Serializers for the rental marketplace, landlord tools and admin APIs."""

from __future__ import annotations

from decimal import Decimal

from django.db.models import Q
from django.urls import reverse
from rest_framework import serializers

from apps.locations.models import Location
from apps.locations.serializers import LocationSerializer

from . import contacts
from .models import (
    LandlordIncident,
    LandlordProfile,
    LandlordSettlement,
    RentalApplication,
    RentalDispute,
    RentalFee,
    RentalFeeRule,
    RentalLedgerAdjustment,
    RentalPenaltyRule,
    RentalProperty,
    RentalPropertyPhoto,
    RentalRefund,
    RentalSettlementLedger,
    RentalTransaction,
    ViewingAppointment,
    ViewingRequest,
)


class LandlordProfileSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    customer_email = serializers.EmailField(source="customer.email", read_only=True)
    customer_phone = serializers.CharField(source="customer.phone", read_only=True)
    response_rate = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)
    property_count = serializers.SerializerMethodField()
    active_property_count = serializers.SerializerMethodField()

    class Meta:
        model = LandlordProfile
        fields = [
            "id",
            "customer",
            "customer_name",
            "customer_email",
            "customer_phone",
            "business_name",
            "contact_phone",
            "preferred_contact",
            "status",
            "terms_version",
            "terms_accepted_at",
            "verification_note",
            "verified_at",
            "suspended_at",
            "suspended_reason",
            "reinstated_at",
            "total_viewing_requests",
            "responded_viewing_requests",
            "missed_viewing_responses",
            "successful_rentals",
            "reliability_score",
            "response_rate",
            "property_count",
            "active_property_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_property_count(self, obj) -> int:
        return obj.properties.count()

    def get_active_property_count(self, obj) -> int:
        return sum(1 for prop in obj.properties.prefetch_related("fees") if prop.is_public)


class LandlordRegistrationSerializer(serializers.Serializer):
    business_name = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    contact_phone = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    preferred_contact = serializers.ChoiceField(
        choices=[choice[0] for choice in LandlordProfile.CONTACT_CHOICES],
        required=False,
        default=LandlordProfile.CONTACT_WHATSAPP,
    )
    terms_accepted = serializers.BooleanField()
    terms_version = serializers.CharField(max_length=32, required=False, allow_blank=True)


class RentalPropertyPhotoSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()
    has_image = serializers.SerializerMethodField()

    class Meta:
        model = RentalPropertyPhoto
        fields = [
            "id",
            "url",
            "caption",
            "is_primary",
            "sort_order",
            "content_type",
            "file_size",
            "has_image",
            "created_at",
        ]

    def get_url(self, obj) -> str:
        if obj.image:
            request = self.context.get("request")
            path = reverse("rental-photo-image", args=[obj.pk])
            return request.build_absolute_uri(path) if request else path
        return obj.external_url

    def get_has_image(self, obj) -> bool:
        return bool(obj.image)


class RentalPropertyPublicSerializer(serializers.ModelSerializer):
    location = LocationSerializer(read_only=True)
    photos = RentalPropertyPhotoSerializer(many=True, read_only=True)
    primary_image = serializers.SerializerMethodField()
    property_type_display = serializers.CharField(source="get_property_type_display", read_only=True)
    furnished_display = serializers.CharField(source="get_furnished_display", read_only=True)
    availability_display = serializers.CharField(source="get_availability_status_display", read_only=True)
    landlord_business_name = serializers.SerializerMethodField()
    landlord_verified = serializers.SerializerMethodField()

    class Meta:
        model = RentalProperty
        fields = [
            "id",
            "title",
            "slug",
            "description",
            "town",
            "neighbourhood",
            "address_hint",
            "location",
            "property_type",
            "property_type_display",
            "monthly_rent",
            "currency",
            "bedrooms",
            "bathrooms",
            "furnished",
            "furnished_display",
            "amenities",
            "photos",
            "primary_image",
            "availability_status",
            "availability_display",
            "featured",
            "landlord_business_name",
            "landlord_verified",
            "created_at",
            "updated_at",
        ]

    def get_primary_image(self, obj) -> str:
        photo = obj.photos.filter(is_primary=True).first() or obj.photos.first()
        if not photo:
            return ""
        if photo.image:
            request = self.context.get("request")
            path = reverse("rental-photo-image", args=[photo.pk])
            return request.build_absolute_uri(path) if request else path
        return photo.external_url

    def get_landlord_business_name(self, obj) -> str:
        return obj.landlord.business_name or ""

    def get_landlord_verified(self, obj) -> bool:
        return obj.landlord.status == LandlordProfile.STATUS_VERIFIED


class RentalPropertyWriteSerializer(serializers.ModelSerializer):
    location = serializers.PrimaryKeyRelatedField(
        queryset=Location.objects.filter(is_active=True)
    )
    amenities = serializers.ListField(child=serializers.CharField(max_length=80), required=False, default=list)

    class Meta:
        model = RentalProperty
        fields = [
            "location",
            "title",
            "description",
            "town",
            "neighbourhood",
            "address_hint",
            "property_type",
            "monthly_rent",
            "currency",
            "bedrooms",
            "bathrooms",
            "furnished",
            "amenities",
            "ownership_authorization",
            "ownership_document",
            "landlord_contact_phone",
            "landlord_contact_whatsapp",
        ]
        extra_kwargs = {
            "ownership_document": {"required": False, "allow_null": True},
            "currency": {"required": False},
            "description": {"required": True},
        }

    def validate_monthly_rent(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError("Monthly rent must be greater than zero.")
        return value

    def validate_title(self, value):
        text = str(value or "").strip()
        if len(text) < 3:
            raise serializers.ValidationError("Enter a descriptive property title.")
        return text

    def validate_amenities(self, value):
        cleaned = []
        for item in value or []:
            text = str(item or "").strip()[:80]
            if text and text not in cleaned:
                cleaned.append(text)
        return cleaned[:60]


class LandlordPropertySerializer(serializers.ModelSerializer):
    location = LocationSerializer(read_only=True)
    photos = RentalPropertyPhotoSerializer(many=True, read_only=True)
    primary_image = serializers.SerializerMethodField()
    moderation_display = serializers.CharField(source="get_moderation_status_display", read_only=True)
    availability_display = serializers.CharField(source="get_availability_status_display", read_only=True)
    property_type_display = serializers.CharField(source="get_property_type_display", read_only=True)
    furnished_display = serializers.CharField(source="get_furnished_display", read_only=True)
    has_ownership_document = serializers.SerializerMethodField()
    is_public = serializers.SerializerMethodField()
    ownership_document_url = serializers.SerializerMethodField()

    class Meta:
        model = RentalProperty
        fields = [
            "id",
            "landlord",
            "location",
            "title",
            "slug",
            "description",
            "town",
            "neighbourhood",
            "address_hint",
            "property_type",
            "property_type_display",
            "monthly_rent",
            "currency",
            "bedrooms",
            "bathrooms",
            "furnished",
            "furnished_display",
            "amenities",
            "landlord_contact_phone",
            "landlord_contact_whatsapp",
            "ownership_authorization",
            "has_ownership_document",
            "ownership_document_url",
            "is_public",
            "featured",
            "evidence_requested_at",
            "evidence_request_note",
            "moderation_status",
            "moderation_display",
            "availability_status",
            "availability_display",
            "rejection_reason",
            "submitted_at",
            "approved_at",
            "approved_by",
            "archived_at",
            "view_count",
            "viewing_request_count",
            "successful_rental_count",
            "photos",
            "primary_image",
            "created_at",
            "updated_at",
        ]

    def get_primary_image(self, obj) -> str:
        photo = obj.photos.filter(is_primary=True).first() or obj.photos.first()
        if not photo:
            return ""
        if photo.image:
            request = self.context.get("request")
            path = reverse("rental-photo-image", args=[photo.pk])
            return request.build_absolute_uri(path) if request else path
        return photo.external_url

    def get_has_ownership_document(self, obj) -> bool:
        return bool(obj.ownership_document)

    def get_is_public(self, obj) -> bool:
        return obj.is_public

    def get_ownership_document_url(self, obj) -> str | None:
        if not obj.ownership_document:
            return None
        request = self.context.get("request")
        path = reverse("rental-ownership-document", args=[obj.pk])
        return request.build_absolute_uri(path) if request else path


class RentalAdminPropertySerializer(LandlordPropertySerializer):
    landlord_name = serializers.CharField(source="landlord.business_name", read_only=True)
    landlord_customer_name = serializers.CharField(source="landlord.customer.full_name", read_only=True)
    landlord_customer_email = serializers.EmailField(source="landlord.customer.email", read_only=True)
    landlord_status = serializers.CharField(source="landlord.status", read_only=True)
    approved_by_username = serializers.CharField(source="approved_by.username", read_only=True)
    location_id = serializers.IntegerField(source="location.id", read_only=True)

    class Meta(LandlordPropertySerializer.Meta):
        fields = LandlordPropertySerializer.Meta.fields + [
            "landlord_name",
            "landlord_customer_name",
            "landlord_customer_email",
            "landlord_status",
            "approved_by_username",
            "location_id",
        ]


class RentalFeeRuleSerializer(serializers.ModelSerializer):
    fee_type_display = serializers.CharField(source="get_fee_type_display", read_only=True)
    amount_type_display = serializers.CharField(source="get_amount_type_display", read_only=True)
    property_title = serializers.CharField(source="property.title", read_only=True)
    landlord_name = serializers.CharField(source="landlord.business_name", read_only=True)

    class Meta:
        model = RentalFeeRule
        fields = [
            "id",
            "name",
            "fee_type",
            "fee_type_display",
            "property",
            "property_title",
            "landlord",
            "landlord_name",
            "amount_type",
            "amount_type_display",
            "fixed_amount",
            "percentage",
            "basis",
            "currency",
            "is_active",
            "priority",
            "refundable",
            "refund_percentage",
            "refund_window_hours",
            "refund_policy_note",
            "description",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def validate(self, attrs):
        if attrs.get("property") and attrs.get("landlord"):
            raise serializers.ValidationError("Set either a property override or a landlord override, not both.")
        if attrs.get("property") and attrs.get("landlord") and attrs["property"].landlord_id != attrs["landlord"].id:
            raise serializers.ValidationError("The property and landlord override must belong together.")
        amount_type = attrs.get("amount_type", getattr(self.instance, "amount_type", RentalFeeRule.AMOUNT_FIXED))
        if amount_type == RentalFeeRule.AMOUNT_FIXED and attrs.get("fixed_amount", getattr(self.instance, "fixed_amount", Decimal("0.00"))) < 0:
            raise serializers.ValidationError("Fixed amount cannot be negative.")
        return attrs


class ViewingAppointmentSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = ViewingAppointment
        fields = [
            "id",
            "scheduled_for",
            "status",
            "status_display",
            "confirmed_at",
            "reminder_due_at",
            "reminder_sent_at",
            "completed_at",
            "cancelled_at",
            "notes",
            "created_at",
            "updated_at",
        ]


class RentalFeeSerializer(serializers.ModelSerializer):
    fee_type_display = serializers.CharField(source="get_fee_type_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    property_title = serializers.CharField(source="rental_property.title", read_only=True)
    property_slug = serializers.CharField(source="rental_property.slug", read_only=True)
    landlord_name = serializers.CharField(source="landlord.business_name", read_only=True)
    viewing_reference = serializers.CharField(source="viewing_request.reference", read_only=True)
    application_reference = serializers.CharField(source="rental_application.reference", read_only=True)
    transaction_count = serializers.SerializerMethodField()

    class Meta:
        model = RentalFee
        fields = [
            "id",
            "fee_type",
            "fee_type_display",
            "payable_by",
            "rental_property",
            "property_title",
            "property_slug",
            "landlord",
            "landlord_name",
            "tenant",
            "viewing_request",
            "viewing_reference",
            "rental_application",
            "application_reference",
            "fee_rule",
            "description",
            "amount",
            "currency",
            "status",
            "status_display",
            "payable_at",
            "paid_at",
            "earned_at",
            "waived_at",
            "refunded_amount",
            "transaction_count",
            "created_at",
            "updated_at",
        ]

    def get_transaction_count(self, obj) -> int:
        return RentalTransaction.objects.filter(
            Q(rental_fee=obj) | Q(allocations__rental_fee=obj)
        ).distinct().count()


class RentalTransactionSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    purpose_display = serializers.CharField(source="get_purpose_display", read_only=True)
    fee_type = serializers.CharField(source="rental_fee.fee_type", read_only=True)
    fee_status = serializers.CharField(source="rental_fee.status", read_only=True)
    property_title = serializers.CharField(source="rental_fee.rental_property.title", read_only=True)
    property_slug = serializers.CharField(source="rental_fee.rental_property.slug", read_only=True)
    fee_description = serializers.CharField(source="rental_fee.description", read_only=True)

    class Meta:
        model = RentalTransaction
        fields = [
            "id",
            "reference",
            "momo_reference_id",
            "rental_fee",
            "fee_type",
            "fee_status",
            "fee_description",
            "purpose",
            "purpose_display",
            "property_title",
            "property_slug",
            "provider",
            "method",
            "amount",
            "currency",
            "phone",
            "status",
            "status_display",
            "momo_status",
            "failure_reason",
            "flagged_for_review",
            "review_reason",
            "expires_at",
            "initiated_at",
            "completed_at",
            "verified_at",
            "created_at",
            "updated_at",
        ]


class RentalAdminTransactionSerializer(RentalTransactionSerializer):
    payer_name = serializers.CharField(source="payer_customer.full_name", read_only=True)
    payer_email = serializers.EmailField(source="payer_customer.email", read_only=True)
    payer_phone = serializers.CharField(source="payer_customer.phone", read_only=True)
    request_payload = serializers.JSONField(read_only=True)
    response_payload = serializers.JSONField(read_only=True)
    raw_status_payload = serializers.JSONField(read_only=True)
    callback_payload = serializers.JSONField(read_only=True)
    logs = serializers.SerializerMethodField()

    class Meta(RentalTransactionSerializer.Meta):
        fields = RentalTransactionSerializer.Meta.fields + [
            "payer_customer",
            "payer_name",
            "payer_email",
            "payer_phone",
            "external_id",
            "momo_financial_transaction_id",
            "idempotency_key",
            "request_payload",
            "response_payload",
            "raw_status_payload",
            "callback_payload",
            "logs",
        ]

    def get_logs(self, obj):
        return [
            {
                "id": log.id,
                "level": log.level,
                "event": log.event,
                "message": log.message,
                "payload": log.payload,
                "created_at": log.created_at,
            }
            for log in obj.logs.all()[:50]
        ]


class RentalRefundSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    fee_type = serializers.CharField(source="rental_fee.fee_type", read_only=True)
    fee_type_display = serializers.CharField(source="rental_fee.get_fee_type_display", read_only=True)
    property_title = serializers.CharField(source="rental_fee.rental_property.title", read_only=True)
    property_slug = serializers.CharField(source="rental_fee.rental_property.slug", read_only=True)
    requested_by_name = serializers.CharField(source="requested_by.full_name", read_only=True)
    reviewed_by_username = serializers.CharField(source="reviewed_by.username", read_only=True)
    processed_by_username = serializers.CharField(source="processed_by.username", read_only=True)

    class Meta:
        model = RentalRefund
        fields = [
            "id",
            "reference",
            "rental_fee",
            "fee_type",
            "fee_type_display",
            "property_title",
            "property_slug",
            "rental_transaction",
            "requested_by",
            "requested_by_name",
            "reason",
            "status",
            "status_display",
            "requested_amount",
            "eligible_amount",
            "approved_amount",
            "currency",
            "policy_note",
            "reviewed_by",
            "reviewed_by_username",
            "reviewed_at",
            "decision_note",
            "processed_by",
            "processed_by_username",
            "processed_at",
            "provider_reference",
            "manual_reference",
            "created_at",
            "updated_at",
        ]


class RentalLedgerAdjustmentSerializer(serializers.ModelSerializer):
    direction_display = serializers.CharField(source="get_direction_display", read_only=True)
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    source_refund_reference = serializers.CharField(source="source_refund.reference", read_only=True)

    class Meta:
        model = RentalLedgerAdjustment
        fields = [
            "id",
            "ledger",
            "source_refund",
            "source_refund_reference",
            "direction",
            "direction_display",
            "kind",
            "kind_display",
            "amount",
            "reason",
            "reference",
            "created_by",
            "created_by_username",
            "created_at",
        ]


class LandlordSettlementSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    landlord_name = serializers.CharField(source="landlord.business_name", read_only=True)
    landlord_customer_name = serializers.CharField(source="landlord.customer.full_name", read_only=True)
    property_title = serializers.CharField(source="rental_property.title", read_only=True)
    fee_type = serializers.CharField(source="rental_fee.fee_type", read_only=True)
    ledger_application_reference = serializers.CharField(source="ledger.rental_application.reference", read_only=True)
    created_by_username = serializers.CharField(source="created_by.username", read_only=True)
    approved_by_username = serializers.CharField(source="approved_by.username", read_only=True)
    processed_by_username = serializers.CharField(source="processed_by.username", read_only=True)

    class Meta:
        model = LandlordSettlement
        fields = [
            "id",
            "reference",
            "ledger",
            "ledger_application_reference",
            "idempotency_key",
            "landlord",
            "landlord_name",
            "landlord_customer_name",
            "rental_property",
            "property_title",
            "rental_fee",
            "fee_type",
            "amount",
            "currency",
            "status",
            "status_display",
            "period_start",
            "period_end",
            "payout_phone",
            "manual_reference",
            "notes",
            "created_by",
            "created_by_username",
            "approved_by",
            "approved_by_username",
            "approved_at",
            "processed_by",
            "processed_by_username",
            "processed_at",
            "created_at",
            "updated_at",
        ]


class RentalSettlementLedgerSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    application_reference = serializers.CharField(source="rental_application.reference", read_only=True)
    viewing_reference = serializers.CharField(source="viewing_request.reference", read_only=True)
    tenant_name = serializers.CharField(source="tenant.full_name", read_only=True)
    landlord_name = serializers.CharField(source="landlord.business_name", read_only=True)
    property_title = serializers.CharField(source="rental_property.title", read_only=True)
    net_landlord_payable = serializers.SerializerMethodField()
    settled_total = serializers.SerializerMethodField()
    pending_settlements = serializers.SerializerMethodField()
    available_balance = serializers.SerializerMethodField()
    adjustment_decreases = serializers.SerializerMethodField()
    adjustment_increases = serializers.SerializerMethodField()
    adjustments = RentalLedgerAdjustmentSerializer(many=True, read_only=True)
    settlements = serializers.SerializerMethodField()
    tenant_completion_note = serializers.CharField(source="rental_application.tenant_completion_note", read_only=True)
    landlord_completion_note = serializers.CharField(source="rental_application.landlord_completion_note", read_only=True)
    pending_tenant_confirmation = serializers.SerializerMethodField()

    class Meta:
        model = RentalSettlementLedger
        fields = [
            "id",
            "rental_application",
            "application_reference",
            "viewing_request",
            "viewing_reference",
            "tenant",
            "tenant_name",
            "landlord",
            "landlord_name",
            "rental_property",
            "property_title",
            "reservation_fee_collected",
            "finder_fee_collected",
            "gross_tenant_payment",
            "roomza_finder_fee",
            "roomza_listing_fee",
            "other_initial_deductions",
            "landlord_payable",
            "net_landlord_payable",
            "adjustment_decreases",
            "adjustment_increases",
            "settled_total",
            "pending_settlements",
            "available_balance",
            "currency",
            "status",
            "status_display",
            "tenant_confirmed_at",
            "eligible_at",
            "tenant_completion_note",
            "landlord_completion_note",
            "pending_tenant_confirmation",
            "calculation_payload",
            "adjustments",
            "settlements",
            "created_at",
            "updated_at",
        ]

    def _balances(self, obj):
        from .services import ledger_balances

        return ledger_balances(obj)

    def get_net_landlord_payable(self, obj) -> str:
        return str(self._balances(obj)["net_landlord_payable"])

    def get_settled_total(self, obj) -> str:
        return str(self._balances(obj)["settled_total"])

    def get_pending_settlements(self, obj) -> str:
        return str(self._balances(obj)["pending_settlements"])

    def get_available_balance(self, obj) -> str:
        return str(self._balances(obj)["available_balance"])

    def get_adjustment_decreases(self, obj) -> str:
        return str(self._balances(obj)["adjustment_decreases"])

    def get_adjustment_increases(self, obj) -> str:
        return str(self._balances(obj)["adjustment_increases"])

    def get_pending_tenant_confirmation(self, obj) -> bool:
        return obj.rental_application.tenant_completion_confirmed_at is None and obj.rental_application.status != RentalApplication.STATUS_RENTAL_SUCCESSFUL

    def get_settlements(self, obj):
        return [
            {
                "id": item.pk,
                "reference": item.reference,
                "amount": str(item.amount),
                "currency": item.currency,
                "status": item.status,
                "status_display": item.get_status_display(),
                "manual_reference": item.manual_reference,
                "created_at": item.created_at,
                "processed_at": item.processed_at,
            }
            for item in obj.settlements.all()
        ]


class RentalPenaltyRuleSerializer(serializers.ModelSerializer):
    incident_type_display = serializers.SerializerMethodField()

    class Meta:
        model = RentalPenaltyRule
        fields = [
            "id",
            "name",
            "incident_type",
            "incident_type_display",
            "amount_type",
            "fixed_amount",
            "percentage",
            "is_active",
            "requires_contract_confirmation",
            "description",
            "created_at",
            "updated_at",
        ]

    def get_incident_type_display(self, obj) -> str:
        return dict(LandlordIncident.TYPE_CHOICES).get(obj.incident_type, obj.incident_type)


class LandlordIncidentSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    incident_type_display = serializers.CharField(source="get_incident_type_display", read_only=True)
    landlord_name = serializers.CharField(source="landlord.business_name", read_only=True)
    landlord_customer_name = serializers.CharField(source="landlord.customer.full_name", read_only=True)
    property_title = serializers.CharField(source="rental_property.title", read_only=True)
    viewing_reference = serializers.CharField(source="viewing_request.reference", read_only=True)
    rule_name = serializers.CharField(source="penalty_rule.name", read_only=True)
    resolved_by_username = serializers.CharField(source="resolved_by.username", read_only=True)

    class Meta:
        model = LandlordIncident
        fields = [
            "id",
            "landlord",
            "landlord_name",
            "landlord_customer_name",
            "rental_property",
            "property_title",
            "viewing_request",
            "viewing_reference",
            "incident_type",
            "incident_type_display",
            "description",
            "status",
            "status_display",
            "penalty_rule",
            "rule_name",
            "penalty_amount",
            "penalty_currency",
            "penalty_note",
            "reported_by",
            "resolved_by",
            "resolved_by_username",
            "resolved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class RentalDisputeSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    category_display = serializers.CharField(source="get_category_display", read_only=True)
    raised_by_name = serializers.CharField(source="raised_by.full_name", read_only=True)
    landlord_name = serializers.CharField(source="landlord.business_name", read_only=True)
    property_title = serializers.CharField(source="rental_property.title", read_only=True)
    property_slug = serializers.CharField(source="rental_property.slug", read_only=True)
    viewing_reference = serializers.CharField(source="viewing_request.reference", read_only=True)
    application_reference = serializers.CharField(source="rental_application.reference", read_only=True)
    refund_reference = serializers.CharField(source="refund.reference", read_only=True)
    incident_summary = serializers.SerializerMethodField()
    resolved_by_username = serializers.CharField(source="resolved_by.username", read_only=True)

    class Meta:
        model = RentalDispute
        fields = [
            "id",
            "reference",
            "raised_by",
            "raised_by_name",
            "raised_by_role",
            "landlord",
            "landlord_name",
            "rental_property",
            "property_title",
            "property_slug",
            "viewing_request",
            "viewing_reference",
            "rental_application",
            "application_reference",
            "category",
            "category_display",
            "description",
            "status",
            "status_display",
            "resolution_note",
            "resolved_by",
            "resolved_by_username",
            "resolved_at",
            "refund",
            "refund_reference",
            "incident",
            "incident_summary",
            "created_at",
            "updated_at",
        ]

    def get_incident_summary(self, obj):
        if not obj.incident_id:
            return None
        return {
            "id": obj.incident.id,
            "incident_type": obj.incident.incident_type,
            "status": obj.incident.status,
            "penalty_amount": str(obj.incident.penalty_amount),
        }


class RentalApplicationSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    property_title = serializers.CharField(source="rental_property.title", read_only=True)
    property_slug = serializers.CharField(source="rental_property.slug", read_only=True)
    tenant_name = serializers.CharField(source="tenant.full_name", read_only=True)
    tenant_email = serializers.EmailField(source="tenant.email", read_only=True)
    tenant_phone = serializers.CharField(source="tenant.phone", read_only=True)
    viewing_reference = serializers.CharField(source="viewing_request.reference", read_only=True)
    landlord_id = serializers.IntegerField(source="rental_property.landlord_id", read_only=True)
    landlord_name = serializers.CharField(source="rental_property.landlord.business_name", read_only=True)
    fees = serializers.SerializerMethodField()
    settlement = serializers.SerializerMethodField()
    contact_unlocked = serializers.SerializerMethodField()
    landlord_contact = serializers.SerializerMethodField()

    class Meta:
        model = RentalApplication
        fields = [
            "id",
            "reference",
            "viewing_request",
            "viewing_reference",
            "rental_property",
            "property_title",
            "property_slug",
            "landlord_id",
            "landlord_name",
            "tenant",
            "tenant_name",
            "tenant_email",
            "tenant_phone",
            "status",
            "status_display",
            "message",
            "move_in_date",
            "tenant_interested_at",
            "landlord_completion_confirmed_at",
            "tenant_completion_confirmed_at",
            "landlord_completion_note",
            "tenant_completion_note",
            "completed_at",
            "cancelled_at",
            "disputed_at",
            "finder_fee_due",
            "fees",
            "settlement",
            "contact_unlocked",
            "landlord_contact",
            "created_at",
            "updated_at",
        ]

    def get_fees(self, obj):
        reservation, finder = contacts.viewing_fee_records(obj.viewing_request)
        return [
            {
                "id": fee.id,
                "fee_type": fee.fee_type,
                "fee_type_display": fee.get_fee_type_display(),
                "amount": str(fee.amount),
                "currency": fee.currency,
                "status": fee.status,
                "status_display": fee.get_status_display(),
                "payable_by": fee.payable_by,
                "description": fee.description,
                "fee_rule": fee.fee_rule_id,
            }
            for fee in (reservation, finder)
            if fee is not None
        ]

    def get_settlement(self, obj):
        ledger = (
            RentalSettlementLedger.objects.select_related(
                "rental_application", "landlord", "rental_property"
            )
            .prefetch_related("adjustments", "settlements")
            .filter(rental_application=obj)
            .first()
        )
        if not ledger:
            return None
        from .services import ledger_balances

        balances = ledger_balances(ledger)
        return {
            "id": ledger.pk,
            "status": ledger.status,
            "status_display": ledger.get_status_display(),
            "tenant_confirmed_at": ledger.tenant_confirmed_at,
            "eligible_at": ledger.eligible_at,
            "gross_tenant_payment": str(ledger.gross_tenant_payment),
            "reservation_fee_collected": str(ledger.reservation_fee_collected),
            "finder_fee_collected": str(ledger.finder_fee_collected),
            "roomza_finder_fee": str(ledger.roomza_finder_fee),
            "roomza_listing_fee": str(ledger.roomza_listing_fee),
            "landlord_payable": str(ledger.landlord_payable),
            "net_landlord_payable": str(balances["net_landlord_payable"]),
            "settled_total": str(balances["settled_total"]),
            "pending_settlements": str(balances["pending_settlements"]),
            "available_balance": str(balances["available_balance"]),
            "adjustment_decreases": str(balances["adjustment_decreases"]),
            "adjustment_increases": str(balances["adjustment_increases"]),
            "currency": ledger.currency,
            "pending_tenant_confirmation": obj.tenant_completion_confirmed_at is None,
        }

    def get_contact_unlocked(self, obj):
        viewing = getattr(obj, "viewing_request", None)
        return bool(viewing and contacts.viewing_payment_complete(viewing))

    def get_landlord_contact(self, obj):
        if not self.context.get("include_landlord_contact"):
            return None
        viewing = getattr(obj, "viewing_request", None)
        return contacts.landlord_contact_for_viewing(viewing) if viewing else None


class RentalViewingRequestSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    property = RentalPropertyPublicSerializer(source="rental_property", read_only=True)
    reservation_fee_id = serializers.IntegerField(source="reservation_fee.id", read_only=True)
    fee_rule = serializers.IntegerField(source="reservation_fee.fee_rule_id", read_only=True)
    fee_refundable = serializers.SerializerMethodField()
    fee_refund_policy = serializers.SerializerMethodField()
    fee_refund_percentage = serializers.SerializerMethodField()
    fee_refund_window_hours = serializers.SerializerMethodField()
    appointment = ViewingAppointmentSerializer(read_only=True)
    application_reference = serializers.SerializerMethodField()
    application_status = serializers.SerializerMethodField()
    latest_payment = serializers.SerializerMethodField()
    finder_fee_id = serializers.SerializerMethodField()
    finder_fee_amount = serializers.SerializerMethodField()
    finder_fee_currency = serializers.SerializerMethodField()
    finder_fee_status = serializers.SerializerMethodField()
    finder_fee_description = serializers.SerializerMethodField()
    finder_fee_refundable = serializers.SerializerMethodField()
    finder_fee_refund_policy = serializers.SerializerMethodField()
    finder_fee_refund_percentage = serializers.SerializerMethodField()
    finder_fee_refund_window_hours = serializers.SerializerMethodField()
    tenant_payment_total_amount = serializers.SerializerMethodField()
    tenant_payment_due_amount = serializers.SerializerMethodField()
    tenant_payment_paid_amount = serializers.SerializerMethodField()
    tenant_payment_status = serializers.SerializerMethodField()
    contact_unlocked = serializers.SerializerMethodField()
    landlord_contact = serializers.SerializerMethodField()

    class Meta:
        model = ViewingRequest
        fields = [
            "id",
            "reference",
            "property",
            "rental_property",
            "preferred_datetime",
            "status",
            "status_display",
            "landlord_response_deadline",
            "landlord_notified_at",
            "landlord_responded_at",
            "landlord_response",
            "landlord_response_channel",
            "landlord_notification_error",
            "reservation_fee_id",
            "fee_rule",
            "reservation_fee_amount",
            "reservation_fee_currency",
            "reservation_fee_status",
            "reservation_fee_description",
            "fee_refundable",
            "fee_refund_policy",
            "fee_refund_percentage",
            "fee_refund_window_hours",
            "finder_fee_id",
            "finder_fee_amount",
            "finder_fee_currency",
            "finder_fee_status",
            "finder_fee_description",
            "finder_fee_refundable",
            "finder_fee_refund_policy",
            "finder_fee_refund_percentage",
            "finder_fee_refund_window_hours",
            "tenant_payment_total_amount",
            "tenant_payment_due_amount",
            "tenant_payment_paid_amount",
            "tenant_payment_status",
            "contact_unlocked",
            "landlord_contact",
            "payment_expires_at",
            "expired_at",
            "cancelled_at",
            "cancel_reason",
            "completed_at",
            "tenant_feedback",
            "tenant_feedback_note",
            "tenant_feedback_at",
            "appointment",
            "application_reference",
            "application_status",
            "latest_payment",
            "created_at",
            "updated_at",
        ]

    def _fees(self, obj):
        return contacts.viewing_fee_records(obj)

    def _finder(self, obj):
        return self._fees(obj)[1]

    def get_fee_refundable(self, obj):
        reservation = self._fees(obj)[0]
        return reservation.fee_rule.refundable if reservation and reservation.fee_rule_id else None

    def get_fee_refund_policy(self, obj):
        reservation = self._fees(obj)[0]
        if reservation and reservation.fee_rule_id:
            return reservation.fee_rule.refund_policy_note
        return ""

    def get_fee_refund_percentage(self, obj):
        reservation = self._fees(obj)[0]
        return str(reservation.fee_rule.refund_percentage) if reservation and reservation.fee_rule_id else None

    def get_fee_refund_window_hours(self, obj):
        reservation = self._fees(obj)[0]
        return reservation.fee_rule.refund_window_hours if reservation and reservation.fee_rule_id else None

    def get_finder_fee_id(self, obj):
        finder = self._finder(obj)
        return finder.pk if finder else None

    def get_finder_fee_amount(self, obj):
        finder = self._finder(obj)
        return str(finder.amount) if finder else "0.00"

    def get_finder_fee_currency(self, obj):
        finder = self._finder(obj)
        return finder.currency if finder else obj.reservation_fee_currency

    def get_finder_fee_status(self, obj):
        finder = self._finder(obj)
        return finder.status if finder else ""

    def get_finder_fee_description(self, obj):
        finder = self._finder(obj)
        return finder.description if finder else ""

    def get_finder_fee_refundable(self, obj):
        finder = self._finder(obj)
        return finder.fee_rule.refundable if finder and finder.fee_rule_id else None

    def get_finder_fee_refund_policy(self, obj):
        finder = self._finder(obj)
        return finder.fee_rule.refund_policy_note if finder and finder.fee_rule_id else ""

    def get_finder_fee_refund_percentage(self, obj):
        finder = self._finder(obj)
        return str(finder.fee_rule.refund_percentage) if finder and finder.fee_rule_id else None

    def get_finder_fee_refund_window_hours(self, obj):
        finder = self._finder(obj)
        return finder.fee_rule.refund_window_hours if finder and finder.fee_rule_id else None

    def _fee_totals(self, obj):
        reservation, finder = self._fees(obj)
        fees = [item for item in (reservation, finder) if item is not None]
        total = sum((item.amount for item in fees), Decimal("0.00"))
        due = sum((item.amount for item in fees if item.status == RentalFee.STATUS_PAYABLE), Decimal("0.00"))
        paid = sum((item.amount for item in fees if item.status == RentalFee.STATUS_PAID), Decimal("0.00"))
        waived = all(item.status == RentalFee.STATUS_WAIVED or item.amount <= 0 for item in fees) if fees else False
        return reservation, finder, fees, total, due, paid, waived

    def get_tenant_payment_total_amount(self, obj) -> str:
        return str(self._fee_totals(obj)[3])

    def get_tenant_payment_due_amount(self, obj) -> str:
        return str(self._fee_totals(obj)[4])

    def get_tenant_payment_paid_amount(self, obj) -> str:
        return str(self._fee_totals(obj)[5])

    def get_tenant_payment_status(self, obj) -> str:
        reservation, finder, fees, total, due, paid, waived = self._fee_totals(obj)
        if waived:
            return "WAIVED"
        refunds = RentalRefund.objects.filter(rental_fee__in=fees)
        if refunds.filter(
            status__in=[
                RentalRefund.STATUS_REQUESTED,
                RentalRefund.STATUS_UNDER_REVIEW,
                RentalRefund.STATUS_APPROVED,
            ]
        ).exists():
            return "REFUND_PENDING"
        if refunds.filter(status=RentalRefund.STATUS_PROCESSED).exists():
            return "REFUNDED"
        tx = (
            RentalTransaction.objects.filter(
                Q(rental_fee__viewing_request=obj) | Q(allocations__rental_fee__viewing_request=obj)
            )
            .distinct()
            .order_by("-created_at")
            .first()
        )
        if tx and tx.status in (RentalTransaction.STATUS_INITIATED, RentalTransaction.STATUS_PENDING):
            return "PENDING"
        if tx and tx.status == RentalTransaction.STATUS_REQUIRES_REVIEW:
            return "REQUIRES_REVIEW"
        if contacts.viewing_payment_complete(obj):
            return "PAID"
        if paid > 0 and due > 0:
            return "PARTIALLY_PAID"
        if tx and tx.status == RentalTransaction.STATUS_FAILED:
            return "FAILED"
        if tx and tx.status == RentalTransaction.STATUS_EXPIRED:
            return "EXPIRED"
        if due > 0:
            return "UNPAID"
        if paid > 0:
            return "PAID"
        return "QUOTED"

    def get_contact_unlocked(self, obj) -> bool:
        return contacts.viewing_payment_complete(obj)

    def get_landlord_contact(self, obj):
        if not self.context.get("include_landlord_contact"):
            return None
        return contacts.landlord_contact_for_viewing(obj)

    def get_application_reference(self, obj):
        app = getattr(obj, "application", None)
        return app.reference if app else ""

    def get_application_status(self, obj):
        app = getattr(obj, "application", None)
        return app.status if app else ""

    def get_latest_payment(self, obj):
        tx = (
            RentalTransaction.objects.filter(
                Q(rental_fee__viewing_request=obj) | Q(allocations__rental_fee__viewing_request=obj)
            )
            .distinct()
            .order_by("-created_at")
            .first()
        )
        return RentalTransactionSerializer(tx, context=self.context).data if tx else None


class RentalAdminPropertyWriteSerializer(RentalPropertyWriteSerializer):
    availability_status = serializers.ChoiceField(
        choices=[choice[0] for choice in RentalProperty.AVAILABILITY_CHOICES], required=False
    )
    featured = serializers.BooleanField(required=False)

    class Meta(RentalPropertyWriteSerializer.Meta):
        fields = RentalPropertyWriteSerializer.Meta.fields + ["availability_status", "featured"]


class RentalLandlordViewingRequestSerializer(RentalViewingRequestSerializer):
    tenant_name = serializers.CharField(source="tenant.full_name", read_only=True)
    property_title = serializers.CharField(source="rental_property.title", read_only=True)
    property_slug = serializers.CharField(source="rental_property.slug", read_only=True)
    landlord_id = serializers.IntegerField(source="rental_property.landlord_id", read_only=True)
    landlord_name = serializers.CharField(source="rental_property.landlord.business_name", read_only=True)

    class Meta(RentalViewingRequestSerializer.Meta):
        fields = RentalViewingRequestSerializer.Meta.fields + [
            "tenant_name",
            "property_title",
            "property_slug",
            "landlord_id",
            "landlord_name",
        ]

    def get_latest_payment(self, obj):
        data = super().get_latest_payment(obj)
        if isinstance(data, dict):
            data = dict(data)
            data.pop("phone", None)
        return data

    def get_landlord_contact(self, obj):
        return None


class RentalAdminViewingRequestSerializer(RentalLandlordViewingRequestSerializer):
    tenant_email = serializers.EmailField(source="tenant.email", read_only=True)
    tenant_phone = serializers.CharField(source="tenant.phone", read_only=True)
    landlord_customer_name = serializers.CharField(source="rental_property.landlord.customer.full_name", read_only=True)
    landlord_contact_phone = serializers.CharField(source="rental_property.landlord.contact_phone", read_only=True)

    class Meta(RentalLandlordViewingRequestSerializer.Meta):
        fields = RentalLandlordViewingRequestSerializer.Meta.fields + [
            "tenant_email",
            "tenant_phone",
            "landlord_customer_name",
            "landlord_contact_phone",
        ]


class ViewingRequestCreateSerializer(serializers.Serializer):
    preferred_datetime = serializers.DateTimeField(required=False)
    preferred_date = serializers.DateField(required=False)
    preferred_time = serializers.TimeField(required=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    def validate(self, attrs):
        if attrs.get("preferred_datetime"):
            return attrs
        date_value = attrs.get("preferred_date")
        time_value = attrs.get("preferred_time")
        if not date_value or not time_value:
            raise serializers.ValidationError("Provide preferred_datetime or both preferred_date and preferred_time.")
        from datetime import datetime
        from django.utils import timezone as dj_timezone

        naive = datetime.combine(date_value, time_value)
        attrs["preferred_datetime"] = dj_timezone.make_aware(naive, dj_timezone.get_current_timezone())
        return attrs


class RentalPaymentInitiateSerializer(serializers.Serializer):
    fee_id = serializers.IntegerField()
    phone = serializers.CharField(max_length=40)
    idempotency_key = serializers.CharField(max_length=120, required=False, allow_blank=True)


class RentalRefundRequestSerializer(serializers.Serializer):
    fee_id = serializers.IntegerField()
    reason = serializers.CharField(max_length=4000)


class RentalApplicationCreateSerializer(serializers.Serializer):
    viewing_reference = serializers.CharField(max_length=40)
    message = serializers.CharField(required=False, allow_blank=True, max_length=4000, default="")
    move_in_date = serializers.DateField(required=False, allow_null=True)


class RentalFeedbackSerializer(serializers.Serializer):
    feedback = serializers.ChoiceField(choices=["INTERESTED", "NOT_INTERESTED", "MORE_INFO"])
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class RentalDisputeCreateSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=[choice[0] for choice in RentalDispute.CATEGORY_CHOICES], default=RentalDispute.CATEGORY_OTHER)
    description = serializers.CharField(max_length=4000)
    rental_property_id = serializers.IntegerField(required=False)
    viewing_request_id = serializers.IntegerField(required=False)
    rental_application_id = serializers.IntegerField(required=False)

    def validate(self, attrs):
        if not any(attrs.get(key) for key in ("rental_property_id", "viewing_request_id", "rental_application_id")):
            raise serializers.ValidationError("Provide a property, viewing request or rental application for the dispute.")
        return attrs


class LandlordSettlementCreateSerializer(serializers.Serializer):
    ledger_id = serializers.IntegerField(required=False, allow_null=True)
    landlord_id = serializers.IntegerField(required=False, allow_null=True)
    rental_property_id = serializers.IntegerField(required=False, allow_null=True)
    rental_fee_id = serializers.IntegerField(required=False, allow_null=True)
    idempotency_key = serializers.CharField(max_length=120, required=False, allow_blank=True)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField(max_length=8, required=False, default="SZL")
    period_start = serializers.DateField(required=False, allow_null=True)
    period_end = serializers.DateField(required=False, allow_null=True)
    payout_phone = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000, default="")

    def validate(self, attrs):
        if not attrs.get("ledger_id") and not attrs.get("landlord_id"):
            raise serializers.ValidationError("Provide ledger_id or landlord_id for the settlement ledger lookup.")
        return attrs


class RentalLedgerAdjustmentCreateSerializer(serializers.Serializer):
    direction = serializers.ChoiceField(choices=[choice[0] for choice in RentalLedgerAdjustment.DIRECTION_CHOICES])
    kind = serializers.ChoiceField(
        choices=[choice[0] for choice in RentalLedgerAdjustment.KIND_CHOICES],
        default=RentalLedgerAdjustment.KIND_OTHER,
    )
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    reason = serializers.CharField(max_length=4000)
    reference = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")


class RentalPropertyImageUrlMixin:
    pass
