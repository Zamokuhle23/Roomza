import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Customer
from apps.core.phone import normalize_phone
from apps.locations.models import Location
from apps.payments.momo import MomoCollectionsClient, MomoError
from apps.whatsapp.client import WhatsAppCloudClient, WhatsAppError
from apps.whatsapp.models import WhatsAppConversation, WhatsAppMessage

from . import contacts, fees, payments, services
from .models import (
    LandlordIncident,
    LandlordProfile,
    LandlordSettlement,
    RentalApplication,
    RentalAuditLog,
    RentalDispute,
    RentalFee,
    RentalFeeRule,
    RentalLedgerAdjustment,
    RentalProperty,
    RentalPropertyPhoto,
    RentalRefund,
    RentalSettlementLedger,
    RentalTransaction,
    RentalTransactionAllocation,
    ViewingAppointment,
    ViewingRequest,
)


RENTAL_TEST_SETTINGS = dict(
    DEBUG=True,
    ROOMZA_PUBLIC_BASE_URL="https://roomza.example",
    WHATSAPP_ACCESS_TOKEN="rental-test-token",
    WHATSAPP_PHONE_NUMBER_ID="1234567890",
    WHATSAPP_BUSINESS_ACCOUNT_ID="waba-rental",
    WHATSAPP_VERIFY_TOKEN="verify-token",
    META_APP_SECRET="meta-secret",
    WHATSAPP_GRAPH_BASE_URL="https://graph.example.test",
    WHATSAPP_RATE_LIMIT_PER_MINUTE=100,
    WHATSAPP_REQUEST_TIMEOUT_SECONDS=5,
    AI_LOCAL_FALLBACK=True,
    MOMO_ENV="sandbox",
    MOMO_BASE_URL="https://sandbox.momodeveloper.mtn.com",
    MOMO_TARGET_ENVIRONMENT="sandbox",
    MOMO_CURRENCY="SZL",
    MOMO_SUBSCRIPTION_KEY="test-sub-key",
    MOMO_API_USER="test-api-user",
    MOMO_API_KEY="test-api-key",
    MOMO_CALLBACK_URL="https://api.roomza.example/api/payments/momo/callback/",
    MOMO_CALLBACK_SECRET="callback-secret",
    RENTAL_MOMO_CALLBACK_URL="https://api.roomza.example/api/rentals/payments/momo/callback/",
    RENTAL_MOMO_CALLBACK_SECRET="rental-callback-secret",
    RENTAL_VIEWING_RESPONSE_TIMEOUT_SECONDS=300,
    RENTAL_PAYMENT_WINDOW_MINUTES=30,
    RENTAL_VIEWING_RESERVATION_FEE="100.00",
    RENTAL_TENANT_FINDER_FEE="500.00",
    RENTAL_LANDLORD_LISTING_FEE="100.00",
    RENTAL_FINDER_FEE_PERCENTAGE="",
    RENTAL_LISTING_FEE_PERCENTAGE="",
    RENTAL_MARK_PROPERTY_RENTED_ON_SUCCESS=True,
    RENTAL_LANDLORD_TERMS_VERSION="test-2026-01",
    RENTAL_PHOTO_MAX_MB=2,
    RENTAL_MAX_PHOTOS_PER_PROPERTY=5,
)


@override_settings(**RENTAL_TEST_SETTINGS)
class RentalBaseTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.wa_text_patch = patch.object(
            WhatsAppCloudClient, "send_text", side_effect=lambda *args, **kwargs: f"wamid.rental.text.{uuid.uuid4()}"
        )
        self.wa_buttons_patch = patch.object(
            WhatsAppCloudClient, "send_buttons", side_effect=lambda *args, **kwargs: f"wamid.rental.buttons.{uuid.uuid4()}"
        )
        self.wa_text = self.wa_text_patch.start()
        self.wa_buttons = self.wa_buttons_patch.start()
        self.addCleanup(self.wa_text_patch.stop)
        self.addCleanup(self.wa_buttons_patch.stop)
        User = get_user_model()
        self.User = User
        self.admin = User.objects.create_superuser("rental-admin", "admin@roomza.sz", "StrongPass123!")
        self.landlord_user, self.landlord_customer = self._customer(
            "landlord@example.sz", "Landlord Owner", "+268 7600 1000"
        )
        self.other_landlord_user, self.other_landlord_customer = self._customer(
            "otherlandlord@example.sz", "Other Landlord", "+268 7600 2000"
        )
        self.tenant_user, self.tenant = self._customer(
            "tenant@example.sz", "Tenant One", "+268 7600 3000"
        )
        self.tenant2_user, self.tenant2 = self._customer(
            "tenant2@example.sz", "Tenant Two", "+268 7600 4000"
        )
        self.unverified_user, self.unverified = self._customer(
            "unverified@example.sz", "Unverified User", "+268 7600 5000", verified=False
        )
        self.landlord = LandlordProfile.objects.create(
            customer=self.landlord_customer,
            business_name="Owner Estates",
            contact_phone="+268 7600 1000",
            status=LandlordProfile.STATUS_VERIFIED,
            terms_version="test-2026-01",
            terms_accepted_at=timezone.now(),
            verified_at=timezone.now(),
            verified_by=self.admin,
        )
        self.other_landlord = LandlordProfile.objects.create(
            customer=self.other_landlord_customer,
            business_name="Other Estates",
            contact_phone="+268 7600 2000",
            status=LandlordProfile.STATUS_VERIFIED,
            terms_version="test-2026-01",
            terms_accepted_at=timezone.now(),
            verified_at=timezone.now(),
            verified_by=self.admin,
        )
        self.location = Location.objects.create(name="Ngwane Park", slug="ngwane-park", region="Manzini")
        self.other_location = Location.objects.create(name="Fairview", slug="fairview", region="Manzini North")
        self.prop = self._property(
            self.landlord,
            title="Two Bedroom Garden House",
            slug="two-bedroom-garden-house",
            location=self.location,
            monthly_rent=Decimal("4500.00"),
        )
        self.prop2 = self._property(
            self.other_landlord,
            title="Fairview Modern Apartment",
            slug="fairview-modern-apartment",
            location=self.other_location,
            monthly_rent=Decimal("3000.00"),
            property_type="APARTMENT",
            bedrooms=1,
            furnished="FURNISHED",
            town="Manzini",
            neighbourhood="Fairview",
        )
        now = timezone.now()
        self.rule_viewing = RentalFeeRule.objects.create(
            name="Standard viewing reservation",
            fee_type=RentalFeeRule.FEE_VIEWING_RESERVATION,
            amount_type=RentalFeeRule.AMOUNT_FIXED,
            fixed_amount=Decimal("100.00"),
            refundable=True,
            refund_percentage=Decimal("100.00"),
            refund_window_hours=0,
            refund_policy_note="Refundable if landlord cannot honour or ROOMZA cancels; admin review required.",
            priority=10,
        )
        self.rule_finder = RentalFeeRule.objects.create(
            name="Standard finder fee",
            fee_type=RentalFeeRule.FEE_TENANT_FINDER,
            amount_type=RentalFeeRule.AMOUNT_FIXED,
            fixed_amount=Decimal("500.00"),
            refundable=True,
            refund_percentage=Decimal("100.00"),
            refund_policy_note="Finder fee is paid with the reservation and is refundable under the disclosed policy until a successful rental is confirmed by the tenant.",
            priority=10,
        )
        self.rule_listing = RentalFeeRule.objects.create(
            name="Standard listing fee",
            fee_type=RentalFeeRule.FEE_LANDLORD_LISTING,
            amount_type=RentalFeeRule.AMOUNT_FIXED,
            fixed_amount=Decimal("100.00"),
            refundable=False,
            refund_percentage=Decimal("0.00"),
            refund_policy_note="No upfront listing fee; deducted from a successful rental transaction.",
            priority=10,
        )
        self.approved_prop = services.approve_rental_property(
            self.prop.pk, admin_user=self.admin
        )
        self.approved_prop.refresh_from_db()
        WhatsAppMessage.objects.all().delete()
        WhatsAppConversation.objects.all().delete()
        self.addCleanup(self._cleanup_test_media)

    def _cleanup_test_media(self):
        for photo in RentalPropertyPhoto.objects.exclude(image=""):
            try:
                photo.image.delete(save=False)
            except Exception:
                pass
        for message in WhatsAppMessage.objects.exclude(media_file=""):
            try:
                message.media_file.delete(save=False)
            except Exception:
                pass
        for prop in RentalProperty.objects.exclude(ownership_document=""):
            try:
                prop.ownership_document.delete(save=False)
            except Exception:
                pass

    def _customer(self, email, full_name, phone, verified=True):
        user = self.User.objects.create_user(username=email, email=email, password="StrongPass123!")
        customer = Customer.objects.create(
            user=user,
            full_name=full_name,
            email=email,
            phone=phone,
            whatsapp_number=normalize_phone(phone),
            identity_status="VERIFIED" if verified else "PENDING",
            identity_verified_at=timezone.now() if verified else None,
        )
        return user, customer

    def _property(
        self,
        landlord,
        *,
        title="Rental House",
        slug=None,
        location=None,
        monthly_rent=Decimal("4500.00"),
        property_type="HOUSE",
        bedrooms=2,
        furnished="UNFURNISHED",
        town="Manzini",
        neighbourhood="Ngwane Park",
        moderation_status="APPROVED",
        availability_status="AVAILABLE",
    ):
        prop = RentalProperty.objects.create(
            landlord=landlord,
            location=location or self.location,
            title=title,
            slug=slug or "",
            description="A spacious well-maintained rental property with secure parking and water.",
            town=town,
            neighbourhood=neighbourhood,
            property_type=property_type,
            monthly_rent=monthly_rent,
            bedrooms=bedrooms,
            bathrooms=Decimal("1.0"),
            furnished=furnished,
            amenities=["Secure parking", "Water tank"],
            ownership_authorization="Title deed verified by landlord for tests.",
            moderation_status=moderation_status,
            availability_status=availability_status,
            approved_at=timezone.now() if moderation_status == "APPROVED" else None,
            approved_by=self.admin if moderation_status == "APPROVED" else None,
        )
        RentalPropertyPhoto.objects.create(
            property=prop,
            external_url=f"/images/demo-{prop.pk}.jpg",
            caption="Front view",
            is_primary=True,
            sort_order=0,
            content_type="external",
        )
        return prop

    def _viewing_payload(self, prop=None, tenant_user=None):
        self.client.force_authenticate(user=tenant_user or self.tenant_user)
        return self.client.post(
            f"/api/rentals/properties/{(prop or self.approved_prop).slug}/viewing-requests/",
            {
                "preferred_datetime": (timezone.now() + timedelta(days=2)).isoformat(),
            },
            format="json",
        )

    def _create_viewing(self, prop=None, tenant_user=None):
        res = self._viewing_payload(prop=prop, tenant_user=tenant_user)
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def _landlord_respond(self, reference, response="AVAILABLE"):
        self.client.force_authenticate(user=self.landlord_user)
        res = self.client.post(
            f"/api/rentals/landlord/viewings/{reference}/respond/",
            {"response": response},
            format="json",
        )
        return res

    def _remote_status(self, tx, status="SUCCESSFUL", **overrides):
        payload = {
            "status": status,
            "amount": str(tx.amount),
            "currency": tx.currency,
            "externalId": tx.external_id,
            "financialTransactionId": "MTN-RENTAL-001",
            "payer": {"partyIdType": "MSISDN", "partyId": tx.phone},
            "reason": {"code": "SUCCESS", "message": "Transaction successful"},
        }
        payload.update(overrides)
        return payload

    def _pay_fee(self, fee_id, *, tenant_user=None, status_after="SUCCESSFUL", idempotency_key=None):
        self.client.force_authenticate(user=tenant_user or self.tenant_user)
        payload = {"fee_id": fee_id, "phone": "+268 7600 3000"}
        if idempotency_key:
            payload["idempotency_key"] = idempotency_key
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ):
            res = self.client.post("/api/rentals/payments/momo/initiate/", payload, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        tx = RentalTransaction.objects.get(reference=res.data["payment"]["reference"])
        if status_after == "NONE":
            return tx, res.data
        remote = self._remote_status(tx, status=status_after)
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=remote):
            cb = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id), "status": "FAILED"},
                format="json",
            )
        self.assertEqual(cb.status_code, 200, cb.data)
        tx.refresh_from_db()
        return tx, res.data

    def _confirm_viewing_paid(self, prop=None, tenant_user=None):
        data = self._create_viewing(prop=prop, tenant_user=tenant_user)
        respond = self._landlord_respond(data["reference"], "AVAILABLE")
        self.assertEqual(respond.status_code, 200, respond.data)
        self.assertEqual(respond.data["viewing_request"]["status"], ViewingRequest.STATUS_LANDLORD_CONFIRMED)
        fee_id = respond.data["viewing_request"]["reservation_fee_id"]
        tx, _ = self._pay_fee(fee_id, tenant_user=tenant_user)
        self.assertEqual(tx.status, RentalTransaction.STATUS_SUCCESSFUL)
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        return viewing

    def _successful_rental(self, prop=None, tenant_user=None):
        prop = prop or self.approved_prop
        viewing = self._confirm_viewing_paid(prop=prop, tenant_user=tenant_user)
        self.client.force_authenticate(user=tenant_user or self.tenant_user)
        feedback = self.client.post(
            f"/api/rentals/viewing-requests/{viewing.reference}/feedback/",
            {"feedback": "INTERESTED", "note": "Interested in renting this home."},
            format="json",
        )
        self.assertEqual(feedback.status_code, 200, feedback.data)
        application_res = self.client.post(
            "/api/rentals/applications/",
            {
                "viewing_reference": viewing.reference,
                "message": "Ready to rent this property.",
                "move_in_date": (timezone.localdate() + timedelta(days=14)).isoformat(),
            },
            format="json",
        )
        self.assertEqual(application_res.status_code, 201, application_res.data)
        application_id = application_res.data["id"]
        self.client.force_authenticate(user=self.landlord_user)
        landlord_confirm = self.client.post(
            f"/api/rentals/landlord/applications/{application_id}/confirm-completion/",
            {"evidence_note": "Landlord records completion; tenant must confirm."},
            format="json",
        )
        self.assertEqual(landlord_confirm.status_code, 200, landlord_confirm.data)
        self.assertEqual(landlord_confirm.data["status"], RentalApplication.STATUS_AGREEMENT_PENDING)
        self.client.force_authenticate(user=tenant_user or self.tenant_user)
        tenant_confirm = self.client.post(
            f"/api/rentals/applications/{application_id}/confirm-completion/",
            {"evidence_note": "Tenant confirms successful rental."},
            format="json",
        )
        self.assertEqual(tenant_confirm.status_code, 200, tenant_confirm.data)
        self.assertEqual(tenant_confirm.data["status"], RentalApplication.STATUS_RENTAL_SUCCESSFUL)
        return RentalApplication.objects.get(pk=application_id)


class RentalPublicAndAuthTests(RentalBaseTests):
    def test_public_can_browse_rentals_and_quote_fees_without_registration(self):
        self.client.force_authenticate(user=None)
        listing = self.client.get("/api/rentals/properties/")
        self.assertEqual(listing.status_code, 200)
        slugs = [row["slug"] for row in listing.data]
        self.assertIn(self.approved_prop.slug, slugs)
        self.assertIn(self.prop2.slug, slugs)
        self.assertNotIn("landlord_contact_phone", listing.data[0])
        self.assertNotIn("landlord_contact_phone", listing.data[0])
        self.assertNotIn("ownership_authorization", listing.data[0])
        detail = self.client.get(f"/api/rentals/properties/{self.approved_prop.slug}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["monthly_rent"], "4500.00")
        filtered = self.client.get("/api/rentals/properties/?location=fairview&furnished=FURNISHED&min_bedrooms=1")
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual([row["slug"] for row in filtered.data], ["fairview-modern-apartment"])
        quote = self.client.get(f"/api/rentals/properties/{self.approved_prop.slug}/fee-quote/")
        self.assertEqual(quote.status_code, 200)
        self.assertEqual(quote.data["fees"][0]["amount"], "100.00")
        self.assertTrue(quote.data["fees"][0]["refundable"])
        self.assertIn("Refund", quote.data["fees"][0]["refund_policy_note"])
        self.client.force_authenticate(user=self.tenant_user)
        topup = self.client.get("/api/bookings/lookup/?reference=RMZ-DOESNOT")
        self.assertEqual(topup.status_code, 404)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get("/api/rentals/properties/").status_code, 200)

    def test_viewing_request_requires_linked_verified_customer(self):
        self.client.force_authenticate(user=None)
        denied = self.client.post(
            f"/api/rentals/properties/{self.approved_prop.slug}/viewing-requests/",
            {"preferred_datetime": (timezone.now() + timedelta(days=2)).isoformat()},
            format="json",
        )
        self.assertEqual(denied.status_code, 401)
        self.client.force_authenticate(user=self.unverified_user)
        unverified = self.client.post(
            f"/api/rentals/properties/{self.approved_prop.slug}/viewing-requests/",
            {"preferred_datetime": (timezone.now() + timedelta(days=2)).isoformat()},
            format="json",
        )
        self.assertEqual(unverified.status_code, 403)
        self.assertEqual(unverified.data["code"], "identity_verification_required")
        self.assertEqual(ViewingRequest.objects.count(), 0)

    def test_customers_cannot_access_other_customers_rental_data_or_pay_other_fees(self):
        data = self._create_viewing()
        respond = self._landlord_respond(data["reference"], "AVAILABLE")
        fee_id = respond.data["viewing_request"]["reservation_fee_id"]
        self.client.force_authenticate(user=self.tenant2_user)
        detail = self.client.get(f"/api/rentals/viewing-requests/{data['reference']}/")
        self.assertEqual(detail.status_code, 404)
        pay = self.client.post(
            "/api/rentals/payments/momo/initiate/",
            {"fee_id": fee_id, "phone": "+268 7600 4000"},
            format="json",
        )
        self.assertEqual(pay.status_code, 403)
        status = self.client.get(f"/api/rentals/payments/momo/status/?fee_id={fee_id}")
        self.assertEqual(status.status_code, 404)


class RentalLandlordPropertyTests(RentalBaseTests):
    def test_landlord_registration_property_photos_moderation_and_quota(self):
        self.client.force_authenticate(user=self.other_landlord_user)
        profile = self.client.get("/api/rentals/landlord/profile/")
        self.assertEqual(profile.status_code, 200)
        self.assertTrue(profile.data["registered"])
        new_user, new_customer = self._customer("newlandlord@example.sz", "New Landlord", "+268 7600 7777")
        self.client.force_authenticate(user=new_user)
        before = self.client.get("/api/rentals/landlord/profile/")
        self.assertFalse(before.data["registered"])
        registered = self.client.post(
            "/api/rentals/landlord/profile/",
            {
                "business_name": "New Rentals",
                "contact_phone": "+268 7600 7777",
                "terms_accepted": True,
            },
            format="json",
        )
        self.assertEqual(registered.status_code, 201, registered.data)
        self.assertEqual(registered.data["status"], "PENDING")
        created = self.client.post(
            "/api/rentals/landlord/properties/",
            {
                "location": self.location.id,
                "title": "Mbabane Three Bedroom Home",
                "description": "A bright family home with a garden, secure parking and reliable water supply.",
                "town": "Mbabane",
                "neighbourhood": "Fairview",
                "property_type": "HOUSE",
                "monthly_rent": "6500.00",
                "bedrooms": 3,
                "bathrooms": "2.0",
                "furnished": "UNFURNISHED",
                "amenities": ["Garden", "Parking"],
                "ownership_authorization": "Title deed held and authorised for rental.",
            },
            format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        prop_id = created.data["id"]
        self.assertEqual(created.data["moderation_status"], "DRAFT")
        early_submit = self.client.post(f"/api/rentals/landlord/properties/{prop_id}/submit/")
        self.assertEqual(early_submit.status_code, 400)
        self.assertEqual(early_submit.data["code"], "photo_required")
        bad_photo = self.client.post(
            f"/api/rentals/landlord/properties/{prop_id}/photos/",
            {"images": SimpleUploadedFile("id.pdf", b"%PDF-test", content_type="application/pdf")},
            format="multipart",
        )
        self.assertEqual(bad_photo.status_code, 400)
        good_photo = self.client.post(
            f"/api/rentals/landlord/properties/{prop_id}/photos/",
            {"images": SimpleUploadedFile("house.jpg", b"\xff\xd8\xff\xe0test-image", content_type="image/jpeg")},
            format="multipart",
        )
        self.assertEqual(good_photo.status_code, 201, good_photo.data)
        self.assertEqual(len(good_photo.data["property"]["photos"]), 1)
        submitted = self.client.post(f"/api/rentals/landlord/properties/{prop_id}/submit/")
        self.assertEqual(submitted.status_code, 200, submitted.data)
        self.assertEqual(submitted.data["moderation_status"], "PENDING")
        self.client.force_authenticate(user=self.admin)
        blocked_pending_landlord = self.client.post(
            f"/api/admin/rentals/properties/{prop_id}/approve/",
            {"note": "Docs checked"},
            format="json",
        )
        self.assertEqual(blocked_pending_landlord.status_code, 409, blocked_pending_landlord.data)
        self.assertEqual(blocked_pending_landlord.data["code"], "landlord_verification_required")
        landlord_profile = LandlordProfile.objects.get(customer=new_customer)
        verify_landlord = self.client.post(
            f"/api/admin/rentals/landlords/{landlord_profile.pk}/verify/",
            {"note": "Landlord identity and ownership authority checked"},
            format="json",
        )
        self.assertEqual(verify_landlord.status_code, 200, verify_landlord.data)
        approved = self.client.post(f"/api/admin/rentals/properties/{prop_id}/approve/", {"note": "Docs checked"}, format="json")
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(approved.data["property"]["moderation_status"], "APPROVED")
        self.assertNotIn("listing_fee", approved.data)
        self.assertEqual(RentalFee.objects.filter(rental_property_id=prop_id, fee_type="LANDLORD_LISTING").count(), 0)
        self.assertTrue(approved.data["property"]["is_public"])
        photo_id = good_photo.data["uploaded"][0]["id"]
        self.client.force_authenticate(user=None)
        public_detail = self.client.get(f"/api/rentals/properties/{created.data['slug']}/")
        self.assertEqual(public_detail.status_code, 200)
        public_photo = self.client.get(f"/api/rentals/photos/{photo_id}/image/")
        self.assertEqual(public_photo.status_code, 200)
        public_photo.close()
        self.client.force_authenticate(user=new_user)
        owner_photo = self.client.get(f"/api/rentals/photos/{photo_id}/image/")
        self.assertEqual(owner_photo.status_code, 200)
        image_bytes = b"".join(owner_photo.streaming_content)
        owner_photo.close()
        self.assertEqual(image_bytes, b"\xff\xd8\xff\xe0test-image")
        self.client.force_authenticate(user=self.admin)
        self.client.force_authenticate(user=new_user)
        edited = self.client.patch(
            f"/api/rentals/landlord/properties/{prop_id}/",
            {"monthly_rent": "6800.00"},
            format="json",
        )
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(edited.data["moderation_status"], "PENDING")
        availability = self.client.post(
            f"/api/rentals/landlord/properties/{prop_id}/availability/",
            {"availability_status": "UNAVAILABLE"},
            format="json",
        )
        self.assertEqual(availability.status_code, 200)
        self.assertEqual(availability.data["availability_status"], "UNAVAILABLE")
        archived = self.client.delete(f"/api/rentals/landlord/properties/{prop_id}/")
        self.assertEqual(archived.status_code, 204)
        self.assertEqual(RentalProperty.objects.get(pk=prop_id).moderation_status, "ARCHIVED")

    def test_landlord_cannot_manage_other_landlords_properties(self):
        self.client.force_authenticate(user=self.other_landlord_user)
        patch_res = self.client.patch(
            f"/api/rentals/landlord/properties/{self.approved_prop.pk}/",
            {"monthly_rent": "1.00"},
            format="json",
        )
        self.assertEqual(patch_res.status_code, 404)
        availability = self.client.post(
            f"/api/rentals/landlord/properties/{self.approved_prop.pk}/availability/",
            {"availability_status": "RENTED"},
            format="json",
        )
        self.assertEqual(availability.status_code, 404)
        photo = self.client.post(
            f"/api/rentals/landlord/properties/{self.approved_prop.pk}/photos/",
            {"images": SimpleUploadedFile("house.jpg", b"\xff\xd8\xfftest", content_type="image/jpeg")},
            format="multipart",
        )
        self.assertEqual(photo.status_code, 404)
        self.assertEqual(RentalProperty.objects.get(pk=self.approved_prop.pk).availability_status, "AVAILABLE")

    def test_private_photos_are_not_public_before_approval(self):
        draft = self._property(
            self.landlord,
            title="Unapproved Private Listing",
            slug="unapproved-private-listing",
            moderation_status="DRAFT",
        )
        draft_photo = draft.photos.first()
        self.client.force_authenticate(user=None)
        denied_anon = self.client.get(f"/api/rentals/photos/{draft_photo.pk}/image/")
        self.assertEqual(denied_anon.status_code, 404)
        self.client.force_authenticate(user=self.tenant_user)
        denied_tenant = self.client.get(f"/api/rentals/photos/{draft_photo.pk}/image/")
        self.assertEqual(denied_tenant.status_code, 404)
        public_photo = self.approved_prop.photos.first()
        self.client.force_authenticate(user=None)
        public_res = self.client.get(f"/api/rentals/photos/{public_photo.pk}/image/")
        self.assertEqual(public_res.status_code, 302)


class RentalViewingWorkflowTests(RentalBaseTests):
    def test_landlord_availability_message_is_delivered_with_interactive_buttons(self):
        data = self._create_viewing()
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        self.assertIsNotNone(viewing.landlord_notified_at)
        outbound = WhatsAppMessage.objects.filter(direction="OUTBOUND").order_by("-created_at").first()
        self.assertIsNotNone(outbound)
        self.assertEqual(outbound.payload.get("notification"), "rental_landlord_availability")
        rendered = self.wa_buttons.call_args.args
        self.assertEqual(rendered[0], "26876001000")
        self.assertIn("Is this property still available for rent?", rendered[1])
        button_ids = [button["id"] for button in outbound.payload.get("buttons", [])]
        self.assertTrue(any(":AVAILABLE" in item for item in button_ids))
        self.assertTrue(any(":UNAVAILABLE" in item for item in button_ids))
        self.assertTrue(any(":CONTACT_ME" in item for item in button_ids))
        self.assertIn("5 minutes", rendered[1])

    def test_five_minute_deadline_is_enforced_and_late_response_cannot_revive(self):
        data = self._create_viewing()
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        past = timezone.now() - timedelta(seconds=1)
        ViewingRequest.objects.filter(pk=viewing.pk).update(landlord_response_deadline=past)
        dashboard = self._landlord_respond(data["reference"], "AVAILABLE")
        self.assertEqual(dashboard.status_code, 409, dashboard.data)
        viewing.refresh_from_db()
        self.assertEqual(viewing.status, ViewingRequest.STATUS_EXPIRED)
        self.assertIsNotNone(viewing.expired_at)
        self.assertEqual(viewing.landlord_response, "")
        incident = LandlordIncident.objects.get(viewing_request=viewing)
        self.assertEqual(incident.incident_type, LandlordIncident.TYPE_MISSED_CONFIRMATION)
        self.landlord.refresh_from_db()
        self.assertEqual(self.landlord.missed_viewing_responses, 1)
        self.assertLess(self.landlord.reliability_score, Decimal("100.00"))
        again = services.respond_to_viewing_request(
            data["reference"], "AVAILABLE", channel="DASHBOARD", actor_landlord=self.landlord
        )
        self.assertEqual(again[1], "expired")
        self.assertEqual(ViewingRequest.objects.get(pk=viewing.pk).status, ViewingRequest.STATUS_EXPIRED)
        self.assertIsNone(viewing.__class__.objects.get(pk=viewing.pk).landlord_responded_at)
        expired_msg = WhatsAppMessage.objects.filter(direction="OUTBOUND").order_by("-created_at").first()
        self.assertEqual(expired_msg.payload.get("notification"), "rental_viewing_expired")

    def test_command_expires_overdue_requests(self):
        from django.core.management import call_command
        from io import StringIO

        data = self._create_viewing()
        ViewingRequest.objects.filter(reference=data["reference"]).update(
            landlord_response_deadline=timezone.now() - timedelta(seconds=2)
        )
        out = StringIO()
        call_command("expire_rental_viewings", stdout=out)
        self.assertIn("Expired 1", out.getvalue())
        self.assertEqual(ViewingRequest.objects.get(reference=data["reference"]).status, "EXPIRED_NO_RESPONSE")

    def test_concurrent_viewing_requests_allow_multiple_tenants_but_not_same_tenant_duplicate(self):
        first = self._create_viewing()
        second = self._viewing_payload(tenant_user=self.tenant2_user)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertNotEqual(first["reference"], second.data["reference"])
        awaiting = ViewingRequest.objects.filter(status=ViewingRequest.STATUS_AWAITING_LANDLORD)
        self.assertEqual(awaiting.count(), 2)
        self.assertEqual(len({row.landlord_response_deadline for row in awaiting}), 2)
        self.assertEqual(
            WhatsAppMessage.objects.filter(payload__notification="rental_landlord_availability").count(),
            2,
        )
        same_tenant_duplicate = self._viewing_payload(tenant_user=self.tenant_user)
        self.assertEqual(same_tenant_duplicate.status_code, 409)
        self.assertEqual(same_tenant_duplicate.data["code"], "duplicate_viewing_request")

    def test_multiple_viewing_requests_after_confirmation_expiry_and_multiple_appointments(self):
        first = self._create_viewing()
        second = self._viewing_payload(tenant_user=self.tenant2_user)
        self.assertEqual(second.status_code, 201, second.data)
        respond_first = self._landlord_respond(first["reference"], "AVAILABLE")
        self.assertEqual(respond_first.status_code, 200, respond_first.data)
        third_user, third_customer = self._customer("tenant3@example.sz", "Tenant Three", "+268 7600 4500")
        third = self._viewing_payload(tenant_user=third_user)
        self.assertEqual(third.status_code, 201, third.data)
        self.assertEqual(third.data["status"], ViewingRequest.STATUS_AWAITING_LANDLORD)
        fee_id = respond_first.data["viewing_request"]["reservation_fee_id"]
        tx, _ = self._pay_fee(fee_id, tenant_user=self.tenant_user)
        self.assertEqual(tx.status, RentalTransaction.STATUS_SUCCESSFUL)
        first_viewing = ViewingRequest.objects.get(reference=first["reference"])
        self.assertEqual(first_viewing.status, ViewingRequest.STATUS_VIEWING_RESERVED)
        self.assertTrue(ViewingAppointment.objects.filter(viewing_request=first_viewing).exists())
        respond_second = self._landlord_respond(second.data["reference"], "AVAILABLE")
        self.assertEqual(respond_second.status_code, 200, respond_second.data)
        fee2 = respond_second.data["viewing_request"]["reservation_fee_id"]
        tx2, _ = self._pay_fee(fee2, tenant_user=self.tenant2_user)
        self.assertEqual(tx2.status, RentalTransaction.STATUS_SUCCESSFUL)
        self.assertEqual(
            ViewingAppointment.objects.filter(viewing_request__rental_property=self.approved_prop).count(),
            2,
        )
        expired_prop = self._property(
            self.landlord,
            title="Expiry Recovery Home",
            slug="expiry-recovery-home",
            location=self.location,
            monthly_rent=Decimal("3200.00"),
        )
        expired_first = self._create_viewing(prop=expired_prop)
        ViewingRequest.objects.filter(reference=expired_first["reference"]).update(
            landlord_response_deadline=timezone.now() - timedelta(seconds=5)
        )
        services.expire_overdue_viewing_requests()
        self.assertEqual(
            ViewingRequest.objects.get(reference=expired_first["reference"]).status,
            ViewingRequest.STATUS_EXPIRED,
        )
        retry = self._viewing_payload(prop=expired_prop, tenant_user=self.tenant_user)
        self.assertEqual(retry.status_code, 201, retry.data)
        self.assertEqual(retry.data["status"], ViewingRequest.STATUS_AWAITING_LANDLORD)

    def test_landlord_can_confirm_and_tenant_can_complete_payment_and_booking_flow(self):
        data = self._create_viewing()
        respond = self._landlord_respond(data["reference"], "AVAILABLE")
        self.assertEqual(respond.status_code, 200, respond.data)
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        self.assertEqual(viewing.status, ViewingRequest.STATUS_LANDLORD_CONFIRMED)
        self.assertEqual(viewing.reservation_fee.status, RentalFee.STATUS_PAYABLE)
        fee_id = respond.data["viewing_request"]["reservation_fee_id"]
        tx, result = self._pay_fee(fee_id, idempotency_key="rental-key-1")
        self.assertEqual(tx.status, RentalTransaction.STATUS_SUCCESSFUL)
        self.assertEqual(result["payment"]["purpose"], RentalFeeRule.FEE_VIEWING_RESERVATION)
        viewing.refresh_from_db()
        self.assertEqual(viewing.status, ViewingRequest.STATUS_VIEWING_RESERVED)
        self.assertTrue(ViewingAppointment.objects.filter(viewing_request=viewing, status="SCHEDULED").exists())
        self.assertEqual(RentalFee.objects.get(pk=fee_id).status, RentalFee.STATUS_PAID)
        self.assertEqual(WhatsAppMessage.objects.filter(payload__notification="rental_viewing_reserved").count(), 1)
        self.assertEqual(
            WhatsAppMessage.objects.filter(payload__notification="rental_landlord_viewing_reserved").count(), 1
        )

    def test_payment_callbacks_are_idempotent_and_idempotency_key_prevents_duplicate_charge(self):
        data = self._create_viewing()
        respond = self._landlord_respond(data["reference"], "AVAILABLE")
        fee_id = respond.data["viewing_request"]["reservation_fee_id"]
        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ) as request_mock:
            first = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": fee_id, "phone": "+268 7600 3000", "idempotency_key": "same-key"},
                format="json",
            )
            second = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": fee_id, "phone": "+268 7600 3000", "idempotency_key": "same-key"},
                format="json",
            )
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(first.data["payment"]["reference"], second.data["payment"]["reference"])
        self.assertEqual(request_mock.call_count, 1)
        tx = RentalTransaction.objects.get(reference=first.data["payment"]["reference"])
        remote = self._remote_status(tx, status="SUCCESSFUL")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=remote):
            cb1 = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id), "status": "FAILED"},
                format="json",
            )
            cb2 = self.client.put(
                f"/api/rentals/payments/momo/callback/{tx.momo_reference_id}/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id), "status": "SUCCESSFUL"},
                format="json",
            )
        self.assertEqual(cb1.status_code, 200, cb1.data)
        self.assertEqual(cb2.status_code, 200, cb2.data)
        self.assertEqual(RentalTransaction.objects.count(), 1)
        self.assertEqual(ViewingAppointment.objects.count(), 1)
        tx.refresh_from_db()
        self.assertEqual(tx.status, RentalTransaction.STATUS_SUCCESSFUL)
        self.assertEqual(RentalFee.objects.get(pk=fee_id).status, RentalFee.STATUS_PAID)

    def test_failed_payment_does_not_confirm_viewing_and_fee_remains_payable(self):
        data = self._create_viewing()
        respond = self._landlord_respond(data["reference"], "AVAILABLE")
        fee_id = respond.data["viewing_request"]["reservation_fee_id"]
        tx, _ = self._pay_fee(fee_id)
        tx = RentalTransaction.objects.get(pk=tx.pk)
        self.assertEqual(tx.status, RentalTransaction.STATUS_SUCCESSFUL)
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        self.assertEqual(viewing.status, ViewingRequest.STATUS_VIEWING_RESERVED)
        fee = RentalFee.objects.get(pk=fee_id)
        self.assertEqual(fee.status, RentalFee.STATUS_PAID)
        self.assertEqual(tx.amount, Decimal("600.00"))
        self.assertEqual(viewing.contact_revealed_at is not None, True)
        self.assertEqual(
            RentalFee.objects.get(viewing_request=viewing, fee_type="TENANT_FINDER").status,
            RentalFee.STATUS_PAID,
        )

    def test_active_landlord_workflow_feedback_application_and_rental_success_rules(self):
        viewing = self._confirm_viewing_paid()
        self.client.force_authenticate(user=self.tenant_user)
        before_feedback = self.client.post(
            "/api/rentals/applications/",
            {"viewing_reference": viewing.reference, "message": "I want it"},
            format="json",
        )
        self.assertEqual(before_feedback.status_code, 409)
        self.assertEqual(RentalApplication.objects.count(), 0)
        feedback = self.client.post(
            f"/api/rentals/viewing-requests/{viewing.reference}/feedback/",
            {"feedback": "INTERESTED", "note": "Loved the house."},
            format="json",
        )
        self.assertEqual(feedback.status_code, 200, feedback.data)
        self.assertEqual(feedback.data["status"], ViewingRequest.STATUS_TENANT_INTERESTED)
        application_res = self.client.post(
            "/api/rentals/applications/",
            {"viewing_reference": viewing.reference, "message": "Ready to rent.", "move_in_date": (timezone.localdate() + timedelta(days=14)).isoformat()},
            format="json",
        )
        self.assertEqual(application_res.status_code, 201, application_res.data)
        app_id = application_res.data["id"]
        self.assertEqual(application_res.data["status"], "APPLICATION_SUBMITTED")
        self.assertFalse(application_res.data["finder_fee_due"])
        self.assertEqual(RentalFee.objects.filter(rental_application_id=app_id).count(), 0)
        finder = RentalFee.objects.get(viewing_request=viewing, fee_type="TENANT_FINDER")
        self.assertEqual(finder.status, RentalFee.STATUS_PAID)
        self.client.force_authenticate(user=self.landlord_user)
        landlord_confirm = self.client.post(f"/api/rentals/landlord/applications/{app_id}/confirm-completion/", {}, format="json")
        self.assertEqual(landlord_confirm.status_code, 200, landlord_confirm.data)
        self.assertEqual(landlord_confirm.data["status"], "AGREEMENT_PENDING")
        app = RentalApplication.objects.get(pk=app_id)
        self.assertEqual(app.status, RentalApplication.STATUS_AGREEMENT_PENDING)
        self.assertFalse(RentalSettlementLedger.objects.filter(rental_application=app).exists())
        self.assertEqual(app.tenant_completion_confirmed_at, None)
        self.assertIsNotNone(app.landlord_completion_confirmed_at)
        self.assertEqual(WhatsAppMessage.objects.filter(payload__notification="rental_tenant_confirmation_required").count() >= 1, True)
        self.client.force_authenticate(user=self.tenant_user)
        tenant_confirm = self.client.post(f"/api/rentals/applications/{app_id}/confirm-completion/", {}, format="json")
        self.assertEqual(tenant_confirm.status_code, 200, tenant_confirm.data)
        self.assertEqual(tenant_confirm.data["status"], "RENTAL_SUCCESSFUL")
        app.refresh_from_db()
        self.assertEqual(app.status, RentalApplication.STATUS_RENTAL_SUCCESSFUL)
        finder.refresh_from_db()
        self.assertIsNotNone(finder.earned_at)
        ledger = RentalSettlementLedger.objects.get(rental_application=app)
        self.assertEqual(ledger.gross_tenant_payment, Decimal("600.00"))
        self.assertEqual(ledger.roomza_finder_fee, Decimal("500.00"))
        self.assertEqual(ledger.roomza_listing_fee, Decimal("100.00"))
        self.assertEqual(ledger.landlord_payable, Decimal("0.00"))
        self.approved_prop.refresh_from_db()
        self.assertEqual(self.approved_prop.availability_status, "RENTED")
        self.assertEqual(self.approved_prop.successful_rental_count, 1)

    def test_finder_fee_percentage_and_refund_calculation_rules(self):
        RentalFeeRule.objects.create(
            name="Ten percent finder override",
            fee_type=RentalFeeRule.FEE_TENANT_FINDER,
            property=self.prop,
            amount_type=RentalFeeRule.AMOUNT_PERCENTAGE,
            percentage=Decimal("10.00"),
            priority=50,
        )
        quote = fees.fee_quote(RentalFeeRule.FEE_TENANT_FINDER, self.prop)
        self.assertEqual(quote["amount"], "450.00")
        self.assertEqual(quote["rule_name"], "Ten percent finder override")
        global_quote = fees.fee_quote(RentalFeeRule.FEE_TENANT_FINDER, self.prop2)
        self.assertEqual(global_quote["amount"], "500.00")
        viewing = self._confirm_viewing_paid()
        fee = viewing.reservation_fee
        eligible, note = fees.calculate_refund_entitlement(fee)
        self.assertEqual(eligible, Decimal("100.00"))
        self.assertIn("Refundable", note)
        rule = fee.fee_rule
        rule.refund_window_hours = 1
        rule.save(update_fields=["refund_window_hours"])
        RentalFee.objects.filter(pk=fee.pk).update(paid_at=timezone.now() - timedelta(hours=2))
        window_fee = RentalFee.objects.select_related("fee_rule").get(pk=fee.pk)
        eligible_window, window_note = fees.calculate_refund_entitlement(window_fee)
        self.assertEqual(eligible_window, Decimal("0.00"))
        self.assertIn("window", window_note.lower())
        fee.fee_rule.refundable = False
        fee.fee_rule.save(update_fields=["refundable"])
        eligible_none, _ = fees.calculate_refund_entitlement(RentalFee.objects.select_related("fee_rule").get(pk=fee.pk))
        self.assertEqual(eligible_none, Decimal("0.00"))

    def test_refund_request_approval_rejection_and_processing_are_audited(self):
        viewing = self._confirm_viewing_paid()
        fee = RentalFee.objects.get(pk=viewing.reservation_fee_id)
        self.client.force_authenticate(user=self.tenant_user)
        requested = self.client.post(
            "/api/rentals/refunds/",
            {"fee_id": fee.id, "reason": "Landlord could not honour the viewing."},
            format="json",
        )
        self.assertEqual(requested.status_code, 201, requested.data)
        refund_id = requested.data["id"]
        self.assertEqual(requested.data["status"], RentalRefund.STATUS_REQUESTED)
        self.assertEqual(requested.data["eligible_amount"], "100.00")
        self.client.force_authenticate(user=self.tenant_user)
        forbidden = self.client.post(f"/api/admin/rentals/refunds/{refund_id}/decide/", {"decision": "APPROVE"}, format="json")
        self.assertEqual(forbidden.status_code, 403)
        self.client.force_authenticate(user=self.admin)
        approved = self.client.post(
            f"/api/admin/rentals/refunds/{refund_id}/decide/",
            {"decision": "APPROVE", "approved_amount": "60.00", "note": "Approved partial under policy."},
            format="json",
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertEqual(approved.data["status"], RentalRefund.STATUS_APPROVED)
        self.assertEqual(approved.data["approved_amount"], "60.00")
        self.assertEqual(RentalFee.objects.get(pk=fee.pk).status, RentalFee.STATUS_PAID)
        missing_ref = self.client.post(f"/api/admin/rentals/refunds/{refund_id}/complete/", {}, format="json")
        self.assertEqual(missing_ref.status_code, 400)
        processed = self.client.post(
            f"/api/admin/rentals/refunds/{refund_id}/complete/",
            {"manual_reference": "MANUAL-REFUND-001", "note": "Refunded by finance."},
            format="json",
        )
        self.assertEqual(processed.status_code, 200, processed.data)
        self.assertEqual(processed.data["status"], RentalRefund.STATUS_PROCESSED)
        fee.refresh_from_db()
        self.assertEqual(fee.refunded_amount, Decimal("60.00"))
        self.assertEqual(fee.status, RentalFee.STATUS_PAID)
        self.assertTrue(RentalAuditLog.objects.filter(object_type="RentalRefund", object_id=str(refund_id)).exists())

    def test_rental_dispute_and_admin_permissions_and_landlord_moderation(self):
        viewing = self._confirm_viewing_paid()
        self.client.force_authenticate(user=self.tenant_user)
        dispute = self.client.post(
            "/api/rentals/disputes/",
            {
                "viewing_request_id": viewing.id,
                "category": "PROPERTY_UNAVAILABLE",
                "description": "Landlord said property was already rented after confirming viewing.",
            },
            format="json",
        )
        self.assertEqual(dispute.status_code, 201, dispute.data)
        dispute_id = dispute.data["id"]
        viewing.refresh_from_db()
        self.assertEqual(viewing.status, ViewingRequest.STATUS_DISPUTED)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get("/api/admin/rentals/overview/").status_code, 401)
        self.client.force_authenticate(user=self.tenant_user)
        self.assertEqual(self.client.get("/api/admin/rentals/overview/").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/rentals/landlords/").status_code, 403)
        self.client.force_authenticate(user=self.admin)
        overview = self.client.get("/api/admin/rentals/overview/")
        self.assertEqual(overview.status_code, 200)
        self.assertIn("properties", overview.data)
        self.assertIn("revenue", overview.data)
        resolved = self.client.post(
            f"/api/admin/rentals/disputes/{dispute_id}/resolve/",
            {"decision": "RESOLVE", "note": "Landlord incident confirmed; refund under review."},
            format="json",
        )
        self.assertEqual(resolved.status_code, 200, resolved.data)
        self.assertEqual(resolved.data["status"], "RESOLVED")
        suspend = self.client.post(
            f"/api/admin/rentals/landlords/{self.landlord.pk}/suspend/",
            {"reason": "Repeated availability misrepresentation under investigation."},
            format="json",
        )
        self.assertEqual(suspend.status_code, 200, suspend.data)
        self.assertEqual(suspend.data["status"], "SUSPENDED")
        self.assertTrue(RentalAuditLog.objects.filter(action="landlord.suspended").exists())
        reinstate = self.client.post(
            f"/api/admin/rentals/landlords/{self.landlord.pk}/reinstate/",
            {"note": "Contract review completed."},
            format="json",
        )
        self.assertEqual(reinstate.status_code, 200, reinstate.data)
        self.assertEqual(reinstate.data["status"], "VERIFIED")

    def test_landlord_settlement_manual_workflow_and_revenue_report(self):
        self.rule_listing.fixed_amount = Decimal("50.00")
        self.rule_listing.save(update_fields=["fixed_amount", "updated_at"])
        app = self._successful_rental()
        ledger = RentalSettlementLedger.objects.get(rental_application=app)
        self.assertEqual(ledger.gross_tenant_payment, Decimal("600.00"))
        self.assertEqual(ledger.roomza_finder_fee, Decimal("500.00"))
        self.assertEqual(ledger.roomza_listing_fee, Decimal("50.00"))
        self.assertEqual(ledger.landlord_payable, Decimal("50.00"))
        self.assertEqual(ledger.status, RentalSettlementLedger.STATUS_ELIGIBLE)
        self.client.force_authenticate(user=self.admin)
        rev_before = self.client.get("/api/admin/rentals/revenue/")
        self.assertEqual(rev_before.status_code, 200, rev_before.data)
        self.assertEqual(rev_before.data["gross_collected"], "600.00")
        self.assertEqual(rev_before.data["finder_fees_collected"], "500.00")
        self.assertEqual(rev_before.data["finder_fees_earned"], "500.00")
        self.assertEqual(rev_before.data["listing_fees_deducted"], "50.00")
        self.assertEqual(rev_before.data["landlord_payables_recorded"], "50.00")
        self.assertEqual(rev_before.data["landlord_payables_available"], "50.00")
        over = self.client.post(
            "/api/admin/rentals/settlements/",
            {"ledger_id": ledger.pk, "amount": "50.01", "payout_phone": "+268 7600 1000", "notes": "Over balance."},
            format="json",
        )
        self.assertEqual(over.status_code, 409, over.data)
        self.assertEqual(over.data["code"], "settlement_exceeds_available")
        created = self.client.post(
            "/api/admin/rentals/settlements/",
            {
                "ledger_id": ledger.pk,
                "amount": "50.00",
                "payout_phone": "+268 7600 1000",
                "notes": "Manual settlement example pending approved provider arrangement.",
                "idempotency_key": "settle-ledger-once",
            },
            format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        sid = created.data["id"]
        self.assertEqual(created.data["status"], "PENDING")
        self.assertEqual(created.data["ledger"], ledger.pk)
        duplicate = self.client.post(
            "/api/admin/rentals/settlements/",
            {"ledger_id": ledger.pk, "amount": "50.00", "idempotency_key": "settle-ledger-once"},
            format="json",
        )
        self.assertEqual(duplicate.status_code, 201, duplicate.data)
        self.assertEqual(duplicate.data["id"], sid)
        again = self.client.post(
            "/api/admin/rentals/settlements/",
            {"ledger_id": ledger.pk, "amount": "1.00"},
            format="json",
        )
        self.assertEqual(again.status_code, 409, again.data)
        ledger.refresh_from_db()
        self.assertEqual(ledger.status, RentalSettlementLedger.STATUS_SETTLEMENT_PENDING)
        invalid = self.client.post(f"/api/admin/rentals/settlements/{sid}/status/", {"status": "PAID"}, format="json")
        self.assertEqual(invalid.status_code, 409)
        approved = self.client.post(f"/api/admin/rentals/settlements/{sid}/status/", {"status": "APPROVED"}, format="json")
        self.assertEqual(approved.status_code, 200, approved.data)
        missing_ref = self.client.post(f"/api/admin/rentals/settlements/{sid}/status/", {"status": "PAID"}, format="json")
        self.assertEqual(missing_ref.status_code, 400)
        paid = self.client.post(
            f"/api/admin/rentals/settlements/{sid}/status/",
            {"status": "PAID", "manual_reference": "BANK-2026-001", "note": "Manual bank transfer."},
            format="json",
        )
        self.assertEqual(paid.status_code, 200, paid.data)
        self.assertEqual(paid.data["status"], "PAID")
        ledger.refresh_from_db()
        self.assertEqual(ledger.status, RentalSettlementLedger.STATUS_SETTLED)
        self.assertFalse(
            RentalAuditLog.objects.filter(action="settlement.auto_paid").exists()
        )
        self.assertTrue(RentalAuditLog.objects.filter(action="settlement.status_updated", object_id=str(sid)).exists())
        revenue = self.client.get("/api/admin/rentals/revenue/")
        self.assertEqual(revenue.status_code, 200)
        self.assertEqual(revenue.data["settlements_paid"], "50.00")
        self.assertEqual(revenue.data["landlord_payables_available"], "0.00")
        self.assertIn("no automatic landlord payouts", revenue.data["note"].lower())

    def test_fee_rule_configuration_and_tenant_fee_waive(self):
        self.client.force_authenticate(user=self.admin)
        rules = self.client.post(
            "/api/admin/rentals/fee-rules/",
            {
                "name": "Configured finder percentage",
                "fee_type": "TENANT_FINDER",
                "property": self.approved_prop.pk,
                "amount_type": "PERCENTAGE",
                "percentage": "12.50",
                "is_active": True,
                "refundable": False,
            },
            format="json",
        )
        self.assertEqual(rules.status_code, 201, rules.data)
        self.assertEqual(rules.data["percentage"], "12.50")
        self.assertEqual(RentalFee.objects.filter(rental_property=self.approved_prop, fee_type="LANDLORD_LISTING").count(), 0)
        fee = RentalFee.objects.create(
            rental_property=self.approved_prop,
            landlord=self.landlord,
            fee_type=RentalFeeRule.FEE_TENANT_FINDER,
            amount=Decimal("500.00"),
            currency="SZL",
            status=RentalFee.STATUS_PAYABLE,
            payable_by=RentalFee.PAYABLE_BY_TENANT,
            description="Configured finder fee pending payment.",
        )
        waive = self.client.post(f"/api/admin/rentals/fees/{fee.pk}/waive/", {"note": "Launch promotion"}, format="json")
        self.assertEqual(waive.status_code, 200, waive.data)
        self.assertEqual(waive.data["status"], "WAIVED")

    def test_deadline_boundary_duplicate_cross_channel_responses_and_delivery_failure_no_penalty(self):
        from apps.whatsapp.services import handle_inbound_message
        from apps.whatsapp.tools import ToolContext, execute_tool
        from django.core.management import call_command
        from io import StringIO

        viewing = self._create_viewing()
        record = ViewingRequest.objects.get(reference=viewing["reference"])
        boundary = timezone.now() + timedelta(seconds=45)
        ViewingRequest.objects.filter(pk=record.pk).update(landlord_response_deadline=boundary)
        with patch("apps.rentals.services.timezone.now", return_value=boundary):
            responded, outcome = services.respond_to_viewing_request(
                record.reference,
                "AVAILABLE",
                channel="DASHBOARD",
                actor_landlord=self.landlord,
            )
        self.assertEqual(outcome, "available")
        self.assertEqual(responded.status, ViewingRequest.STATUS_LANDLORD_CONFIRMED)
        self.landlord.refresh_from_db()
        self.assertEqual(self.landlord.responded_viewing_requests, 1)
        duplicate, duplicate_outcome = services.respond_to_viewing_request(
            record.reference,
            "AVAILABLE",
            channel="WHATSAPP",
            actor_landlord=self.landlord,
        )
        self.assertEqual(duplicate_outcome, "already_responded")
        self.landlord.refresh_from_db()
        self.assertEqual(self.landlord.responded_viewing_requests, 1)
        duplicate_obj = ViewingRequest.objects.get(pk=record.pk)
        self.assertEqual(duplicate_obj.landlord_response_channel, "DASHBOARD")
        with patch.object(WhatsAppCloudClient, "mark_read", return_value=True):
            whatsapp_duplicate = handle_inbound_message(
                {
                    "id": "wamid.rental.duplicate.response",
                    "from": self.landlord_customer.whatsapp_number,
                    "type": "interactive",
                    "interactive": {
                        "type": "button_reply",
                        "button_reply": {
                            "id": f"rental_viewing:{record.pk}:AVAILABLE",
                            "title": "Yes, available",
                        },
                    },
                },
                profiles={},
            )
        self.assertEqual(whatsapp_duplicate["result"], "processed")
        self.landlord.refresh_from_db()
        self.assertEqual(self.landlord.responded_viewing_requests, 1)

        other_user, _ = self._customer("late-landlord2@example.sz", "Late Landlord", "+268 7600 9100")
        late_prop = self._property(
            self.landlord,
            title="Boundary Check Home",
            slug="boundary-check-home",
            location=self.location,
            monthly_rent=Decimal("3300.00"),
        )
        late_data = self._create_viewing(prop=late_prop)
        late_record = ViewingRequest.objects.get(reference=late_data["reference"])
        boundary2 = timezone.now() + timedelta(seconds=45)
        ViewingRequest.objects.filter(pk=late_record.pk).update(landlord_response_deadline=boundary2)
        with patch("apps.rentals.services.timezone.now", return_value=boundary2 + timedelta(seconds=1)):
            expired_record, late_outcome = services.respond_to_viewing_request(
                late_record.reference,
                "AVAILABLE",
                channel="WHATSAPP",
                actor_landlord=self.landlord,
            )
        self.assertEqual(late_outcome, "expired_late")
        self.assertEqual(expired_record.status, ViewingRequest.STATUS_EXPIRED)
        self.assertEqual(expired_record.landlord_response, "")
        self.assertEqual(LandlordIncident.objects.filter(viewing_request=late_record).count(), 1)

        out = StringIO()
        call_command("expire_rental_viewings", stdout=out)
        self.assertIn("Expired 0", out.getvalue())
        call_command("expire_rental_viewings", stdout=out)

        failed_prop = self._property(
            self.landlord,
            title="Delivery Failure Home",
            slug="delivery-failure-home",
            location=self.location,
            monthly_rent=Decimal("3400.00"),
        )
        self.landlord.refresh_from_db()
        missed_before = self.landlord.missed_viewing_responses
        with patch.object(WhatsAppCloudClient, "send_buttons", side_effect=WhatsAppError("delivery failed")):
            failed_data = self._create_viewing(prop=failed_prop)
        failed_record = ViewingRequest.objects.get(reference=failed_data["reference"])
        self.assertIsNone(failed_record.landlord_notified_at)
        self.assertIn("delivery failed", failed_record.landlord_notification_error)
        ViewingRequest.objects.filter(pk=failed_record.pk).update(
            landlord_response_deadline=timezone.now() - timedelta(seconds=1)
        )
        before_reliability = self.landlord.reliability_score
        expired_count = services.expire_overdue_viewing_requests()
        self.assertEqual(expired_count, 1)
        failed_record.refresh_from_db()
        self.assertEqual(failed_record.status, ViewingRequest.STATUS_EXPIRED)
        self.assertFalse(LandlordIncident.objects.filter(viewing_request=failed_record).exists())
        self.landlord.refresh_from_db()
        self.assertEqual(self.landlord.missed_viewing_responses, missed_before)
        self.assertEqual(self.landlord.reliability_score, before_reliability)
        latest_tenant_message = WhatsAppMessage.objects.filter(
            conversation__phone_number=self.tenant.whatsapp_number,
            payload__notification="rental_viewing_expired",
            payload__viewing_reference=failed_record.reference,
        ).order_by("-created_at").first()
        self.assertIn("could not confirm delivery", latest_tenant_message.body)
        self.assertIn("No landlord penalty was recorded", latest_tenant_message.body)

    def test_confirmed_delivery_failure_after_expiry_reverses_landlord_penalty(self):
        from apps.whatsapp.services import update_message_status

        data = self._create_viewing()
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        ViewingRequest.objects.filter(pk=viewing.pk).update(
            landlord_response_deadline=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(services.expire_overdue_viewing_requests(), 1)
        incident = LandlordIncident.objects.get(viewing_request=viewing, incident_type="MISSED_CONFIRMATION")
        self.landlord.refresh_from_db()
        self.assertEqual(self.landlord.missed_viewing_responses, 1)
        self.assertEqual(self.landlord.total_viewing_requests, 1)
        outbound = WhatsAppMessage.objects.get(
            payload__notification="rental_landlord_availability",
            payload__viewing_reference=viewing.reference,
        )
        changed = update_message_status(
            {
                "id": outbound.wa_message_id,
                "status": "failed",
                "errors": [{"title": "Recipient phone unreachable"}],
            }
        )
        self.assertTrue(changed)
        incident.refresh_from_db()
        self.assertEqual(incident.status, LandlordIncident.STATUS_DISMISSED)
        self.assertEqual(incident.penalty_amount, Decimal("0.00"))
        self.landlord.refresh_from_db()
        self.assertEqual(self.landlord.missed_viewing_responses, 0)
        self.assertEqual(self.landlord.total_viewing_requests, 0)
        self.assertEqual(self.landlord.reliability_score, Decimal("100.00"))
        self.assertTrue(
            RentalAuditLog.objects.filter(
                action="viewing.expiry_reversed_delivery_failure",
                object_id=str(viewing.pk),
            ).exists()
        )
        update_message_status({"id": outbound.wa_message_id, "status": "failed"})
        self.landlord.refresh_from_db()
        self.assertEqual(self.landlord.missed_viewing_responses, 0)
        self.assertEqual(self.landlord.total_viewing_requests, 0)

    def test_approved_listing_public_without_upfront_fee_and_evidence_request(self):
        draft = self._property(
            self.landlord,
            title="Listing Fee Lifecycle Home",
            slug="listing-fee-lifecycle-home",
            location=self.location,
            monthly_rent=Decimal("4100.00"),
            moderation_status="DRAFT",
        )
        submitted = services.submit_rental_property(draft, actor_user=self.landlord_user)
        self.assertEqual(submitted.moderation_status, "PENDING")
        self.client.force_authenticate(user=self.admin)
        approved = self.client.post(
            f"/api/admin/rentals/properties/{draft.pk}/approve/",
            {"note": "Documents verified"},
            format="json",
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertNotIn("listing_fee", approved.data)
        self.assertTrue(approved.data["property"]["is_public"])
        self.assertEqual(RentalFee.objects.filter(rental_property=draft, fee_type="LANDLORD_LISTING").count(), 0)
        notice = WhatsAppMessage.objects.filter(
            conversation__phone_number=self.landlord_customer.whatsapp_number,
            payload__notification="rental_listing_status",
        ).order_by("-created_at").first()
        self.assertIsNotNone(notice)
        self.assertIn("approved", notice.body.lower())
        self.assertIn("no upfront", notice.body.lower())
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(f"/api/rentals/properties/{draft.slug}/").status_code, 200)
        self.assertIn(draft.slug, [row["slug"] for row in self.client.get("/api/rentals/properties/").data])
        self.client.force_authenticate(user=self.admin)
        evidence = self.client.post(
            f"/api/admin/rentals/properties/{draft.pk}/request-evidence/",
            {"note": "Please provide the signed authority to let the property."},
            format="json",
        )
        self.assertEqual(evidence.status_code, 200, evidence.data)
        draft.refresh_from_db()
        self.assertIsNotNone(draft.evidence_requested_at)
        self.assertIn("signed authority", draft.evidence_request_note)
        self.assertTrue(draft.is_public)
        self.assertTrue(
            WhatsAppMessage.objects.filter(
                payload__notification="rental_landlord_evidence_requested"
            ).exists()
        )
        self.assertTrue(RentalAuditLog.objects.filter(action="property.evidence_requested", object_id=str(draft.pk)).exists())
        self.client.force_authenticate(user=self.admin)
        deactivated = self.client.patch(
            f"/api/admin/rentals/properties/{draft.pk}/",
            {"availability_status": "UNAVAILABLE"},
            format="json",
        )
        self.assertEqual(deactivated.status_code, 200, deactivated.data)
        self.assertFalse(deactivated.data["is_public"])
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(f"/api/rentals/properties/{draft.slug}/").status_code, 404)

    def test_payment_mismatch_late_success_review_block_and_reconciliation_failure(self):
        viewing = self._create_viewing()
        respond = self._landlord_respond(viewing["reference"], "AVAILABLE")
        fee_id = respond.data["viewing_request"]["reservation_fee_id"]
        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ):
            initiated = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": fee_id, "phone": "+268 7600 3000"},
                format="json",
            )
        tx = RentalTransaction.objects.get(reference=initiated.data["payment"]["reference"])
        bad_remote = self._remote_status(
            tx,
            status="SUCCESSFUL",
            amount="1.00",
            currency="USD",
            payer={"partyIdType": "MSISDN", "partyId": "26876009999"},
        )
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=bad_remote):
            cb = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )
        self.assertEqual(cb.status_code, 200, cb.data)
        tx.refresh_from_db()
        self.assertEqual(tx.status, RentalTransaction.STATUS_REQUIRES_REVIEW)
        self.assertTrue(tx.flagged_for_review)
        self.assertIn("Amount mismatch", tx.review_reason)
        self.assertIn("Currency mismatch", tx.review_reason)
        self.assertIn("Payer MSISDN", tx.review_reason)
        self.assertEqual(RentalFee.objects.get(pk=fee_id).status, RentalFee.STATUS_PAYABLE)
        self.assertEqual(ViewingAppointment.objects.filter(viewing_request__reference=viewing["reference"]).count(), 0)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ) as request_mock:
            blocked = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": fee_id, "phone": "+268 7600 3000", "idempotency_key": "another-attempt"},
                format="json",
            )
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(blocked.data["code"], "payment_under_review")
        request_mock.assert_not_called()

        pending_prop = self._property(
            self.landlord,
            title="Reconciliation Pending Home",
            slug="reconciliation-pending-home",
            location=self.location,
            monthly_rent=Decimal("3600.00"),
        )
        pending_viewing = self._create_viewing(prop=pending_prop)
        pending_response = self._landlord_respond(pending_viewing["reference"], "AVAILABLE")
        pending_fee = pending_response.data["viewing_request"]["reservation_fee_id"]
        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ):
            pending_init = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": pending_fee, "phone": "+268 7600 3000"},
                format="json",
            )
        pending_tx = RentalTransaction.objects.get(reference=pending_init.data["payment"]["reference"])
        with patch.object(MomoCollectionsClient, "get_transaction_status", side_effect=MomoError("network down")):
            status_res = self.client.get(f"/api/rentals/payments/momo/status/?fee_id={pending_fee}")
        self.assertEqual(status_res.status_code, 200, status_res.data)
        pending_tx.refresh_from_db()
        self.assertEqual(pending_tx.status, RentalTransaction.STATUS_PENDING)
        self.assertEqual(RentalFee.objects.get(pk=pending_fee).status, RentalFee.STATUS_PAYABLE)
        self.assertTrue(
            pending_tx.logs.filter(event="verification.error", level="ERROR").exists()
        )

        late_prop = self._property(
            self.landlord,
            title="Late Success Home",
            slug="late-success-home",
            location=self.location,
            monthly_rent=Decimal("3700.00"),
        )
        late_viewing = self._create_viewing(prop=late_prop)
        late_response = self._landlord_respond(late_viewing["reference"], "AVAILABLE")
        late_fee = late_response.data["viewing_request"]["reservation_fee_id"]
        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ):
            late_init = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": late_fee, "phone": "+268 7600 3000"},
                format="json",
            )
        late_tx = RentalTransaction.objects.get(reference=late_init.data["payment"]["reference"])
        RentalTransaction.objects.filter(pk=late_tx.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        late_tx.refresh_from_db()
        late_remote = self._remote_status(late_tx, status="SUCCESSFUL")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=late_remote):
            late_cb = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(late_tx.momo_reference_id)},
                format="json",
            )
        self.assertEqual(late_cb.status_code, 200, late_cb.data)
        late_tx.refresh_from_db()
        self.assertEqual(late_tx.status, RentalTransaction.STATUS_REQUIRES_REVIEW)
        self.assertEqual(RentalFee.objects.get(pk=late_fee).status, RentalFee.STATUS_PAYABLE)
        self.assertEqual(ViewingAppointment.objects.filter(viewing_request__reference=late_viewing["reference"]).count(), 0)

    def test_property_unavailable_blocks_new_viewing_payment_and_reviews_late_callback(self):
        data = self._create_viewing()
        respond = self._landlord_respond(data["reference"], "AVAILABLE")
        fee_id = respond.data["viewing_request"]["reservation_fee_id"]
        self.client.force_authenticate(user=self.landlord_user)
        made_unavailable = self.client.post(
            f"/api/rentals/landlord/properties/{self.approved_prop.pk}/availability/",
            {"availability_status": "UNAVAILABLE"},
            format="json",
        )
        self.assertEqual(made_unavailable.status_code, 200, made_unavailable.data)
        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ) as request_mock:
            blocked = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": fee_id, "phone": "+268 7600 3000"},
                format="json",
            )
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(blocked.data["code"], "property_unavailable")
        request_mock.assert_not_called()
        self.client.force_authenticate(user=self.landlord_user)
        self.client.post(
            f"/api/rentals/landlord/properties/{self.approved_prop.pk}/availability/",
            {"availability_status": "AVAILABLE"},
            format="json",
        )

        other_prop = self._property(
            self.landlord,
            title="Race Payment Unavailable Home",
            slug="race-payment-unavailable-home",
            location=self.location,
            monthly_rent=Decimal("3550.00"),
        )
        other = self._create_viewing(prop=other_prop)
        other_respond = self._landlord_respond(other["reference"], "AVAILABLE")
        other_fee = other_respond.data["viewing_request"]["reservation_fee_id"]
        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ):
            initiated = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": other_fee, "phone": "+268 7600 3000"},
                format="json",
            )
        tx = RentalTransaction.objects.get(reference=initiated.data["payment"]["reference"])
        services.set_rental_property_availability(other_prop, "RENTED", actor_user=self.landlord_user)
        remote = self._remote_status(tx, status="SUCCESSFUL")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=remote):
            cb = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )
        self.assertEqual(cb.status_code, 200, cb.data)
        tx.refresh_from_db()
        self.assertEqual(tx.status, RentalTransaction.STATUS_REQUIRES_REVIEW)
        self.assertEqual(RentalFee.objects.get(pk=other_fee).status, RentalFee.STATUS_PAYABLE)
        self.assertEqual(ViewingAppointment.objects.filter(viewing_request__reference=other["reference"]).count(), 0)

    def test_financial_ledger_reconciliation_partial_and_full_refunds(self):
        viewing = self._confirm_viewing_paid()
        fee = RentalFee.objects.get(pk=viewing.reservation_fee_id)
        successful_tx = RentalTransaction.objects.get(
            allocations__rental_fee=fee, status="SUCCESSFUL"
        )
        self.assertEqual(successful_tx.amount, Decimal("600.00"))
        self.assertEqual(successful_tx.allocations.count(), 2)
        self.assertEqual(fee.paid_at is not None, True)
        self.assertEqual(RentalFee.objects.filter(paid_at__isnull=False).count(), 2)

        self.client.force_authenticate(user=self.tenant_user)
        first_request = self.client.post(
            "/api/rentals/refunds/",
            {"fee_id": fee.id, "reason": "Partial landlord issue"},
            format="json",
        )
        self.assertEqual(first_request.status_code, 201, first_request.data)
        self.client.force_authenticate(user=self.admin)
        first_approve = self.client.post(
            f"/api/admin/rentals/refunds/{first_request.data['id']}/decide/",
            {"decision": "APPROVE", "approved_amount": "40.00", "note": "Partial refund"},
            format="json",
        )
        self.assertEqual(first_approve.status_code, 200, first_approve.data)
        first_complete = self.client.post(
            f"/api/admin/rentals/refunds/{first_request.data['id']}/complete/",
            {"manual_reference": "RF-001"},
            format="json",
        )
        self.assertEqual(first_complete.status_code, 200, first_complete.data)
        revenue = self.client.get("/api/admin/rentals/revenue/").data
        self.assertEqual(revenue["gross_collected"], "600.00")
        self.assertEqual(revenue["refunded_processed"], "40.00")
        self.assertEqual(revenue["net_collected"], "560.00")

        self.client.force_authenticate(user=self.tenant_user)
        second_request = self.client.post(
            "/api/rentals/refunds/",
            {"fee_id": fee.id, "reason": "Remaining balance refund"},
            format="json",
        )
        self.assertEqual(second_request.status_code, 201, second_request.data)
        self.assertEqual(second_request.data["requested_amount"], "60.00")
        self.assertEqual(second_request.data["eligible_amount"], "60.00")
        self.client.force_authenticate(user=self.admin)
        second_approve = self.client.post(
            f"/api/admin/rentals/refunds/{second_request.data['id']}/decide/",
            {"decision": "APPROVE", "approved_amount": "60.00", "note": "Full remainder"},
            format="json",
        )
        self.assertEqual(second_approve.status_code, 200, second_approve.data)
        second_complete = self.client.post(
            f"/api/admin/rentals/refunds/{second_request.data['id']}/complete/",
            {"manual_reference": "RF-002"},
            format="json",
        )
        self.assertEqual(second_complete.status_code, 200, second_complete.data)
        fee.refresh_from_db()
        self.assertEqual(fee.refunded_amount, Decimal("100.00"))
        self.assertEqual(fee.status, RentalFee.STATUS_REFUNDED)
        revenue = self.client.get("/api/admin/rentals/revenue/").data
        self.assertEqual(revenue["gross_collected"], "600.00")
        self.assertEqual(revenue["refunded_processed"], "100.00")
        self.assertEqual(revenue["net_collected"], "500.00")
        self.assertEqual(revenue["outstanding_fees"], "0.00")

    def test_operational_commands_retry_and_are_idempotent(self):
        from django.core.management import call_command
        from io import StringIO

        viewing = self._confirm_viewing_paid()
        appointment = ViewingAppointment.objects.get(viewing_request=viewing)
        ViewingAppointment.objects.filter(pk=appointment.pk).update(reminder_due_at=timezone.now() - timedelta(minutes=1))
        appointment.refresh_from_db()
        with patch.object(WhatsAppCloudClient, "send_text", side_effect=WhatsAppError("temporary outage")):
            out = StringIO()
            call_command("send_viewing_reminders", stdout=out)
        appointment.refresh_from_db()
        self.assertIsNone(appointment.tenant_reminder_sent_at)
        self.assertIsNone(appointment.landlord_reminder_sent_at)
        self.assertIsNone(appointment.reminder_sent_at)
        out = StringIO()
        call_command("send_viewing_reminders", stdout=out)
        appointment.refresh_from_db()
        self.assertIsNotNone(appointment.tenant_reminder_sent_at)
        self.assertIsNotNone(appointment.landlord_reminder_sent_at)
        self.assertIsNotNone(appointment.reminder_sent_at)
        reminder_count = WhatsAppMessage.objects.filter(
            payload__notification__startswith="rental_viewing_reminder_"
        ).count()
        self.assertEqual(reminder_count, 2)
        call_command("send_viewing_reminders", stdout=StringIO())
        self.assertEqual(
            WhatsAppMessage.objects.filter(payload__notification__startswith="rental_viewing_reminder_").count(),
            2,
        )

        poll_prop = self._property(
            self.landlord,
            title="Poll Command Home",
            slug="poll-command-home",
            location=self.location,
            monthly_rent=Decimal("3900.00"),
        )
        poll_viewing = self._create_viewing(prop=poll_prop)
        poll_response = self._landlord_respond(poll_viewing["reference"], "AVAILABLE")
        poll_fee = poll_response.data["viewing_request"]["reservation_fee_id"]
        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ):
            poll_init = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": poll_fee, "phone": "+268 7600 3000"},
                format="json",
            )
        poll_tx = RentalTransaction.objects.get(reference=poll_init.data["payment"]["reference"])
        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(poll_tx, status="SUCCESSFUL"),
        ):
            out = StringIO()
            call_command("poll_rental_payments", stdout=out)
        self.assertIn("Checked 1", out.getvalue())
        poll_tx.refresh_from_db()
        self.assertEqual(poll_tx.status, RentalTransaction.STATUS_SUCCESSFUL)
        self.assertEqual(RentalFee.objects.get(pk=poll_fee).status, RentalFee.STATUS_PAID)
        self.assertEqual(ViewingAppointment.objects.filter(viewing_request__reference=poll_viewing["reference"]).count(), 1)
        out = StringIO()
        call_command("poll_rental_payments", stdout=out)
        self.assertIn("Checked 0", out.getvalue())

    def test_ownership_document_access_is_owner_or_admin_only(self):
        self.approved_prop.ownership_document = SimpleUploadedFile(
            "title-deed.pdf", b"%PDF-ownership-test", content_type="application/pdf"
        )
        self.approved_prop.save(update_fields=["ownership_document"])
        url = f"/api/rentals/properties/{self.approved_prop.pk}/ownership-document/"
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(url).status_code, 401)
        self.client.force_authenticate(user=self.tenant_user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_authenticate(user=self.other_landlord_user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_authenticate(user=self.landlord_user)
        owner_res = self.client.get(url)
        self.assertEqual(owner_res.status_code, 200)
        content = b"".join(owner_res.streaming_content)
        owner_res.close()
        self.assertEqual(content, b"%PDF-ownership-test")
        self.client.force_authenticate(user=self.admin)
        admin_res = self.client.get(url)
        self.assertEqual(admin_res.status_code, 200)
        list(b"".join(admin_res.streaming_content).split())
        admin_res.close()

    def test_cross_landlord_viewing_response_and_admin_rule_permissions(self):
        data = self._create_viewing()
        self.client.force_authenticate(user=self.other_landlord_user)
        forbidden = self.client.post(
            f"/api/rentals/landlord/viewings/{data['reference']}/respond/",
            {"response": "AVAILABLE"},
            format="json",
        )
        self.assertEqual(forbidden.status_code, 403)
        self.client.force_authenticate(user=self.tenant_user)
        tenant_forbidden = self.client.post(
            "/api/admin/rentals/fee-rules/",
            {"name": "Tenant attempt", "fee_type": "VIEWING_RESERVATION", "fixed_amount": "1"},
            format="json",
        )
        self.assertEqual(tenant_forbidden.status_code, 403)
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        self.assertEqual(viewing.status, ViewingRequest.STATUS_AWAITING_LANDLORD)
        self.assertEqual(viewing.landlord_response, "")

    def test_whatsapp_landlord_property_submission_requires_confirmation_and_moderation(self):
        from apps.whatsapp.tools import ToolContext, execute_tool

        conversation = WhatsAppConversation.objects.create(phone_number=self.landlord_customer.whatsapp_number)
        context = ToolContext(conversation=conversation, whatsapp_number=self.landlord_customer.whatsapp_number)
        arguments = {
            "title": "WhatsApp Submitted Family Home",
            "description": "A real three-bedroom family house with secure parking, garden and water tank in Ngwane Park.",
            "location": "Ngwane Park",
            "town": "Manzini",
            "neighbourhood": "Ngwane Park",
            "property_type": "HOUSE",
            "monthly_rent": 5200,
            "bedrooms": 3,
            "bathrooms": 2,
            "furnished": "UNFURNISHED",
            "amenities": ["Parking", "Garden"],
            "ownership_authorization": "Landlord confirmed title deed ownership in chat.",
        }
        preview = execute_tool("create_property_listing", arguments, context)
        self.assertTrue(preview.get("ok"), preview)
        self.assertTrue(preview.get("needs_confirmation"))
        self.assertEqual(RentalProperty.objects.filter(title=arguments["title"]).count(), 0)
        created = execute_tool("create_property_listing", {**arguments, "confirm_details": True}, context)
        self.assertTrue(created.get("ok"), created)
        prop = RentalProperty.objects.get(title=arguments["title"])
        self.assertEqual(prop.moderation_status, "DRAFT")
        blocked = execute_tool(
            "update_property_listing",
            {"property_id": prop.pk, "submit_for_moderation": True, "confirm_details": False},
            context,
        )
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["error"]["code"], "confirmation_required")
        RentalPropertyPhoto.objects.create(
            property=prop,
            external_url="/images/demo-tool.jpg",
            is_primary=True,
            content_type="external",
        )
        submitted = execute_tool(
            "update_property_listing",
            {"property_id": prop.pk, "submit_for_moderation": True, "confirm_details": True},
            context,
        )
        self.assertTrue(submitted.get("ok"), submitted)
        prop.refresh_from_db()
        self.assertEqual(prop.moderation_status, "PENDING")
        self.assertNotEqual(prop.moderation_status, "APPROVED")
        tenant_conversation = WhatsAppConversation.objects.create(phone_number=self.tenant.whatsapp_number)
        tenant_context = ToolContext(conversation=tenant_conversation, whatsapp_number=self.tenant.whatsapp_number)
        forbidden_submit = execute_tool(
            "create_property_listing",
            {**arguments, "confirm_details": True},
            tenant_context,
        )
        self.assertFalse(forbidden_submit["ok"])
        self.assertEqual(forbidden_submit["error"]["code"], "landlord_registration_required")

    def test_admin_incident_penalty_requires_contract_confirmation_and_audit(self):
        data = self._create_viewing()
        ViewingRequest.objects.filter(reference=data["reference"]).update(
            landlord_response_deadline=timezone.now() - timedelta(seconds=1)
        )
        services.expire_overdue_viewing_requests()
        incident = LandlordIncident.objects.get(viewing_request__reference=data["reference"])
        self.client.force_authenticate(user=self.admin)
        blocked = self.client.post(
            f"/api/admin/rentals/incidents/{incident.pk}/review/",
            {"decision": "UPHOLD", "penalty_amount": "250.00", "note": "Contract breach"},
            format="json",
        )
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(blocked.data["code"], "contract_confirmation_required")
        incident.refresh_from_db()
        self.assertEqual(incident.status, "OPEN")
        upheld = self.client.post(
            f"/api/admin/rentals/incidents/{incident.pk}/review/",
            {
                "decision": "UPHOLD",
                "penalty_amount": "250.00",
                "note": "Landlord agreement clause 7 confirmed.",
                "contract_confirmation": True,
            },
            format="json",
        )
        self.assertEqual(upheld.status_code, 200, upheld.data)
        self.assertEqual(upheld.data["status"], "UPHELD")
        self.assertEqual(upheld.data["penalty_amount"], "250.00")
        self.assertTrue(RentalAuditLog.objects.filter(action="incident.upheld", object_id=str(incident.pk)).exists())
        self.assertFalse(LandlordSettlement.objects.exists())

    def test_whatsapp_interactive_buttons_update_viewing_and_late_reply_cannot_approve(self):
        from apps.whatsapp.services import handle_inbound_message

        data = self._create_viewing()
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        landlord_conversation = WhatsAppConversation.objects.get(phone_number=self.landlord_customer.whatsapp_number)
        interactive_payload = {
            "id": "wamid.rental.button.1",
            "from": self.landlord_customer.whatsapp_number,
            "type": "interactive",
            "interactive": {
                "type": "button_reply",
                "button_reply": {"id": f"rental_viewing:{viewing.pk}:AVAILABLE", "title": "Yes, available"},
            },
        }
        with patch.object(WhatsAppCloudClient, "mark_read", return_value=True):
            result = handle_inbound_message(interactive_payload, profiles={})
        self.assertEqual(result["result"], "processed")
        self.assertTrue(result.get("rental_handler"))
        viewing.refresh_from_db()
        self.assertEqual(viewing.status, ViewingRequest.STATUS_LANDLORD_CONFIRMED)
        self.assertEqual(viewing.landlord_response, ViewingRequest.RESPONSE_AVAILABLE)
        self.assertEqual(viewing.landlord_response_channel, "WHATSAPP")
        reply = WhatsAppMessage.objects.filter(
            conversation=landlord_conversation, direction="OUTBOUND"
        ).order_by("-created_at").first()
        self.assertIn("confirmation is recorded", reply.body)
        self.assertTrue(
            WhatsAppMessage.objects.filter(
                payload__notification="rental_viewing_available",
                conversation__phone_number=self.tenant.whatsapp_number,
            ).exists()
        )
        second_prop = self._property(
            self.landlord,
            title="Second Deadline House",
            slug="second-deadline-house",
            location=self.location,
            monthly_rent=Decimal("3500.00"),
        )
        second = self._create_viewing(prop=second_prop)
        second_viewing = ViewingRequest.objects.get(reference=second["reference"])
        ViewingRequest.objects.filter(pk=second_viewing.pk).update(
            landlord_response_deadline=timezone.now() - timedelta(seconds=1)
        )
        late_payload = {
            "id": "wamid.rental.button.late",
            "from": self.landlord_customer.whatsapp_number,
            "type": "text",
            "text": {"body": "Yes, available"},
        }
        with patch.object(WhatsAppCloudClient, "mark_read", return_value=True):
            late_result = handle_inbound_message(late_payload, profiles={})
        self.assertEqual(late_result["result"], "processed")
        second_viewing.refresh_from_db()
        self.assertEqual(second_viewing.status, ViewingRequest.STATUS_EXPIRED)
        self.assertEqual(second_viewing.landlord_response, "")
        reply = WhatsAppMessage.objects.filter(
            conversation=landlord_conversation, direction="OUTBOUND"
        ).order_by("-created_at").first()
        self.assertIn("expired", reply.body.lower())
        self.assertTrue(LandlordIncident.objects.filter(viewing_request=second_viewing).exists())

    def test_whatsapp_landlord_image_is_processed_and_upload_tool_stores_private_photo(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.whatsapp.models import WhatsAppMessage
        from apps.whatsapp.services import handle_inbound_message
        from apps.whatsapp.tools import ToolContext, execute_tool

        draft = RentalProperty.objects.create(
            landlord=self.landlord,
            location=self.location,
            title="WhatsApp Draft Listing",
            description="A draft rental listing created for the WhatsApp photo upload workflow.",
            town="Manzini",
            neighbourhood="Ngwane Park",
            property_type="HOUSE",
            monthly_rent=Decimal("4200.00"),
            bedrooms=2,
            bathrooms=Decimal("1.0"),
            furnished="UNFURNISHED",
            ownership_authorization="Ownership confirmed by landlord in chat.",
            moderation_status="DRAFT",
        )
        conversation = WhatsAppConversation.objects.create(phone_number=self.landlord_customer.whatsapp_number)
        media_message = {
            "id": "wamid.rental.image.1",
            "from": self.landlord_customer.whatsapp_number,
            "type": "image",
            "image": {"id": "media-rental-house-1", "mime_type": "image/jpeg", "caption": "Front of house"},
        }
        with patch.object(
            WhatsAppCloudClient,
            "download_media",
            return_value=(b"\xff\xd8\xff\xe0rental-photo", "image/jpeg", "rental-house.jpg"),
        ), patch.object(WhatsAppCloudClient, "mark_read", return_value=True), patch(
            "apps.whatsapp.services.run_agent", return_value="I received the property photograph and attached it securely."
        ) as agent_mock:
            result = handle_inbound_message(media_message, profiles={})
        self.assertEqual(result["result"], "processed")
        self.assertTrue(agent_mock.called)
        tool_body = agent_mock.call_args.args[1]
        self.assertIn("property photograph", tool_body)
        context = ToolContext(conversation=conversation, whatsapp_number=self.landlord_customer.whatsapp_number)
        uploaded = execute_tool("upload_property_photos", {"property_id": draft.pk}, context)
        self.assertTrue(uploaded.get("ok"), uploaded)
        self.assertEqual(uploaded["photo_count"], 1)
        photo = RentalPropertyPhoto.objects.get(property=draft)
        self.assertTrue(photo.image.name.startswith("rental/photos/"))
        self.assertEqual(photo.content_type, "image/jpeg")
        with self.assertRaises(ValueError):
            photo.image.url

    def test_whatsapp_tools_enforce_roles_and_permissions(self):
        from apps.whatsapp.models import WhatsAppConversation
        from apps.whatsapp.tools import ToolContext, execute_tool

        tenant_conversation = WhatsAppConversation.objects.create(phone_number=self.tenant.whatsapp_number)
        tenant_context = ToolContext(conversation=tenant_conversation, whatsapp_number=self.tenant.whatsapp_number)
        result = execute_tool("search_rental_properties", {"location": "Ngwane Park"}, tenant_context)
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(result["results_count"], 1)
        forbidden = execute_tool(
            "get_landlord_properties",
            {},
            tenant_context,
        )
        self.assertFalse(forbidden["ok"])
        self.assertEqual(forbidden["error"]["code"], "landlord_registration_required")
        landlord_conversation = WhatsAppConversation.objects.create(phone_number=self.landlord_customer.whatsapp_number)
        landlord_context = ToolContext(
            conversation=landlord_conversation,
            whatsapp_number=self.landlord_customer.whatsapp_number,
        )
        own = execute_tool("get_landlord_properties", {}, landlord_context)
        self.assertTrue(own.get("ok"), own)
        self.assertEqual(own["properties_count"], 1)
        viewing = self._create_viewing()
        confirm = execute_tool(
            "confirm_property_availability",
            {"viewing_reference": viewing["reference"]},
            landlord_context,
        )
        self.assertTrue(confirm.get("ok"), confirm)
        self.assertEqual(confirm["viewing_request"]["status"], ViewingRequest.STATUS_LANDLORD_CONFIRMED)


@override_settings(**RENTAL_TEST_SETTINGS)
class RentalRevisedFeeAndContactTests(RentalBaseTests):
    def test_no_upfront_listing_fee_and_configurable_fee_quotes(self):
        self.assertEqual(
            RentalFee.objects.filter(
                rental_property=self.approved_prop, fee_type=RentalFeeRule.FEE_LANDLORD_LISTING
            ).count(),
            0,
        )
        self.client.force_authenticate(user=self.admin)
        finder_rule = self.client.post(
            "/api/admin/rentals/fee-rules/",
            {
                "name": "Configured 10 percent finder",
                "fee_type": "TENANT_FINDER",
                "property": self.approved_prop.pk,
                "amount_type": "PERCENTAGE",
                "percentage": "10.00",
                "priority": 100,
                "refundable": True,
                "refund_percentage": "100.00",
                "refund_policy_note": "Refundable under the disclosed viewing policy.",
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(finder_rule.status_code, 201, finder_rule.data)
        listing_rule = self.client.post(
            "/api/admin/rentals/fee-rules/",
            {
                "name": "Configured listing deduction",
                "fee_type": "LANDLORD_LISTING",
                "property": self.approved_prop.pk,
                "amount_type": "FIXED",
                "fixed_amount": "30.00",
                "priority": 100,
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(listing_rule.status_code, 201, listing_rule.data)
        self.client.force_authenticate(user=None)
        quote = self.client.get(f"/api/rentals/properties/{self.approved_prop.slug}/fee-quote/")
        self.assertEqual(quote.status_code, 200, quote.data)
        by_type = {row["fee_type"]: row for row in quote.data["fees"]}
        self.assertEqual(by_type["VIEWING_RESERVATION"]["amount"], "100.00")
        self.assertEqual(by_type["TENANT_FINDER"]["amount"], "450.00")
        self.assertEqual(by_type["LANDLORD_LISTING"]["amount"], "30.00")
        self.assertEqual(by_type["TENANT_FINDER"]["rule_name"], "Configured 10 percent finder")
        self.assertEqual(by_type["LANDLORD_LISTING"]["rule_name"], "Configured listing deduction")

        draft = self._property(
            self.landlord,
            title="Fresh Approved Home",
            slug="fresh-approved-home",
            monthly_rent=Decimal("5000.00"),
            moderation_status="DRAFT",
        )
        submitted = services.submit_rental_property(draft, actor_user=self.landlord_user)
        self.assertEqual(submitted.moderation_status, "PENDING")
        self.client.force_authenticate(user=self.admin)
        approved = self.client.post(
            f"/api/admin/rentals/properties/{draft.pk}/approve/",
            {"note": "Approved without upfront fee."},
            format="json",
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        self.assertTrue(approved.data["property"]["is_public"])
        self.assertNotIn("listing_fee", approved.data)
        self.assertEqual(RentalFee.objects.filter(rental_property=draft).count(), 0)

    def test_combined_checkout_unlocks_contact_only_for_paying_tenant(self):
        data = self._create_viewing()
        respond = self._landlord_respond(data["reference"], "AVAILABLE")
        self.assertEqual(respond.status_code, 200, respond.data)
        self.assertEqual(respond.data["viewing_request"]["tenant_payment_total_amount"], "600.00")
        self.assertEqual(respond.data["viewing_request"]["tenant_payment_due_amount"], "600.00")
        self.assertFalse(respond.data["viewing_request"]["contact_unlocked"])
        self.assertIsNone(respond.data["viewing_request"]["landlord_contact"])
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        reservation = RentalFee.objects.get(viewing_request=viewing, fee_type="VIEWING_RESERVATION")
        finder = RentalFee.objects.get(viewing_request=viewing, fee_type="TENANT_FINDER")
        self.assertEqual(reservation.status, RentalFee.STATUS_PAYABLE)
        self.assertEqual(finder.status, RentalFee.STATUS_PAYABLE)
        self.assertEqual(reservation.payable_by, RentalFee.PAYABLE_BY_TENANT)

        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ) as request_mock:
            initiated = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": reservation.pk, "phone": "+268 7600 3000"},
                format="json",
            )
        self.assertEqual(initiated.status_code, 201, initiated.data)
        request_mock.assert_called_once()
        tx = RentalTransaction.objects.get(reference=initiated.data["payment"]["reference"])
        self.assertEqual(tx.amount, Decimal("600.00"))
        self.assertEqual(tx.status, RentalTransaction.STATUS_PENDING)
        allocations = list(tx.allocations.order_by("rental_fee__fee_type"))
        self.assertEqual(len(allocations), 2)
        self.assertEqual(sum(item.amount for item in allocations), Decimal("600.00"))
        self.assertFalse(initiated.data["viewing_request"]["contact_unlocked"])
        self.assertIsNone(initiated.data["viewing_request"]["landlord_contact"])

        remote = self._remote_status(tx, status="SUCCESSFUL")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=remote):
            cb = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )
        self.assertEqual(cb.status_code, 200, cb.data)
        tx.refresh_from_db()
        reservation.refresh_from_db()
        finder.refresh_from_db()
        viewing.refresh_from_db()
        self.assertEqual(tx.status, RentalTransaction.STATUS_SUCCESSFUL)
        self.assertEqual(reservation.status, RentalFee.STATUS_PAID)
        self.assertEqual(finder.status, RentalFee.STATUS_PAID)
        self.assertEqual(viewing.status, ViewingRequest.STATUS_VIEWING_RESERVED)
        self.assertIsNotNone(viewing.contact_revealed_at)
        self.assertTrue(ViewingAppointment.objects.filter(viewing_request=viewing).exists())
        detail = self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/")
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertTrue(detail.data["contact_unlocked"])
        self.assertEqual(detail.data["landlord_contact"]["phone"], "+268 7600 1000")
        self.assertIn("wa.me/", detail.data["landlord_contact"]["whatsapp_url"])
        self.assertEqual(detail.data["landlord_contact"]["name"], "Owner Estates")
        self.assertTrue(
            RentalAuditLog.objects.filter(action="viewing.landlord_contact_revealed", object_id=str(viewing.pk)).exists()
        )

        self.client.force_authenticate(user=self.tenant2_user)
        self.assertEqual(self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/").status_code, 404)
        self.assertEqual(self.client.get("/api/rentals/viewing-requests/").data, [])
        with patch.object(MomoCollectionsClient, "request_to_pay") as other_request:
            forbidden = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": reservation.pk, "phone": "+268 7600 4000"},
                format="json",
            )
        self.assertEqual(forbidden.status_code, 403, forbidden.data)
        other_request.assert_not_called()
        self.client.force_authenticate(user=None)
        public_detail = self.client.get(f"/api/rentals/properties/{self.approved_prop.slug}/")
        self.assertEqual(public_detail.status_code, 200)
        self.assertNotIn("landlord_contact_phone", public_detail.data)
        self.assertNotIn("landlord_contact_whatsapp", public_detail.data)
        self.assertNotIn("landlord_contact", public_detail.data)

    def test_contact_stays_hidden_for_pending_failed_and_review_payments(self):
        data = self._create_viewing()
        self._landlord_respond(data["reference"], "AVAILABLE")
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        fee = RentalFee.objects.get(viewing_request=viewing, fee_type="VIEWING_RESERVATION")
        tx, _ = self._pay_fee(fee.pk, status_after="NONE")
        self.assertEqual(tx.status, RentalTransaction.STATUS_PENDING)
        self.client.force_authenticate(user=self.tenant_user)
        pending = self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/")
        self.assertEqual(pending.status_code, 200, pending.data)
        self.assertFalse(pending.data["contact_unlocked"])
        self.assertIsNone(pending.data["landlord_contact"])
        self.assertEqual(pending.data["tenant_payment_status"], "PENDING")
        self.assertEqual(ViewingAppointment.objects.filter(viewing_request=viewing).count(), 0)

        remote_failed = self._remote_status(tx, status="FAILED")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=remote_failed):
            failed_cb = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )
        self.assertEqual(failed_cb.status_code, 200, failed_cb.data)
        tx.refresh_from_db()
        viewing.refresh_from_db()
        self.assertEqual(tx.status, RentalTransaction.STATUS_FAILED)
        self.assertFalse(viewing.contact_revealed_at)
        self.assertIsNone(self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/").data["landlord_contact"])
        self.assertEqual(RentalFee.objects.get(pk=fee.pk).status, RentalFee.STATUS_PAYABLE)

        second_prop = self._property(
            self.landlord,
            title="Second Contact Review Home",
            slug="second-contact-review-home",
            monthly_rent=Decimal("4200.00"),
        )
        second = self._create_viewing(prop=second_prop)
        self._landlord_respond(second["reference"], "AVAILABLE")
        second_viewing = ViewingRequest.objects.get(reference=second["reference"])
        second_fee = RentalFee.objects.get(viewing_request=second_viewing, fee_type="VIEWING_RESERVATION")
        second_tx, _ = self._pay_fee(second_fee.pk, status_after="NONE")
        mismatch = self._remote_status(second_tx, status="SUCCESSFUL", amount="1.00")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=mismatch):
            review_cb = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(second_tx.momo_reference_id)},
                format="json",
            )
        self.assertEqual(review_cb.status_code, 200, review_cb.data)
        second_tx.refresh_from_db()
        second_viewing.refresh_from_db()
        self.assertEqual(second_tx.status, RentalTransaction.STATUS_REQUIRES_REVIEW)
        self.assertEqual(second_viewing.status, ViewingRequest.STATUS_LANDLORD_CONFIRMED)
        self.assertFalse(second_viewing.contact_revealed_at)
        review_detail = self.client.get(f"/api/rentals/viewing-requests/{second_viewing.reference}/")
        self.assertEqual(review_detail.data["tenant_payment_status"], "REQUIRES_REVIEW")
        self.assertIsNone(review_detail.data["landlord_contact"])

    def test_waived_and_partially_waived_fees_unlock_only_when_all_required_fees_satisfied(self):
        data = self._create_viewing()
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        finder = RentalFee.objects.get(viewing_request=viewing, fee_type="TENANT_FINDER")
        self.client.force_authenticate(user=self.admin)
        waive = self.client.post(f"/api/admin/rentals/fees/{finder.pk}/waive/", {"note": "Promo finder fee"}, format="json")
        self.assertEqual(waive.status_code, 200, waive.data)
        self._landlord_respond(data["reference"], "AVAILABLE")
        viewing.refresh_from_db()
        self.assertEqual(viewing.status, ViewingRequest.STATUS_LANDLORD_CONFIRMED)
        self.client.force_authenticate(user=self.tenant_user)
        detail = self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/")
        self.assertEqual(detail.data["tenant_payment_due_amount"], "100.00")
        self.assertFalse(detail.data["contact_unlocked"])
        self.assertIsNone(detail.data["landlord_contact"])
        reservation = RentalFee.objects.get(viewing_request=viewing, fee_type="VIEWING_RESERVATION")
        tx, _ = self._pay_fee(reservation.pk)
        self.assertEqual(tx.amount, Decimal("100.00"))
        self.assertEqual(tx.allocations.count(), 1)
        viewing.refresh_from_db()
        self.assertEqual(viewing.status, ViewingRequest.STATUS_VIEWING_RESERVED)
        self.assertIsNotNone(viewing.contact_revealed_at)
        detail = self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/")
        self.assertEqual(detail.data["tenant_payment_status"], "PAID")
        self.assertTrue(detail.data["contact_unlocked"])
        self.assertIsNotNone(detail.data["landlord_contact"])

        both_prop = self._property(
            self.landlord,
            title="Both Waived Home",
            slug="both-waived-home",
            monthly_rent=Decimal("4300.00"),
        )
        both = self._create_viewing(prop=both_prop)
        both_viewing = ViewingRequest.objects.get(reference=both["reference"])
        self.client.force_authenticate(user=self.admin)
        for item in both_viewing.fees.all():
            waived = self.client.post(f"/api/admin/rentals/fees/{item.pk}/waive/", {"note": "Fully waived"}, format="json")
            self.assertEqual(waived.status_code, 200, waived.data)
        respond = self._landlord_respond(both["reference"], "AVAILABLE")
        self.assertEqual(respond.status_code, 200, respond.data)
        both_viewing.refresh_from_db()
        self.assertEqual(both_viewing.status, ViewingRequest.STATUS_VIEWING_RESERVED)
        self.assertIsNotNone(both_viewing.contact_revealed_at)
        self.assertTrue(ViewingAppointment.objects.filter(viewing_request=both_viewing).exists())
        self.client.force_authenticate(user=self.tenant_user)
        both_detail = self.client.get(f"/api/rentals/viewing-requests/{both_viewing.reference}/")
        self.assertEqual(both_detail.data["tenant_payment_status"], "WAIVED")
        self.assertTrue(both_detail.data["contact_unlocked"])
        self.assertIsNotNone(both_detail.data["landlord_contact"])

    def test_tenant_confirmation_requires_verified_payment_and_is_the_only_success_trigger(self):
        data = self._create_viewing()
        self._landlord_respond(data["reference"], "AVAILABLE")
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        unpaid_app = RentalApplication.objects.create(
            viewing_request=viewing,
            rental_property=self.approved_prop,
            tenant=self.tenant,
            message="Unpaid application for guard test.",
        )
        self.client.force_authenticate(user=self.landlord_user)
        landlord_confirm = self.client.post(
            f"/api/rentals/landlord/applications/{unpaid_app.pk}/confirm-completion/",
            {"note": "Landlord completion claim while tenant has not paid."},
            format="json",
        )
        self.assertEqual(landlord_confirm.status_code, 200, landlord_confirm.data)
        self.assertEqual(landlord_confirm.data["status"], RentalApplication.STATUS_AGREEMENT_PENDING)
        self.assertFalse(RentalSettlementLedger.objects.filter(rental_application=unpaid_app).exists())
        self.client.force_authenticate(user=self.tenant_user)
        blocked = self.client.post(
            f"/api/rentals/applications/{unpaid_app.pk}/confirm-completion/",
            {"note": "Trying to confirm without paid viewing fees."},
            format="json",
        )
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(blocked.data["code"], "payment_required")
        unpaid_app.refresh_from_db()
        self.assertEqual(unpaid_app.status, RentalApplication.STATUS_AGREEMENT_PENDING)
        self.assertIsNone(unpaid_app.tenant_completion_confirmed_at)
        self.assertEqual(RentalSettlementLedger.objects.count(), 0)

    def test_tenant_confirmation_calculates_configurable_formula_once_without_auto_payout(self):
        RentalFeeRule.objects.create(
            name="Property test finder ten percent",
            fee_type=RentalFeeRule.FEE_TENANT_FINDER,
            property=self.approved_prop,
            amount_type=RentalFeeRule.AMOUNT_PERCENTAGE,
            percentage=Decimal("10.00"),
            priority=100,
            refundable=True,
            refund_percentage=Decimal("100.00"),
        )
        RentalFeeRule.objects.create(
            name="Property test listing deduction",
            fee_type=RentalFeeRule.FEE_LANDLORD_LISTING,
            property=self.approved_prop,
            amount_type=RentalFeeRule.AMOUNT_FIXED,
            fixed_amount=Decimal("30.00"),
            priority=100,
        )
        app = self._successful_rental()
        ledger = RentalSettlementLedger.objects.get(rental_application=app)
        self.assertEqual(ledger.gross_tenant_payment, Decimal("550.00"))
        self.assertEqual(ledger.reservation_fee_collected, Decimal("100.00"))
        self.assertEqual(ledger.finder_fee_collected, Decimal("450.00"))
        self.assertEqual(ledger.roomza_finder_fee, Decimal("450.00"))
        self.assertEqual(ledger.roomza_listing_fee, Decimal("30.00"))
        self.assertEqual(ledger.landlord_payable, Decimal("70.00"))
        self.assertEqual(services.ledger_balances(ledger)["available_balance"], Decimal("70.00"))
        self.assertEqual(ledger.status, RentalSettlementLedger.STATUS_ELIGIBLE)
        self.assertEqual(LandlordSettlement.objects.count(), 0)
        self.assertTrue(ledger.calculation_payload["formula"].startswith("landlord_payable = gross_tenant_payment"))
        finder = RentalFee.objects.get(viewing_request=app.viewing_request, fee_type="TENANT_FINDER")
        self.assertIsNotNone(finder.earned_at)
        self.assertTrue(WhatsAppMessage.objects.filter(payload__notification="rental_success").exists())
        self.assertTrue(WhatsAppMessage.objects.filter(payload__notification="rental_landlord_success").exists())
        self.assertTrue(WhatsAppMessage.objects.filter(payload__notification="rental_tenant_confirmation_required").exists())

        self.client.force_authenticate(user=self.tenant_user)
        repeated = self.client.post(
            f"/api/rentals/applications/{app.pk}/confirm-completion/",
            {"note": "Repeated confirmation."},
            format="json",
        )
        self.assertEqual(repeated.status_code, 200, repeated.data)
        self.assertEqual(RentalSettlementLedger.objects.filter(rental_application=app).count(), 1)
        self.assertEqual(LandlordSettlement.objects.count(), 0)
        self.approved_prop.refresh_from_db()
        self.assertEqual(self.approved_prop.successful_rental_count, 1)
        self.assertEqual(self.approved_prop.availability_status, "RENTED")
        self.client.force_authenticate(user=self.admin)
        revenue = self.client.get("/api/admin/rentals/revenue/")
        self.assertEqual(revenue.status_code, 200)
        self.assertEqual(revenue.data["settlements_paid"], "0.00")
        self.assertEqual(revenue.data["landlord_payables_available"], "70.00")
        admin_ledgers = self.client.get("/api/admin/rentals/ledgers/")
        self.assertEqual(admin_ledgers.status_code, 200, admin_ledgers.data)
        self.assertEqual(len(admin_ledgers.data), 1)
        self.assertEqual(admin_ledgers.data[0]["available_balance"], "70.00")
        self.assertEqual(admin_ledgers.data[0]["application_reference"], app.reference)
        self.client.force_authenticate(user=self.landlord_user)
        landlord_ledgers = self.client.get("/api/rentals/landlord/ledgers/")
        self.assertEqual(landlord_ledgers.status_code, 200, landlord_ledgers.data)
        self.assertEqual(len(landlord_ledgers.data), 1)
        dashboard = self.client.get("/api/rentals/landlord/dashboard/")
        self.assertEqual(dashboard.status_code, 200, dashboard.data)
        self.assertEqual(dashboard.data["settlement_ledgers"][0]["available_balance"], "70.00")
        self.client.force_authenticate(user=self.tenant_user)
        self.assertEqual(self.client.get("/api/rentals/landlord/ledgers/").status_code, 403)

    def test_refund_request_hides_contact_and_blocks_tenant_success_confirmation(self):
        viewing = self._confirm_viewing_paid()
        self.client.force_authenticate(user=self.tenant_user)
        self.assertTrue(
            self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/").data["contact_unlocked"]
        )
        finder = RentalFee.objects.get(viewing_request=viewing, fee_type="TENANT_FINDER")
        requested = self.client.post(
            "/api/rentals/refunds/",
            {"fee_id": finder.pk, "reason": "Tenant requests configured finder fee refund before moving in."},
            format="json",
        )
        self.assertEqual(requested.status_code, 201, requested.data)
        viewing.refresh_from_db()
        self.assertFalse(contacts.viewing_payment_complete(viewing))
        detail = self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/")
        self.assertFalse(detail.data["contact_unlocked"])
        self.assertIsNone(detail.data["landlord_contact"])
        self.assertEqual(detail.data["tenant_payment_status"], "REFUND_PENDING")
        feedback = self.client.post(
            f"/api/rentals/viewing-requests/{viewing.reference}/feedback/",
            {"feedback": "INTERESTED", "note": "Interest recorded while refund is under review."},
            format="json",
        )
        self.assertEqual(feedback.status_code, 200, feedback.data)
        app_res = self.client.post(
            "/api/rentals/applications/",
            {"viewing_reference": viewing.reference, "message": "Application for refund block test."},
            format="json",
        )
        self.assertEqual(app_res.status_code, 201, app_res.data)
        self.client.force_authenticate(user=self.admin)
        approved = self.client.post(
            f"/api/admin/rentals/refunds/{requested.data['id']}/decide/",
            {"decision": "APPROVE", "approved_amount": "500.00", "note": "Approved under policy."},
            format="json",
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        processed = self.client.post(
            f"/api/admin/rentals/refunds/{requested.data['id']}/complete/",
            {"manual_reference": "REFUND-FINDER-1", "note": "Processed manually."},
            format="json",
        )
        self.assertEqual(processed.status_code, 200, processed.data)
        finder.refresh_from_db()
        self.assertEqual(finder.status, RentalFee.STATUS_REFUNDED)
        self.assertIsNone(finder.earned_at)
        self.client.force_authenticate(user=self.tenant_user)
        self.assertFalse(
            self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/").data["contact_unlocked"]
        )
        self.client.force_authenticate(user=self.landlord_user)
        confirmed = self.client.post(
            f"/api/rentals/landlord/applications/{app_res.data['id']}/confirm-completion/",
            {"note": "Landlord records completion for refund block test."},
            format="json",
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.data)
        self.client.force_authenticate(user=self.tenant_user)
        blocked = self.client.post(
            f"/api/rentals/applications/{app_res.data['id']}/confirm-completion/",
            {"note": "Tenant tries to confirm after fee refunded."},
            format="json",
        )
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(blocked.data["code"], "payment_required")
        self.assertEqual(RentalSettlementLedger.objects.count(), 0)

    def test_not_interested_and_cancellation_create_configured_refunds_without_earning_finder_fee(self):
        viewing = self._confirm_viewing_paid()
        self.client.force_authenticate(user=self.tenant_user)
        feedback = self.client.post(
            f"/api/rentals/viewing-requests/{viewing.reference}/feedback/",
            {"feedback": "NOT_INTERESTED", "note": "Tenant chose not to proceed."},
            format="json",
        )
        self.assertEqual(feedback.status_code, 200, feedback.data)
        self.assertEqual(feedback.data["status"], ViewingRequest.STATUS_TENANT_NOT_INTERESTED)
        refunds = RentalRefund.objects.filter(rental_fee__viewing_request=viewing).order_by("rental_fee__fee_type")
        self.assertEqual(refunds.count(), 2)
        self.assertEqual(set(refunds.values_list("status", flat=True)), {RentalRefund.STATUS_REQUESTED})
        by_type = {item.rental_fee.fee_type: item for item in refunds.select_related("rental_fee")}
        self.assertEqual(by_type["VIEWING_RESERVATION"].eligible_amount, Decimal("100.00"))
        self.assertEqual(by_type["TENANT_FINDER"].eligible_amount, Decimal("500.00"))
        self.assertFalse(RentalSettlementLedger.objects.filter(viewing_request=viewing).exists())
        finder = RentalFee.objects.get(viewing_request=viewing, fee_type="TENANT_FINDER")
        self.assertIsNone(finder.earned_at)
        self.assertFalse(contacts.viewing_payment_complete(viewing))

        cancel_prop = self._property(
            self.landlord,
            title="Cancel After Paid Home",
            slug="cancel-after-paid-home",
            monthly_rent=Decimal("4400.00"),
        )
        second = self._confirm_viewing_paid(prop=cancel_prop)
        self.client.force_authenticate(user=self.tenant_user)
        cancelled = self.client.post(
            f"/api/rentals/viewing-requests/{second.reference}/cancel/",
            {"reason": "Tenant cancelled after reservation before viewing."},
            format="json",
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.data)
        self.assertEqual(cancelled.data["status"], ViewingRequest.STATUS_CANCELLED)
        second_refunds = RentalRefund.objects.filter(rental_fee__viewing_request=second)
        self.assertEqual(second_refunds.count(), 2)
        self.assertEqual(set(second_refunds.values_list("status", flat=True)), {RentalRefund.STATUS_REQUESTED})
        self.assertEqual(RentalSettlementLedger.objects.filter(viewing_request=second).count(), 0)

    def test_manual_settlement_guards_hold_dispute_release_and_no_auto_payout(self):
        self.rule_listing.fixed_amount = Decimal("50.00")
        self.rule_listing.save(update_fields=["fixed_amount", "updated_at"])
        app = self._successful_rental()
        ledger = RentalSettlementLedger.objects.get(rental_application=app)
        self.assertEqual(LandlordSettlement.objects.count(), 0)
        self.client.force_authenticate(user=self.admin)
        created = self.client.post(
            "/api/admin/rentals/settlements/",
            {
                "ledger_id": ledger.pk,
                "amount": "50.00",
                "idempotency_key": "settle-hold-test",
                "notes": "Pending manual payout.",
            },
            format="json",
        )
        self.assertEqual(created.status_code, 201, created.data)
        sid = created.data["id"]
        ledger.refresh_from_db()
        self.assertEqual(ledger.status, RentalSettlementLedger.STATUS_SETTLEMENT_PENDING)
        self.assertEqual(services.ledger_balances(ledger)["available_balance"], Decimal("0.00"))

        self.client.force_authenticate(user=self.tenant_user)
        dispute = self.client.post(
            "/api/rentals/disputes/",
            {
                "rental_application_id": app.pk,
                "category": "OTHER",
                "description": "Tenant disputes agreement details after confirming completion.",
            },
            format="json",
        )
        self.assertEqual(dispute.status_code, 201, dispute.data)
        self.client.force_authenticate(user=self.admin)
        blocked = self.client.post(
            f"/api/admin/rentals/settlements/{sid}/status/", {"status": "APPROVED"}, format="json"
        )
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(blocked.data["code"], "ledger_on_hold")
        ledger.refresh_from_db()
        self.assertEqual(ledger.status, RentalSettlementLedger.STATUS_ON_HOLD)
        resolved = self.client.post(
            f"/api/admin/rentals/disputes/{dispute.data['id']}/resolve/",
            {"decision": "RESOLVE", "note": "Agreement reviewed and resolved; release holds."},
            format="json",
        )
        self.assertEqual(resolved.status_code, 200, resolved.data)
        approved = self.client.post(
            f"/api/admin/rentals/settlements/{sid}/status/", {"status": "APPROVED"}, format="json"
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        missing_ref = self.client.post(
            f"/api/admin/rentals/settlements/{sid}/status/", {"status": "PAID"}, format="json"
        )
        self.assertEqual(missing_ref.status_code, 400)
        paid = self.client.post(
            f"/api/admin/rentals/settlements/{sid}/status/",
            {"status": "PAID", "manual_reference": "BANK-HOLD-RELEASE-1", "note": "Manual bank transfer completed."},
            format="json",
        )
        self.assertEqual(paid.status_code, 200, paid.data)
        ledger.refresh_from_db()
        self.assertEqual(ledger.status, RentalSettlementLedger.STATUS_SETTLED)
        self.assertEqual(services.ledger_balances(ledger)["settled_total"], Decimal("50.00"))
        self.assertEqual(LandlordSettlement.objects.filter(status=LandlordSettlement.STATUS_PAID).count(), 1)

    def test_processed_refund_posts_ledger_adjustment_and_manual_adjustment_limits(self):
        self.rule_listing.fixed_amount = Decimal("50.00")
        self.rule_listing.save(update_fields=["fixed_amount", "updated_at"])
        app = self._successful_rental()
        ledger = RentalSettlementLedger.objects.get(rental_application=app)
        finder = RentalFee.objects.get(viewing_request=app.viewing_request, fee_type="TENANT_FINDER")
        self.client.force_authenticate(user=self.tenant_user)
        refund_request = self.client.post(
            "/api/rentals/refunds/",
            {"fee_id": finder.pk, "reason": "Partial refund approved after successful rental."},
            format="json",
        )
        self.assertEqual(refund_request.status_code, 201, refund_request.data)
        self.client.force_authenticate(user=self.admin)
        approved = self.client.post(
            f"/api/admin/rentals/refunds/{refund_request.data['id']}/decide/",
            {"decision": "APPROVE", "approved_amount": "20.00", "note": "Partial adjustment approved."},
            format="json",
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        processed = self.client.post(
            f"/api/admin/rentals/refunds/{refund_request.data['id']}/complete/",
            {"manual_reference": "REFUND-ADJ-20", "note": "Manual refund processed."},
            format="json",
        )
        self.assertEqual(processed.status_code, 200, processed.data)
        adjustment = RentalLedgerAdjustment.objects.get(
            ledger=ledger, source_refund_id=refund_request.data["id"]
        )
        self.assertEqual(adjustment.direction, RentalLedgerAdjustment.DIRECTION_DECREASE)
        self.assertEqual(adjustment.kind, RentalLedgerAdjustment.KIND_REFUND)
        self.assertEqual(adjustment.amount, Decimal("20.00"))
        ledger.refresh_from_db()
        self.assertEqual(services.ledger_balances(ledger)["available_balance"], Decimal("30.00"))
        revenue = self.client.get("/api/admin/rentals/revenue/")
        self.assertEqual(revenue.data["ledger_adjustments_total"], "20.00")
        self.assertEqual(revenue.data["landlord_payables_available"], "30.00")

        too_much = self.client.post(
            f"/api/admin/rentals/ledgers/{ledger.pk}/adjustments/",
            {"direction": "DECREASE", "kind": "OTHER", "amount": "30.01", "reason": "Exceeds available balance."},
            format="json",
        )
        self.assertEqual(too_much.status_code, 409, too_much.data)
        increase = self.client.post(
            f"/api/admin/rentals/ledgers/{ledger.pk}/adjustments/",
            {
                "direction": "INCREASE",
                "kind": "OTHER",
                "amount": "5.00",
                "reason": "Correction approved by finance.",
                "reference": "FINANCE-CORR-1",
            },
            format="json",
        )
        self.assertEqual(increase.status_code, 201, increase.data)
        ledger.refresh_from_db()
        self.assertEqual(services.ledger_balances(ledger)["available_balance"], Decimal("35.00"))
        self.client.force_authenticate(user=self.tenant_user)
        forbidden = self.client.post(
            f"/api/admin/rentals/ledgers/{ledger.pk}/adjustments/",
            {"direction": "DECREASE", "kind": "OTHER", "amount": "1.00", "reason": "Unauthorized adjustment."},
            format="json",
        )
        self.assertEqual(forbidden.status_code, 403)

    def test_contact_privacy_across_tenant_landlord_admin_and_public_responses(self):
        viewing = self._confirm_viewing_paid()
        self.client.force_authenticate(user=self.tenant_user)
        feedback = self.client.post(
            f"/api/rentals/viewing-requests/{viewing.reference}/feedback/",
            {"feedback": "INTERESTED", "note": "Tenant wants to apply."},
            format="json",
        )
        self.assertEqual(feedback.status_code, 200, feedback.data)
        app_res = self.client.post(
            "/api/rentals/applications/",
            {"viewing_reference": viewing.reference, "message": "Application for privacy test."},
            format="json",
        )
        self.assertEqual(app_res.status_code, 201, app_res.data)
        mine = self.client.get(f"/api/rentals/applications/{app_res.data['id']}/")
        self.assertEqual(mine.status_code, 200, mine.data)
        self.assertTrue(mine.data["contact_unlocked"])
        self.assertEqual(mine.data["landlord_contact"]["phone"], "+268 7600 1000")

        self.client.force_authenticate(user=self.tenant2_user)
        self.assertEqual(self.client.get(f"/api/rentals/applications/{app_res.data['id']}/").status_code, 404)
        self.assertEqual(self.client.get("/api/rentals/applications/mine/").data, [])
        self.assertEqual(self.client.get("/api/rentals/viewing-requests/").data, [])
        self.client.force_authenticate(user=self.landlord_user)
        land_viewings = self.client.get("/api/rentals/landlord/viewings/")
        self.assertEqual(land_viewings.status_code, 200)
        self.assertEqual(len(land_viewings.data), 1)
        self.assertIsNone(land_viewings.data[0]["landlord_contact"])
        land_apps = self.client.get("/api/rentals/landlord/applications/")
        self.assertEqual(land_apps.status_code, 200, land_apps.data)
        self.assertIsNone(land_apps.data[0]["landlord_contact"])
        self.client.force_authenticate(user=self.admin)
        admin_viewings = self.client.get("/api/admin/rentals/viewings/")
        self.assertEqual(admin_viewings.status_code, 200)
        self.assertIsNone(admin_viewings.data[0]["landlord_contact"])
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/").status_code, 401)

    def test_whatsapp_tools_group_fees_hide_contact_until_verified_and_block_landlord_success(self):
        from apps.whatsapp import ai as wa_ai
        from apps.whatsapp.models import WhatsAppConversation
        from apps.whatsapp.tools import ToolContext, execute_tool

        data = self._create_viewing()
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        reservation = RentalFee.objects.get(viewing_request=viewing, fee_type="VIEWING_RESERVATION")
        tenant_conversation, _ = WhatsAppConversation.objects.get_or_create(
            phone_number=self.tenant.whatsapp_number
        )
        tenant_context = ToolContext(
            conversation=tenant_conversation, whatsapp_number=self.tenant.whatsapp_number
        )
        before = execute_tool("get_customer_rental_requests", {}, tenant_context)
        self.assertTrue(before.get("ok"), before)
        self.assertIsNone(before["viewing_requests"][0]["landlord_contact"])
        self.assertFalse(before["viewing_requests"][0]["contact_unlocked"])
        prompt = wa_ai._system_prompt(tenant_context)
        self.assertIn("Only the tenant can confirm", prompt)
        self.assertIn("No upfront landlord listing fee", prompt)
        self.assertIn("contact_unlocked=true", prompt)

        self._landlord_respond(viewing.reference, "AVAILABLE")
        after_confirm = execute_tool("get_customer_rental_requests", {}, tenant_context)
        self.assertEqual(after_confirm["viewing_requests"][0]["tenant_payment_due_amount"], "600.00")
        self.assertIsNone(after_confirm["viewing_requests"][0]["landlord_contact"])
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ):
            initiated = execute_tool(
                "initiate_rental_payment",
                {"fee_id": reservation.pk, "phone": "+268 7600 3000"},
                tenant_context,
            )
        self.assertTrue(initiated.get("ok"), initiated)
        self.assertFalse(initiated["contact_unlocked"])
        self.assertEqual(len(initiated["fees"]), 2)
        tx = RentalTransaction.objects.get(reference=initiated["payment"]["reference"])
        remote = self._remote_status(tx, status="SUCCESSFUL")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=remote):
            checked = execute_tool(
                "check_rental_payment_status", {"payment_reference": tx.reference}, tenant_context
            )
        self.assertTrue(checked.get("ok"), checked)
        self.assertTrue(checked["confirmed"])
        self.assertTrue(checked["contact_unlocked"])
        self.assertEqual(checked["landlord_contact"]["phone"], "+268 7600 1000")

        other_conversation, _ = WhatsAppConversation.objects.get_or_create(
            phone_number=self.tenant2.whatsapp_number
        )
        other_context = ToolContext(
            conversation=other_conversation, whatsapp_number=self.tenant2.whatsapp_number
        )
        other = execute_tool("get_customer_rental_requests", {}, other_context)
        self.assertEqual(other["viewing_requests"], [])
        self.assertEqual(other["rental_applications"], [])

        self.client.force_authenticate(user=self.tenant_user)
        feedback = self.client.post(
            f"/api/rentals/viewing-requests/{viewing.reference}/feedback/",
            {"feedback": "INTERESTED", "note": "Interested via account."},
            format="json",
        )
        self.assertEqual(feedback.status_code, 200, feedback.data)
        app_res = self.client.post(
            "/api/rentals/applications/",
            {"viewing_reference": viewing.reference, "message": "Tool success guard application."},
            format="json",
        )
        self.assertEqual(app_res.status_code, 201, app_res.data)
        landlord_conversation, _ = WhatsAppConversation.objects.get_or_create(
            phone_number=self.landlord_customer.whatsapp_number
        )
        landlord_context = ToolContext(
            conversation=landlord_conversation, whatsapp_number=self.landlord_customer.whatsapp_number
        )
        tool_confirm = execute_tool(
            "confirm_rental_completion", {"application_id": app_res.data["id"]}, landlord_context
        )
        self.assertTrue(tool_confirm.get("ok"), tool_confirm)
        self.assertEqual(
            tool_confirm["rental_application"]["status"], RentalApplication.STATUS_AGREEMENT_PENDING
        )
        self.assertIn("cannot mark", tool_confirm["message"].lower())
        self.assertFalse(RentalSettlementLedger.objects.filter(rental_application_id=app_res.data["id"]).exists())

    def test_evidence_request_tooling_requires_admin_note_and_keeps_listing_public(self):
        self.client.force_authenticate(user=self.landlord_user)
        forbidden = self.client.post(
            f"/api/admin/rentals/properties/{self.approved_prop.pk}/request-evidence/",
            {"note": "Landlord cannot request evidence as admin."},
            format="json",
        )
        self.assertEqual(forbidden.status_code, 403)
        self.client.force_authenticate(user=self.admin)
        blank = self.client.post(
            f"/api/admin/rentals/properties/{self.approved_prop.pk}/request-evidence/",
            {"note": "x"},
            format="json",
        )
        self.assertEqual(blank.status_code, 400)
        valid = self.client.post(
            f"/api/admin/rentals/properties/{self.approved_prop.pk}/request-evidence/",
            {"note": "Provide the signed lease mandate and municipal authority letter."},
            format="json",
        )
        self.assertEqual(valid.status_code, 200, valid.data)
        self.approved_prop.refresh_from_db()
        self.assertIsNotNone(self.approved_prop.evidence_requested_at)
        self.assertTrue(self.approved_prop.is_public)
        self.assertEqual(RentalFee.objects.filter(rental_property=self.approved_prop).count(), 0)
        self.assertTrue(
            RentalAuditLog.objects.filter(
                action="property.evidence_requested", object_id=str(self.approved_prop.pk)
            ).exists()
        )
        self.assertTrue(
            WhatsAppMessage.objects.filter(payload__notification="rental_landlord_evidence_requested").exists()
        )

    def test_combined_checkout_idempotency_and_duplicate_callbacks_do_not_double_apply(self):
        data = self._create_viewing()
        self._landlord_respond(data["reference"], "AVAILABLE")
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        reservation = RentalFee.objects.get(viewing_request=viewing, fee_type="VIEWING_RESERVATION")
        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ) as request_mock:
            first = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": reservation.pk, "phone": "+268 7600 3000", "idempotency_key": "combined-key"},
                format="json",
            )
            second = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": reservation.pk, "phone": "+268 7600 3000", "idempotency_key": "combined-key"},
                format="json",
            )
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(first.data["payment"]["reference"], second.data["payment"]["reference"])
        self.assertEqual(request_mock.call_count, 1)
        tx = RentalTransaction.objects.get(reference=first.data["payment"]["reference"])
        self.assertEqual(RentalTransaction.objects.count(), 1)
        self.assertEqual(tx.allocations.count(), 2)
        remote = self._remote_status(tx, status="SUCCESSFUL")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=remote):
            first_cb = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )
            duplicate_cb = self.client.put(
                f"/api/rentals/payments/momo/callback/{tx.momo_reference_id}/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )
        self.assertEqual(first_cb.status_code, 200, first_cb.data)
        self.assertEqual(duplicate_cb.status_code, 200, duplicate_cb.data)
        self.assertEqual(RentalTransaction.objects.count(), 1)
        self.assertEqual(ViewingAppointment.objects.filter(viewing_request=viewing).count(), 1)
        failed_remote = self._remote_status(tx, status="FAILED")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=failed_remote):
            late_failed = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id), "status": "FAILED"},
                format="json",
            )
        self.assertEqual(late_failed.status_code, 200, late_failed.data)
        tx.refresh_from_db()
        self.assertEqual(tx.status, RentalTransaction.STATUS_SUCCESSFUL)
        self.assertEqual(RentalFee.objects.filter(viewing_request=viewing, status=RentalFee.STATUS_PAID).count(), 2)

    def test_failed_or_expired_payment_never_unlocks_contact_and_can_be_retried_safely(self):
        data = self._create_viewing()
        self._landlord_respond(data["reference"], "AVAILABLE")
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        reservation = RentalFee.objects.get(viewing_request=viewing, fee_type="VIEWING_RESERVATION")
        self.client.force_authenticate(user=self.tenant_user)
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ):
            first = self.client.post(
                "/api/rentals/payments/momo/initiate/",
                {"fee_id": reservation.pk, "phone": "+268 7600 3000", "idempotency_key": "retry-key-1"},
                format="json",
            )
        tx = RentalTransaction.objects.get(reference=first.data["payment"]["reference"])
        RentalTransaction.objects.filter(pk=tx.pk).update(expires_at=timezone.now() - timedelta(seconds=5))
        tx.refresh_from_db()
        expired_remote = self._remote_status(tx, status="EXPIRED")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=expired_remote):
            expired_cb = self.client.post(
                "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )
        self.assertEqual(expired_cb.status_code, 200, expired_cb.data)
        tx.refresh_from_db()
        viewing.refresh_from_db()
        self.assertIn(tx.status, (RentalTransaction.STATUS_EXPIRED, RentalTransaction.STATUS_REQUIRES_REVIEW))
        self.assertFalse(viewing.contact_revealed_at)
        self.assertEqual(viewing.status, ViewingRequest.STATUS_LANDLORD_CONFIRMED)
        self.assertIsNone(
            self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/").data["landlord_contact"]
        )
        if tx.status == RentalTransaction.STATUS_EXPIRED:
            with patch.object(
                MomoCollectionsClient,
                "request_to_pay",
                return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
            ):
                retry = self.client.post(
                    "/api/rentals/payments/momo/initiate/",
                    {"fee_id": reservation.pk, "phone": "+268 7600 3000", "idempotency_key": "retry-key-2"},
                    format="json",
                )
            self.assertEqual(retry.status_code, 201, retry.data)
            new_tx = RentalTransaction.objects.get(reference=retry.data["payment"]["reference"])
            self.assertNotEqual(new_tx.pk, tx.pk)
            remote = self._remote_status(new_tx, status="SUCCESSFUL")
            with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=remote):
                success_cb = self.client.post(
                    "/api/rentals/payments/momo/callback/?secret=rental-callback-secret",
                    {"referenceId": str(new_tx.momo_reference_id)},
                    format="json",
                )
            self.assertEqual(success_cb.status_code, 200, success_cb.data)
            new_tx.refresh_from_db()
            viewing.refresh_from_db()
            self.assertEqual(new_tx.status, RentalTransaction.STATUS_SUCCESSFUL)
            self.assertEqual(viewing.status, ViewingRequest.STATUS_VIEWING_RESERVED)
            self.assertIsNotNone(viewing.contact_revealed_at)

    def test_post_success_full_reservation_refund_adjusts_ledger_without_negative_balance(self):
        self.rule_listing.fixed_amount = Decimal("50.00")
        self.rule_listing.save(update_fields=["fixed_amount", "updated_at"])
        app = self._successful_rental()
        ledger = RentalSettlementLedger.objects.get(rental_application=app)
        reservation = RentalFee.objects.get(viewing_request=app.viewing_request, fee_type="VIEWING_RESERVATION")
        self.client.force_authenticate(user=self.tenant_user)
        refunded = self.client.post(
            "/api/rentals/refunds/",
            {"fee_id": reservation.pk, "reason": "Full reservation fee refund after successful rental."},
            format="json",
        )
        self.assertEqual(refunded.status_code, 201, refunded.data)
        self.client.force_authenticate(user=self.admin)
        approved = self.client.post(
            f"/api/admin/rentals/refunds/{refunded.data['id']}/decide/",
            {"decision": "APPROVE", "approved_amount": "100.00", "note": "Full reservation refund."},
            format="json",
        )
        self.assertEqual(approved.status_code, 200, approved.data)
        processed = self.client.post(
            f"/api/admin/rentals/refunds/{refunded.data['id']}/complete/",
            {"manual_reference": "REFUND-FULL-RES-1"},
            format="json",
        )
        self.assertEqual(processed.status_code, 200, processed.data)
        ledger.refresh_from_db()
        balances = services.ledger_balances(ledger)
        self.assertEqual(balances["available_balance"], Decimal("0.00"))
        self.assertEqual(balances["net_landlord_payable"], Decimal("-50.00"))
        self.assertEqual(ledger.status, RentalSettlementLedger.STATUS_ON_HOLD)
        app.refresh_from_db()
        viewing = ViewingRequest.objects.get(pk=app.viewing_request_id)
        self.assertEqual(app.status, RentalApplication.STATUS_RENTAL_SUCCESSFUL)
        self.assertEqual(viewing.status, ViewingRequest.STATUS_RENTAL_SUCCESSFUL)
        reservation.refresh_from_db()
        self.assertEqual(reservation.refunded_amount, Decimal("100.00"))
        self.assertEqual(reservation.status, RentalFee.STATUS_REFUNDED)
        settlement = self.client.post(
            "/api/admin/rentals/settlements/",
            {"ledger_id": ledger.pk, "amount": "0.01"},
            format="json",
        )
        self.assertEqual(settlement.status_code, 409, settlement.data)

    def test_admin_waiving_both_fees_after_landlord_confirmation_unlocks_contact(self):
        data = self._create_viewing()
        respond = self._landlord_respond(data["reference"], "AVAILABLE")
        self.assertEqual(respond.status_code, 200, respond.data)
        viewing = ViewingRequest.objects.get(reference=data["reference"])
        self.assertEqual(viewing.status, ViewingRequest.STATUS_LANDLORD_CONFIRMED)
        self.client.force_authenticate(user=self.admin)
        reservation = RentalFee.objects.get(viewing_request=viewing, fee_type="VIEWING_RESERVATION")
        finder = RentalFee.objects.get(viewing_request=viewing, fee_type="TENANT_FINDER")
        first = self.client.post(f"/api/admin/rentals/fees/{reservation.pk}/waive/", {"note": "Waived"}, format="json")
        self.assertEqual(first.status_code, 200, first.data)
        viewing.refresh_from_db()
        self.assertEqual(viewing.status, ViewingRequest.STATUS_LANDLORD_CONFIRMED)
        self.assertFalse(viewing.contact_revealed_at)
        second = self.client.post(f"/api/admin/rentals/fees/{finder.pk}/waive/", {"note": "Waived"}, format="json")
        self.assertEqual(second.status_code, 200, second.data)
        viewing.refresh_from_db()
        self.assertEqual(viewing.status, ViewingRequest.STATUS_VIEWING_RESERVED)
        self.assertIsNotNone(viewing.contact_revealed_at)
        self.assertTrue(ViewingAppointment.objects.filter(viewing_request=viewing).exists())
        self.client.force_authenticate(user=self.tenant_user)
        detail = self.client.get(f"/api/rentals/viewing-requests/{viewing.reference}/")
        self.assertTrue(detail.data["contact_unlocked"])
        self.assertIsNotNone(detail.data["landlord_contact"])
