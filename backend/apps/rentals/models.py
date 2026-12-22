"""Long-term rental marketplace domain models.

This domain is intentionally separate from short-stay ``Booking`` and
``PaymentTransaction`` records.  Customers and authentication are shared.
"""

from __future__ import annotations

import secrets
import string
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from apps.bookings.models import Customer
from apps.core.storage import private_storage
from apps.locations.models import Location


def _reference(prefix: str, length: int = 6) -> str:
    alphabet = string.ascii_uppercase + string.digits
    code = "".join(secrets.choice(alphabet) for _ in range(length))
    return f"{prefix}-{code}"


class LandlordProfile(models.Model):
    STATUS_PENDING = "PENDING"
    STATUS_VERIFIED = "VERIFIED"
    STATUS_SUSPENDED = "SUSPENDED"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending verification"),
        (STATUS_VERIFIED, "Verified landlord"),
        (STATUS_SUSPENDED, "Suspended"),
    ]
    CONTACT_WHATSAPP = "WHATSAPP"
    CONTACT_PHONE = "PHONE"
    CONTACT_EMAIL = "EMAIL"
    CONTACT_CHOICES = [
        (CONTACT_WHATSAPP, "WhatsApp"),
        (CONTACT_PHONE, "Phone"),
        (CONTACT_EMAIL, "Email"),
    ]

    customer = models.OneToOneField(Customer, on_delete=models.PROTECT, related_name="landlord_profile")
    business_name = models.CharField(max_length=160, blank=True)
    contact_phone = models.CharField(max_length=40, blank=True)
    preferred_contact = models.CharField(max_length=12, choices=CONTACT_CHOICES, default=CONTACT_WHATSAPP)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    terms_version = models.CharField(max_length=32, blank=True)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    verification_note = models.TextField(blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_rental_landlords",
    )
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspended_reason = models.TextField(blank=True)
    reinstated_at = models.DateTimeField(null=True, blank=True)
    total_viewing_requests = models.PositiveIntegerField(default=0)
    responded_viewing_requests = models.PositiveIntegerField(default=0)
    missed_viewing_responses = models.PositiveIntegerField(default=0)
    successful_rentals = models.PositiveIntegerField(default=0)
    reliability_score = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("100.00"))
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
        ]

    @property
    def is_suspended(self) -> bool:
        return self.status == self.STATUS_SUSPENDED

    @property
    def is_verified(self) -> bool:
        return self.status == self.STATUS_VERIFIED

    @property
    def response_rate(self) -> Decimal:
        if not self.total_viewing_requests:
            return Decimal("100.00")
        return (Decimal(self.responded_viewing_requests) / Decimal(self.total_viewing_requests) * Decimal("100")).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.business_name or self.customer.full_name} ({self.status})"


class RentalProperty(models.Model):
    PROPERTY_TYPE_CHOICES = [
        ("HOUSE", "House"),
        ("APARTMENT", "Apartment"),
        ("TOWNHOUSE", "Townhouse"),
        ("ROOM", "Room"),
        ("COTTAGE", "Cottage"),
        ("OTHER", "Other"),
    ]
    FURNISHED_CHOICES = [
        ("FURNISHED", "Furnished"),
        ("SEMI_FURNISHED", "Semi-furnished"),
        ("UNFURNISHED", "Unfurnished"),
    ]
    MODERATION_CHOICES = [
        ("DRAFT", "Draft"),
        ("PENDING", "Pending moderation"),
        ("APPROVED", "Approved"),
        ("REJECTED", "Rejected"),
        ("ARCHIVED", "Archived"),
    ]
    AVAILABILITY_CHOICES = [
        ("AVAILABLE", "Available"),
        ("RESERVED", "Reserved for viewing"),
        ("RENTED", "Rented"),
        ("UNAVAILABLE", "Unavailable"),
    ]

    landlord = models.ForeignKey(LandlordProfile, on_delete=models.PROTECT, related_name="properties")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="rental_properties")
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=210, unique=True, blank=True)
    description = models.TextField()
    town = models.CharField(max_length=120, blank=True)
    neighbourhood = models.CharField(max_length=160, blank=True)
    address_hint = models.CharField(max_length=240, blank=True)
    property_type = models.CharField(max_length=20, choices=PROPERTY_TYPE_CHOICES, default="HOUSE")
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("1.00"))])
    currency = models.CharField(max_length=8, default="SZL")
    bedrooms = models.PositiveSmallIntegerField(default=1)
    bathrooms = models.DecimalField(
        max_digits=3,
        decimal_places=1,
        default=Decimal("1.0"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("30"))],
    )
    furnished = models.CharField(max_length=20, choices=FURNISHED_CHOICES, default="UNFURNISHED")
    amenities = models.JSONField(default=list, blank=True)
    landlord_contact_phone = models.CharField(max_length=40, blank=True)
    landlord_contact_whatsapp = models.CharField(max_length=40, blank=True)
    ownership_authorization = models.TextField(blank=True)
    ownership_document = models.FileField(
        upload_to="rental/ownership/",
        storage=private_storage,
        blank=True,
    )
    featured = models.BooleanField(default=False)
    moderation_status = models.CharField(max_length=16, choices=MODERATION_CHOICES, default="DRAFT", db_index=True)
    availability_status = models.CharField(max_length=16, choices=AVAILABILITY_CHOICES, default="AVAILABLE", db_index=True)
    rejection_reason = models.TextField(blank=True)
    evidence_requested_at = models.DateTimeField(null=True, blank=True)
    evidence_request_note = models.TextField(blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_rental_properties",
    )
    archived_at = models.DateTimeField(null=True, blank=True)
    view_count = models.PositiveIntegerField(default=0)
    viewing_request_count = models.PositiveIntegerField(default=0)
    successful_rental_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-featured", "-created_at", "title"]
        indexes = [
            models.Index(fields=["moderation_status", "availability_status", "location"]),
            models.Index(fields=["landlord", "moderation_status"]),
            models.Index(fields=["location", "monthly_rent"]),
        ]
        constraints = [
            models.CheckConstraint(check=Q(monthly_rent__gt=0), name="rental_property_monthly_rent_positive"),
            models.CheckConstraint(check=Q(bathrooms__gte=0), name="rental_property_bathrooms_non_negative"),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title) or "rental-property"
            slug = base[:190]
            counter = 1
            while RentalProperty.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base[:180]}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def is_published(self) -> bool:
        return self.moderation_status == "APPROVED" and self.archived_at is None

    @property
    def is_public(self) -> bool:
        return self.is_published and self.availability_status in ("AVAILABLE", "RESERVED")

    def __str__(self):
        return f"{self.title} — {self.location.name} ({self.moderation_status}/{self.availability_status})"


class RentalPropertyPhoto(models.Model):
    property = models.ForeignKey(RentalProperty, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="rental/photos/%Y/%m/", storage=private_storage, blank=True)
    external_url = models.CharField(max_length=500, blank=True)
    caption = models.CharField(max_length=200, blank=True)
    is_primary = models.BooleanField(default=False)
    sort_order = models.PositiveSmallIntegerField(default=0)
    content_type = models.CharField(max_length=80, blank=True)
    file_size = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_primary", "sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["property"],
                condition=Q(is_primary=True),
                name="uniq_primary_photo_per_rental_property",
            )
        ]

    def has_image(self) -> bool:
        return bool(self.image)

    def __str__(self):
        return f"Photo for {self.property.title}"


class RentalFeeRule(models.Model):
    FEE_VIEWING_RESERVATION = "VIEWING_RESERVATION"
    FEE_TENANT_FINDER = "TENANT_FINDER"
    FEE_LANDLORD_LISTING = "LANDLORD_LISTING"
    FEE_TYPE_CHOICES = [
        (FEE_VIEWING_RESERVATION, "Tenant viewing reservation fee"),
        (FEE_TENANT_FINDER, "Tenant finder's fee"),
        (FEE_LANDLORD_LISTING, "Landlord listing fee"),
    ]
    AMOUNT_FIXED = "FIXED"
    AMOUNT_PERCENTAGE = "PERCENTAGE"
    AMOUNT_TYPE_CHOICES = [
        (AMOUNT_FIXED, "Fixed amount"),
        (AMOUNT_PERCENTAGE, "Percentage of monthly rent"),
    ]
    BASIS_MONTHLY_RENT = "MONTHLY_RENT"
    BASIS_CHOICES = [(BASIS_MONTHLY_RENT, "Monthly rent")]

    name = models.CharField(max_length=160)
    fee_type = models.CharField(max_length=24, choices=FEE_TYPE_CHOICES, db_index=True)
    property = models.ForeignKey(
        RentalProperty,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="fee_rules",
    )
    landlord = models.ForeignKey(
        LandlordProfile,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="fee_rules",
    )
    amount_type = models.CharField(max_length=16, choices=AMOUNT_TYPE_CHOICES, default=AMOUNT_FIXED)
    fixed_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )
    basis = models.CharField(max_length=20, choices=BASIS_CHOICES, default=BASIS_MONTHLY_RENT)
    currency = models.CharField(max_length=8, default="SZL")
    is_active = models.BooleanField(default=True, db_index=True)
    priority = models.SmallIntegerField(default=0)
    refundable = models.BooleanField(default=False)
    refund_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )
    refund_window_hours = models.PositiveIntegerField(default=0)
    refund_policy_note = models.TextField(blank=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["fee_type", "-priority", "id"]
        indexes = [
            models.Index(fields=["fee_type", "is_active", "priority"]),
        ]
        constraints = [
            models.CheckConstraint(check=Q(fixed_amount__gte=0), name="rental_fee_rule_fixed_non_negative"),
            models.CheckConstraint(check=Q(percentage__gte=0, percentage__lte=100), name="rental_fee_rule_percentage_range"),
        ]

    def __str__(self):
        scope = self.property.title if self.property_id else (self.landlord.business_name or f"landlord #{self.landlord_id}" if self.landlord_id else "global")
        return f"{self.name} [{self.fee_type}] ({scope})"


class ViewingRequest(models.Model):
    STATUS_AWAITING_LANDLORD = "AWAITING_LANDLORD_CONFIRMATION"
    STATUS_LANDLORD_CONFIRMED = "LANDLORD_CONFIRMED_AWAITING_PAYMENT"
    STATUS_LANDLORD_DECLINED = "LANDLORD_DECLINED"
    STATUS_LANDLORD_CONTACT_REQUESTED = "LANDLORD_CONTACT_REQUESTED"
    STATUS_EXPIRED = "EXPIRED_NO_RESPONSE"
    STATUS_VIEWING_RESERVED = "VIEWING_RESERVED"
    STATUS_VIEWING_COMPLETED = "VIEWING_COMPLETED"
    STATUS_TENANT_INTERESTED = "TENANT_INTERESTED"
    STATUS_TENANT_NOT_INTERESTED = "TENANT_NOT_INTERESTED"
    STATUS_APPLICATION_SUBMITTED = "RENTAL_APPLICATION_SUBMITTED"
    STATUS_AGREEMENT_PENDING = "RENTAL_AGREEMENT_PENDING"
    STATUS_RENTAL_SUCCESSFUL = "RENTAL_SUCCESSFUL"
    STATUS_RENTAL_CANCELLED = "RENTAL_CANCELLED"
    STATUS_DISPUTED = "DISPUTED"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_CHOICES = [
        (STATUS_AWAITING_LANDLORD, "Awaiting landlord confirmation"),
        (STATUS_LANDLORD_CONFIRMED, "Landlord confirmed — awaiting payment"),
        (STATUS_LANDLORD_DECLINED, "Landlord declined"),
        (STATUS_LANDLORD_CONTACT_REQUESTED, "Landlord requested contact"),
        (STATUS_EXPIRED, "Expired — no landlord response"),
        (STATUS_VIEWING_RESERVED, "Viewing reserved"),
        (STATUS_VIEWING_COMPLETED, "Viewing completed"),
        (STATUS_TENANT_INTERESTED, "Tenant interested"),
        (STATUS_TENANT_NOT_INTERESTED, "Tenant not interested"),
        (STATUS_APPLICATION_SUBMITTED, "Rental application submitted"),
        (STATUS_AGREEMENT_PENDING, "Rental agreement pending"),
        (STATUS_RENTAL_SUCCESSFUL, "Rental successful"),
        (STATUS_RENTAL_CANCELLED, "Rental cancelled"),
        (STATUS_DISPUTED, "Disputed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]
    RESPONSE_AVAILABLE = "AVAILABLE"
    RESPONSE_UNAVAILABLE = "UNAVAILABLE"
    RESPONSE_CONTACT_ME = "CONTACT_ME"
    RESPONSE_CHOICES = [
        (RESPONSE_AVAILABLE, "Yes, available"),
        (RESPONSE_UNAVAILABLE, "No, already rented / unavailable"),
        (RESPONSE_CONTACT_ME, "Contact me"),
    ]
    ACTIVE_LOCK_STATUSES = (STATUS_AWAITING_LANDLORD, STATUS_LANDLORD_CONFIRMED)
    FINAL_STATUSES = (
        STATUS_LANDLORD_DECLINED,
        STATUS_LANDLORD_CONTACT_REQUESTED,
        STATUS_EXPIRED,
        STATUS_TENANT_NOT_INTERESTED,
        STATUS_RENTAL_SUCCESSFUL,
        STATUS_RENTAL_CANCELLED,
        STATUS_CANCELLED,
    )

    reference = models.CharField(max_length=24, unique=True, editable=False)
    rental_property = models.ForeignKey(RentalProperty, on_delete=models.PROTECT, related_name="viewing_requests")
    tenant = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="rental_viewing_requests")
    preferred_datetime = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=40, choices=STATUS_CHOICES, default=STATUS_AWAITING_LANDLORD, db_index=True)
    landlord_response_deadline = models.DateTimeField(db_index=True)
    landlord_notified_at = models.DateTimeField(null=True, blank=True)
    landlord_responded_at = models.DateTimeField(null=True, blank=True)
    landlord_response = models.CharField(max_length=16, choices=RESPONSE_CHOICES, blank=True)
    landlord_response_channel = models.CharField(max_length=20, blank=True)
    landlord_response_note = models.TextField(blank=True)
    landlord_notification_error = models.TextField(blank=True)
    reservation_fee = models.ForeignKey(
        "RentalFee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="viewing_request_records",
    )
    reservation_fee_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    reservation_fee_currency = models.CharField(max_length=8, default="SZL")
    reservation_fee_status = models.CharField(max_length=16, default="QUOTED")
    reservation_fee_description = models.TextField(blank=True)
    payment_expires_at = models.DateTimeField(null=True, blank=True)
    expired_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True)
    contact_revealed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    tenant_feedback = models.CharField(max_length=16, blank=True)
    tenant_feedback_note = models.TextField(blank=True)
    tenant_feedback_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "landlord_response_deadline"]),
            models.Index(fields=["tenant", "created_at"]),
            models.Index(fields=["rental_property", "status"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["rental_property", "tenant"],
                condition=Q(status__in=["AWAITING_LANDLORD_CONFIRMATION", "LANDLORD_CONFIRMED_AWAITING_PAYMENT"]),
                name="uniq_active_viewing_request_per_tenant_property",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            ref = _reference("RMZV")
            while ViewingRequest.objects.filter(reference=ref).exists():
                ref = _reference("RMZV")
            self.reference = ref
        super().save(*args, **kwargs)

    @property
    def is_response_overdue(self) -> bool:
        return self.status == self.STATUS_AWAITING_LANDLORD and self.landlord_response_deadline < timezone.now()

    def __str__(self):
        return f"{self.reference} — {self.rental_property.title} ({self.status})"


class ViewingAppointment(models.Model):
    STATUS_SCHEDULED = "SCHEDULED"
    STATUS_COMPLETED = "COMPLETED"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_NO_SHOW = "NO_SHOW"
    STATUS_CHOICES = [
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_NO_SHOW, "No show"),
    ]

    viewing_request = models.OneToOneField(ViewingRequest, on_delete=models.CASCADE, related_name="appointment")
    scheduled_for = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_SCHEDULED, db_index=True)
    confirmed_at = models.DateTimeField(default=timezone.now)
    landlord_notified_at = models.DateTimeField(null=True, blank=True)
    tenant_notified_at = models.DateTimeField(null=True, blank=True)
    reminder_due_at = models.DateTimeField(null=True, blank=True, db_index=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    tenant_reminder_sent_at = models.DateTimeField(null=True, blank=True)
    landlord_reminder_sent_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["scheduled_for"]

    def __str__(self):
        return f"Appointment {self.viewing_request.reference} — {self.scheduled_for:%Y-%m-%d %H:%M} ({self.status})"


class RentalApplication(models.Model):
    STATUS_APPLICATION_SUBMITTED = "APPLICATION_SUBMITTED"
    STATUS_AGREEMENT_PENDING = "AGREEMENT_PENDING"
    STATUS_RENTAL_SUCCESSFUL = "RENTAL_SUCCESSFUL"
    STATUS_RENTAL_CANCELLED = "RENTAL_CANCELLED"
    STATUS_DISPUTED = "DISPUTED"
    STATUS_CHOICES = [
        (STATUS_APPLICATION_SUBMITTED, "Application submitted"),
        (STATUS_AGREEMENT_PENDING, "Agreement pending"),
        (STATUS_RENTAL_SUCCESSFUL, "Rental successful"),
        (STATUS_RENTAL_CANCELLED, "Rental cancelled"),
        (STATUS_DISPUTED, "Disputed"),
    ]

    reference = models.CharField(max_length=24, unique=True, editable=False, blank=True)
    viewing_request = models.OneToOneField(ViewingRequest, on_delete=models.PROTECT, related_name="application")
    rental_property = models.ForeignKey(RentalProperty, on_delete=models.PROTECT, related_name="applications")
    tenant = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="rental_applications")
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_APPLICATION_SUBMITTED, db_index=True)
    message = models.TextField(blank=True)
    move_in_date = models.DateField(null=True, blank=True)
    tenant_interested_at = models.DateTimeField(null=True, blank=True)
    landlord_completion_confirmed_at = models.DateTimeField(null=True, blank=True)
    tenant_completion_confirmed_at = models.DateTimeField(null=True, blank=True)
    landlord_completion_note = models.TextField(blank=True)
    tenant_completion_note = models.TextField(blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    disputed_at = models.DateTimeField(null=True, blank=True)
    finder_fee_due = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status"]),
            models.Index(fields=["rental_property", "status"]),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            ref = _reference("RMZA")
            while RentalApplication.objects.filter(reference=ref).exists():
                ref = _reference("RMZA")
            self.reference = ref
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} — {self.rental_property.title} ({self.status})"


class RentalFee(models.Model):
    PAYABLE_BY_TENANT = "TENANT"
    PAYABLE_BY_LANDLORD = "LANDLORD"
    PAYABLE_BY_CHOICES = [
        (PAYABLE_BY_TENANT, "Tenant"),
        (PAYABLE_BY_LANDLORD, "Landlord"),
    ]
    STATUS_QUOTED = "QUOTED"
    STATUS_PAYABLE = "PAYABLE"
    STATUS_PAID = "PAID"
    STATUS_WAIVED = "WAIVED"
    STATUS_REFUNDED = "REFUNDED"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_FAILED = "FAILED"
    STATUS_CHOICES = [
        (STATUS_QUOTED, "Quoted"),
        (STATUS_PAYABLE, "Payable"),
        (STATUS_PAID, "Paid"),
        (STATUS_WAIVED, "Waived"),
        (STATUS_REFUNDED, "Refunded"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_FAILED, "Failed"),
    ]

    fee_type = models.CharField(max_length=24, choices=RentalFeeRule.FEE_TYPE_CHOICES, db_index=True)
    payable_by = models.CharField(max_length=12, choices=PAYABLE_BY_CHOICES)
    rental_property = models.ForeignKey(RentalProperty, on_delete=models.PROTECT, related_name="fees")
    landlord = models.ForeignKey(LandlordProfile, on_delete=models.PROTECT, related_name="fees")
    tenant = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="rental_fees")
    viewing_request = models.ForeignKey(ViewingRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name="fees")
    rental_application = models.ForeignKey(RentalApplication, on_delete=models.SET_NULL, null=True, blank=True, related_name="fees")
    fee_rule = models.ForeignKey(RentalFeeRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="fees")
    dedupe_key = models.CharField(max_length=160, unique=True)
    description = models.TextField(blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=8, default="SZL")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_QUOTED, db_index=True)
    payable_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    earned_at = models.DateTimeField(null=True, blank=True, db_index=True)
    waived_at = models.DateTimeField(null=True, blank=True)
    waived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="waived_rental_fees",
    )
    refunded_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["fee_type", "status"]),
            models.Index(fields=["rental_property", "status"]),
            models.Index(fields=["landlord", "status"]),
            models.Index(fields=["tenant", "status"]),
        ]
        constraints = [
            models.CheckConstraint(check=Q(amount__gte=0), name="rental_fee_amount_non_negative"),
        ]

    @property
    def payer_customer(self):
        if self.payable_by == self.PAYABLE_BY_LANDLORD:
            return self.landlord.customer
        return self.tenant

    def __str__(self):
        return f"{self.fee_type} {self.currency} {self.amount} ({self.status})"


class RentalTransaction(models.Model):
    PROVIDER_MTN_MOMO = "MTN_MOMO"
    PROVIDER_CHOICES = [(PROVIDER_MTN_MOMO, "MTN Mobile Money")]

    STATUS_INITIATED = "INITIATED"
    STATUS_PENDING = "PENDING"
    STATUS_SUCCESSFUL = "SUCCESSFUL"
    STATUS_FAILED = "FAILED"
    STATUS_EXPIRED = "EXPIRED"
    STATUS_REQUIRES_REVIEW = "REQUIRES_REVIEW"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_CHOICES = [
        (STATUS_INITIATED, "Initiated"),
        (STATUS_PENDING, "Pending customer approval"),
        (STATUS_SUCCESSFUL, "Successful"),
        (STATUS_FAILED, "Failed"),
        (STATUS_EXPIRED, "Expired"),
        (STATUS_REQUIRES_REVIEW, "Requires administrator review"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    reference = models.CharField(max_length=40, unique=True, editable=False)
    momo_reference_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    momo_financial_transaction_id = models.CharField(max_length=120, blank=True)
    external_id = models.CharField(max_length=80, blank=True)
    rental_fee = models.ForeignKey(RentalFee, on_delete=models.PROTECT, related_name="transactions")
    payer_customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="rental_transactions")
    purpose = models.CharField(max_length=24, choices=RentalFeeRule.FEE_TYPE_CHOICES, db_index=True)
    provider = models.CharField(max_length=32, choices=PROVIDER_CHOICES, default=PROVIDER_MTN_MOMO)
    method = models.CharField(max_length=32, default=PROVIDER_MTN_MOMO)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=8, default="SZL")
    phone = models.CharField(max_length=40)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_INITIATED, db_index=True)
    momo_status = models.CharField(max_length=32, blank=True)
    failure_reason = models.TextField(blank=True)
    idempotency_key = models.CharField(max_length=120, unique=True, null=True, blank=True)
    request_payload = models.JSONField(default=dict, blank=True)
    response_payload = models.JSONField(default=dict, blank=True)
    raw_status_payload = models.JSONField(default=dict, blank=True)
    callback_payload = models.JSONField(default=dict, blank=True)
    flagged_for_review = models.BooleanField(default=False)
    review_reason = models.TextField(blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    initiated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["rental_fee", "status"]),
            models.Index(fields=["status", "expires_at"]),
            models.Index(fields=["payer_customer", "status"]),
        ]
        constraints = [
            models.CheckConstraint(check=Q(amount__gt=0), name="rental_transaction_amount_positive"),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            ref = _reference("RMZRP", 10)
            while RentalTransaction.objects.filter(reference=ref).exists():
                ref = _reference("RMZRP", 10)
            self.reference = ref
        if not self.external_id:
            self.external_id = self.reference
        super().save(*args, **kwargs)

    @property
    def is_pending(self) -> bool:
        return self.status in {self.STATUS_INITIATED, self.STATUS_PENDING}

    @property
    def is_final(self) -> bool:
        return self.status in {
            self.STATUS_SUCCESSFUL,
            self.STATUS_FAILED,
            self.STATUS_EXPIRED,
            self.STATUS_CANCELLED,
        }

    def __str__(self):
        return f"{self.reference} — {self.purpose} {self.currency} {self.amount} ({self.status})"


class RentalTransactionAllocation(models.Model):
    transaction = models.ForeignKey(RentalTransaction, on_delete=models.CASCADE, related_name="allocations")
    rental_fee = models.ForeignKey(RentalFee, on_delete=models.PROTECT, related_name="allocations")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["transaction", "rental_fee"], name="uniq_rental_transaction_fee_allocation"),
            models.CheckConstraint(check=Q(amount__gt=0), name="rental_transaction_allocation_amount_positive"),
        ]

    def __str__(self):
        return f"{self.transaction.reference} → fee #{self.rental_fee_id}: {self.amount}"


class RentalSettlementLedger(models.Model):
    STATUS_ELIGIBLE = "ELIGIBLE"
    STATUS_PARTIALLY_SETTLED = "PARTIALLY_SETTLED"
    STATUS_SETTLEMENT_PENDING = "SETTLEMENT_PENDING"
    STATUS_SETTLED = "SETTLED"
    STATUS_ON_HOLD = "ON_HOLD"
    STATUS_CHOICES = [
        (STATUS_ELIGIBLE, "Eligible for settlement"),
        (STATUS_PARTIALLY_SETTLED, "Partially settled"),
        (STATUS_SETTLEMENT_PENDING, "Settlement pending"),
        (STATUS_SETTLED, "Settled"),
        (STATUS_ON_HOLD, "On hold — dispute/refund review"),
    ]

    rental_application = models.OneToOneField(
        RentalApplication,
        on_delete=models.PROTECT,
        related_name="settlement_ledger",
    )
    viewing_request = models.ForeignKey(
        ViewingRequest,
        on_delete=models.PROTECT,
        related_name="settlement_ledgers",
    )
    tenant = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="rental_settlement_ledgers")
    landlord = models.ForeignKey(LandlordProfile, on_delete=models.PROTECT, related_name="settlement_ledgers")
    rental_property = models.ForeignKey(RentalProperty, on_delete=models.PROTECT, related_name="settlement_ledgers")
    reservation_fee_collected = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    finder_fee_collected = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    gross_tenant_payment = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    roomza_finder_fee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    roomza_listing_fee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    other_initial_deductions = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    landlord_payable = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=8, default="SZL")
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_ELIGIBLE, db_index=True)
    tenant_confirmed_at = models.DateTimeField(default=timezone.now)
    eligible_at = models.DateTimeField(default=timezone.now, db_index=True)
    calculation_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["landlord", "status"]),
            models.Index(fields=["status", "created_at"]),
        ]
        constraints = [
            models.CheckConstraint(check=Q(gross_tenant_payment__gte=0), name="rental_ledger_gross_non_negative"),
            models.CheckConstraint(check=Q(landlord_payable__gte=0), name="rental_ledger_payable_non_negative"),
        ]

    def __str__(self):
        return f"Ledger for {self.rental_application.reference} ({self.status})"


class RentalLedgerAdjustment(models.Model):
    DIRECTION_DECREASE = "DECREASE"
    DIRECTION_INCREASE = "INCREASE"
    DIRECTION_CHOICES = [
        (DIRECTION_DECREASE, "Decrease landlord payable"),
        (DIRECTION_INCREASE, "Increase landlord payable"),
    ]
    KIND_REFUND = "REFUND"
    KIND_REVERSAL = "REVERSAL"
    KIND_PENALTY = "PENALTY"
    KIND_OTHER = "OTHER"
    KIND_CHOICES = [
        (KIND_REFUND, "Tenant refund"),
        (KIND_REVERSAL, "Payment reversal"),
        (KIND_PENALTY, "Authorised deduction / penalty"),
        (KIND_OTHER, "Other authorised adjustment"),
    ]

    ledger = models.ForeignKey(RentalSettlementLedger, on_delete=models.PROTECT, related_name="adjustments")
    source_refund = models.OneToOneField(
        "RentalRefund",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="ledger_adjustment",
    )
    direction = models.CharField(max_length=10, choices=DIRECTION_CHOICES, default=DIRECTION_DECREASE)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default=KIND_OTHER)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.TextField(blank=True)
    reference = models.CharField(max_length=160, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_rental_ledger_adjustments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(check=Q(amount__gt=0), name="rental_ledger_adjustment_amount_positive"),
        ]

    def __str__(self):
        return f"{self.direction} {self.amount} on ledger #{self.ledger_id} ({self.kind})"


class RentalTransactionLog(models.Model):
    transaction = models.ForeignKey(RentalTransaction, on_delete=models.CASCADE, related_name="logs", null=True, blank=True)
    rental_fee = models.ForeignKey(RentalFee, on_delete=models.CASCADE, related_name="logs", null=True, blank=True)
    level = models.CharField(max_length=16, default="INFO")
    event = models.CharField(max_length=80)
    message = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.event} ({self.level})"


class RentalRefund(models.Model):
    STATUS_REQUESTED = "REQUESTED"
    STATUS_UNDER_REVIEW = "UNDER_REVIEW"
    STATUS_APPROVED = "APPROVED"
    STATUS_REJECTED = "REJECTED"
    STATUS_PROCESSED = "PROCESSED"
    STATUS_FAILED = "FAILED"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_CHOICES = [
        (STATUS_REQUESTED, "Requested"),
        (STATUS_UNDER_REVIEW, "Under review"),
        (STATUS_APPROVED, "Approved — awaiting processing"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_PROCESSED, "Refund processed"),
        (STATUS_FAILED, "Processing failed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    reference = models.CharField(max_length=40, unique=True, editable=False)
    rental_fee = models.ForeignKey(RentalFee, on_delete=models.PROTECT, related_name="refunds")
    rental_transaction = models.ForeignKey(
        RentalTransaction,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="refunds",
    )
    requested_by = models.ForeignKey(
        Customer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rental_refund_requests",
    )
    reason = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_REQUESTED, db_index=True)
    requested_amount = models.DecimalField(max_digits=12, decimal_places=2)
    eligible_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    approved_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    currency = models.CharField(max_length=8, default="SZL")
    policy_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_rental_refunds",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="processed_rental_refunds",
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    provider_reference = models.CharField(max_length=160, blank=True)
    manual_reference = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["rental_fee", "status"]),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            ref = _reference("RMZRR", 10)
            while RentalRefund.objects.filter(reference=ref).exists():
                ref = _reference("RMZRR", 10)
            self.reference = ref
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} — {self.rental_fee.fee_type} {self.currency} {self.requested_amount} ({self.status})"


class LandlordSettlement(models.Model):
    STATUS_PENDING = "PENDING"
    STATUS_APPROVED = "APPROVED"
    STATUS_PROCESSING = "PROCESSING"
    STATUS_PAID = "PAID"
    STATUS_FAILED = "FAILED"
    STATUS_CANCELLED = "CANCELLED"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending review"),
        (STATUS_APPROVED, "Approved — awaiting manual payment"),
        (STATUS_PROCESSING, "Processing"),
        (STATUS_PAID, "Paid / settled"),
        (STATUS_FAILED, "Failed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    reference = models.CharField(max_length=40, unique=True, editable=False)
    landlord = models.ForeignKey(LandlordProfile, on_delete=models.PROTECT, related_name="settlements")
    rental_property = models.ForeignKey(
        RentalProperty,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="settlements",
    )
    rental_fee = models.ForeignKey(
        RentalFee,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="settlements",
    )
    ledger = models.ForeignKey(
        "RentalSettlementLedger",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="settlements",
    )
    idempotency_key = models.CharField(max_length=120, unique=True, null=True, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=8, default="SZL")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    payout_phone = models.CharField(max_length=40, blank=True)
    manual_reference = models.CharField(max_length=160, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_landlord_settlements",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_landlord_settlements",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="processed_landlord_settlements",
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["landlord", "status"])]
        constraints = [models.CheckConstraint(check=Q(amount__gt=0), name="landlord_settlement_amount_positive")]

    def save(self, *args, **kwargs):
        if not self.reference:
            ref = _reference("RMZLS", 10)
            while LandlordSettlement.objects.filter(reference=ref).exists():
                ref = _reference("RMZLS", 10)
            self.reference = ref
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} — {self.landlord} {self.currency} {self.amount} ({self.status})"


class RentalPenaltyRule(models.Model):
    AMOUNT_FIXED = "FIXED"
    AMOUNT_PERCENTAGE = "PERCENTAGE"
    AMOUNT_TYPE_CHOICES = [
        (AMOUNT_FIXED, "Fixed amount"),
        (AMOUNT_PERCENTAGE, "Percentage of monthly rent"),
    ]

    name = models.CharField(max_length=160)
    incident_type = models.CharField(max_length=32, db_index=True)
    amount_type = models.CharField(max_length=16, choices=AMOUNT_TYPE_CHOICES, default=AMOUNT_FIXED)
    fixed_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
    )
    is_active = models.BooleanField(default=True, db_index=True)
    requires_contract_confirmation = models.BooleanField(default=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["incident_type", "id"]
        constraints = [
            models.CheckConstraint(check=Q(fixed_amount__gte=0), name="rental_penalty_fixed_non_negative"),
            models.CheckConstraint(check=Q(percentage__gte=0, percentage__lte=100), name="rental_penalty_percentage_range"),
        ]

    def __str__(self):
        return f"{self.name} [{self.incident_type}]"


class LandlordIncident(models.Model):
    TYPE_MISSED_CONFIRMATION = "MISSED_CONFIRMATION"
    TYPE_CONFIRMED_UNAVAILABLE = "CONFIRMED_UNAVAILABLE"
    TYPE_ALREADY_RENTED = "ALREADY_RENTED"
    TYPE_MISREPRESENTATION = "MISREPRESENTATION"
    TYPE_OTHER = "OTHER"
    TYPE_CHOICES = [
        (TYPE_MISSED_CONFIRMATION, "Missed confirmation deadline"),
        (TYPE_CONFIRMED_UNAVAILABLE, "Confirmed available then became unavailable"),
        (TYPE_ALREADY_RENTED, "Property already rented"),
        (TYPE_MISREPRESENTATION, "Misrepresentation"),
        (TYPE_OTHER, "Other"),
    ]
    STATUS_OPEN = "OPEN"
    STATUS_UNDER_REVIEW = "UNDER_REVIEW"
    STATUS_UPHELD = "UPHELD"
    STATUS_DISMISSED = "DISMISSED"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_UNDER_REVIEW, "Under review"),
        (STATUS_UPHELD, "Upheld"),
        (STATUS_DISMISSED, "Dismissed"),
    ]

    landlord = models.ForeignKey(LandlordProfile, on_delete=models.PROTECT, related_name="incidents")
    rental_property = models.ForeignKey(
        RentalProperty,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incidents",
    )
    viewing_request = models.ForeignKey(
        ViewingRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incidents",
    )
    incident_type = models.CharField(max_length=32, choices=TYPE_CHOICES, db_index=True)
    description = models.TextField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    penalty_rule = models.ForeignKey(
        RentalPenaltyRule,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="incidents",
    )
    penalty_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    penalty_currency = models.CharField(max_length=8, default="SZL")
    penalty_note = models.TextField(blank=True)
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reported_landlord_incidents",
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_landlord_incidents",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["landlord", "status"]),
            models.Index(fields=["incident_type", "created_at"]),
        ]

    def __str__(self):
        return f"Incident #{self.pk} — {self.landlord} {self.incident_type} ({self.status})"


class RentalDispute(models.Model):
    CATEGORY_PROPERTY_UNAVAILABLE = "PROPERTY_UNAVAILABLE"
    CATEGORY_ALREADY_RENTED = "ALREADY_RENTED"
    CATEGORY_MISREPRESENTATION = "MISREPRESENTATION"
    CATEGORY_REFUND = "REFUND"
    CATEGORY_FINDER_FEE = "FINDER_FEE"
    CATEGORY_VIEWING_NO_SHOW = "VIEWING_NO_SHOW"
    CATEGORY_OTHER = "OTHER"
    CATEGORY_CHOICES = [
        (CATEGORY_PROPERTY_UNAVAILABLE, "Property unavailable"),
        (CATEGORY_ALREADY_RENTED, "Property already rented"),
        (CATEGORY_MISREPRESENTATION, "Misrepresentation"),
        (CATEGORY_REFUND, "Refund"),
        (CATEGORY_FINDER_FEE, "Finder's fee"),
        (CATEGORY_VIEWING_NO_SHOW, "Viewing no-show"),
        (CATEGORY_OTHER, "Other"),
    ]
    STATUS_OPEN = "OPEN"
    STATUS_UNDER_REVIEW = "UNDER_REVIEW"
    STATUS_RESOLVED = "RESOLVED"
    STATUS_REJECTED = "REJECTED"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Open"),
        (STATUS_UNDER_REVIEW, "Under review"),
        (STATUS_RESOLVED, "Resolved"),
        (STATUS_REJECTED, "Rejected"),
    ]
    ROLE_TENANT = "TENANT"
    ROLE_LANDLORD = "LANDLORD"
    ROLE_ADMIN = "ADMIN"
    ROLE_CHOICES = [
        (ROLE_TENANT, "Tenant"),
        (ROLE_LANDLORD, "Landlord"),
        (ROLE_ADMIN, "Administrator"),
    ]

    reference = models.CharField(max_length=24, unique=True, editable=False)
    raised_by = models.ForeignKey(
        Customer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="raised_rental_disputes",
    )
    raised_by_role = models.CharField(max_length=12, choices=ROLE_CHOICES, default=ROLE_TENANT)
    landlord = models.ForeignKey(LandlordProfile, on_delete=models.PROTECT, related_name="disputes")
    rental_property = models.ForeignKey(RentalProperty, on_delete=models.PROTECT, related_name="disputes")
    viewing_request = models.ForeignKey(
        ViewingRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="disputes",
    )
    rental_application = models.ForeignKey(
        RentalApplication,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="disputes",
    )
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default=CATEGORY_OTHER, db_index=True)
    description = models.TextField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)
    resolution_note = models.TextField(blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_rental_disputes",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    refund = models.ForeignKey(
        RentalRefund,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="disputes",
    )
    incident = models.ForeignKey(
        LandlordIncident,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="disputes",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["landlord", "status"]),
            models.Index(fields=["raised_by", "status"]),
        ]

    def save(self, *args, **kwargs):
        if not self.reference:
            ref = _reference("RMZD")
            while RentalDispute.objects.filter(reference=ref).exists():
                ref = _reference("RMZD")
            self.reference = ref
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.reference} — {self.category} ({self.status})"


class RentalAuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rental_audit_logs",
    )
    action = models.CharField(max_length=100, db_index=True)
    object_type = models.CharField(max_length=80)
    object_id = models.CharField(max_length=80, blank=True)
    message = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["object_type", "object_id"])]

    def __str__(self):
        return f"{self.action} — {self.object_type}:{self.object_id}"
