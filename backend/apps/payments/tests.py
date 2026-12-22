from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Booking, Customer
from apps.locations.models import Location
from apps.properties.models import Property
from apps.payments.models import PaymentTransaction
from apps.payments.momo import MomoCollectionsClient, MomoDisbursementClient
from apps.payments.services import expire_overdue_payments, process_pending_payments


MOMO_TEST_SETTINGS = dict(
    MOMO_ENV="sandbox",
    MOMO_BASE_URL="https://sandbox.momodeveloper.mtn.com",
    MOMO_TARGET_ENVIRONMENT="sandbox",
    MOMO_CURRENCY="SZL",
    MOMO_SUBSCRIPTION_KEY="test-sub-key",
    MOMO_API_USER="test-api-user",
    MOMO_API_KEY="test-api-key",
    MOMO_CALLBACK_URL="https://roomza.example/api/payments/momo/callback/",
    MOMO_CALLBACK_SECRET="",
    MOMO_HOLD_MINUTES=10,
    MOMO_DISBURSEMENT_SUBSCRIPTION_KEY="test-disb-key",
    MOMO_DISBURSEMENT_API_USER="test-disb-user",
    MOMO_DISBURSEMENT_API_KEY="test-disb-key-secret",
)


@override_settings(**MOMO_TEST_SETTINGS)
class MomoPaymentFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.location = Location.objects.create(name="Ngwane Park", slug="ngwane-park", region="Manzini")
        self.prop = Property.objects.create(
            location=self.location,
            title="Obsidian Test Suite",
            slug="obsidian-test-suite",
            description="Test luxury suite",
            hourly_rate=Decimal("50.00"),
            overnight_rate=Decimal("200.00"),
        )
        User = get_user_model()
        self.User = User
        self.admin = User.objects.create_superuser("admin", "admin@roomza.sz", "StrongPass123!")
        self.booking_date = (timezone.localdate() + timedelta(days=3)).isoformat()

    def _create_customer(self, email="guest@example.sz", phone="+268 7600 1122", verified=True):
        user = self.User.objects.create_user(username=email, email=email, password="StrongPass123!")
        return Customer.objects.create(
            user=user,
            full_name="Test Guest",
            email=email,
            phone=phone,
            whatsapp_number=phone,
            identity_status="VERIFIED" if verified else "PENDING",
            identity_verified_at=timezone.now() if verified else None,
        )

    def _create_booking(self, start_hour=10, duration_hours=2, email="guest@example.sz", phone="+268 7600 1122"):
        customer = self._create_customer(email=email, phone=phone)
        self.client.force_authenticate(user=customer.user)
        res = self.client.post(
            "/api/bookings/",
            {
                "property_slug": self.prop.slug,
                "booking_type": "HOURLY",
                "date": self.booking_date,
                "start_hour": start_hour,
                "duration_hours": duration_hours,
                "guests_count": 1,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["status"], "HOLD")
        self.assertIsNone(res.data["access_password"])
        return res.data

    def _initiate(self, booking_data, phone="+268 7600 1122"):
        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ) as mocked:
            res = self.client.post(
                "/api/payments/momo/initiate/",
                {"access_token": booking_data["access_token"], "phone": phone},
                format="json",
            )
        return res, mocked

    def _remote_status(self, tx, status="SUCCESSFUL", **overrides):
        payload = {
            "status": status,
            "amount": str(tx.amount),
            "currency": tx.currency,
            "externalId": tx.external_id,
            "financialTransactionId": "MTN-FIN-001",
            "payer": {"partyIdType": "MSISDN", "partyId": tx.phone},
            "reason": {"code": "SUCCESS", "message": "Transaction successful"},
        }
        payload.update(overrides)
        return payload

    def test_successful_payment_flow_and_idempotent_callback_ignores_body(self):
        booking_data = self._create_booking()
        res, mocked = self._initiate(booking_data)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["payment"]["status"], "PENDING")
        self.assertEqual(res.data["payment"]["currency"], "SZL")
        mocked.assert_called_once()

        tx = PaymentTransaction.objects.get(reference=res.data["payment"]["reference"])
        booking = Booking.objects.get(reference=booking_data["reference"])
        self.assertEqual(booking.status, "HOLD")
        self.assertEqual(booking.payment_status, "PENDING")

        # Callback body claims FAILED, but the authoritative status endpoint says SUCCESSFUL.
        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(tx, status="SUCCESSFUL"),
        ):
            cb = self.client.post(
                "/api/payments/momo/callback/",
                {"referenceId": str(tx.momo_reference_id), "status": "FAILED"},
                format="json",
            )
        self.assertEqual(cb.status_code, 200)

        tx.refresh_from_db()
        booking.refresh_from_db()
        self.assertEqual(tx.status, "SUCCESSFUL")
        self.assertEqual(booking.status, "CONFIRMED")
        self.assertEqual(booking.payment_status, "PAID")
        self.assertTrue(booking.access_password)
        pin = booking.access_password

        # Duplicate callback delivery is idempotent and does not rotate the PIN.
        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(tx, status="SUCCESSFUL"),
        ):
            cb2 = self.client.put(
                f"/api/payments/momo/callback/{tx.momo_reference_id}/",
                {"referenceId": str(tx.momo_reference_id), "status": "SUCCESSFUL"},
                format="json",
            )
        self.assertEqual(cb2.status_code, 200)
        booking.refresh_from_db()
        self.assertEqual(booking.access_password, pin)
        self.assertEqual(PaymentTransaction.objects.filter(booking=booking).count(), 1)

        status_res = self.client.get(f"/api/payments/momo/status/?access_token={booking.access_token}")
        self.assertEqual(status_res.status_code, 200)
        self.assertEqual(status_res.data["payment"]["status"], "SUCCESSFUL")
        self.assertEqual(status_res.data["booking"]["access_password"], pin)
        self.assertTrue(status_res.data["booking"]["access_unlocked"])

    def test_failed_payment_releases_temporary_hold(self):
        booking_data = self._create_booking()
        res, _ = self._initiate(booking_data)
        tx = PaymentTransaction.objects.get(reference=res.data["payment"]["reference"])

        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(
                tx,
                status="FAILED",
                reason={"code": "INSUFFICIENT_FUNDS", "message": "Insufficient wallet balance"},
            ),
        ):
            status_res = self.client.get(f"/api/payments/momo/status/?payment_reference={tx.reference}")

        self.assertEqual(status_res.status_code, 200)
        self.assertEqual(status_res.data["payment"]["status"], "FAILED")
        self.assertIn("Insufficient wallet balance", status_res.data["payment"]["failure_reason"])

        tx.refresh_from_db()
        booking = Booking.objects.get(reference=booking_data["reference"])
        self.assertEqual(tx.status, "FAILED")
        self.assertEqual(booking.status, "CANCELLED")
        self.assertEqual(booking.payment_status, "FAILED")
        self.assertEqual(booking.access_password, "")

        # Slot can be reserved again immediately after failure.
        replacement = self._create_booking(email="newguest@example.sz")
        self.assertNotEqual(replacement["reference"], booking_data["reference"])

    def test_payment_timeout_expires_hold_and_releases_slot(self):
        booking_data = self._create_booking()
        res, _ = self._initiate(booking_data)
        tx = PaymentTransaction.objects.get(reference=res.data["payment"]["reference"])
        past = timezone.now() - timedelta(minutes=1)
        PaymentTransaction.objects.filter(pk=tx.pk).update(expires_at=past)
        Booking.objects.filter(reference=booking_data["reference"]).update(hold_expires_at=past)

        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(tx, status="PENDING"),
        ):
            expired = expire_overdue_payments()

        self.assertEqual(expired, 1)
        tx.refresh_from_db()
        booking = Booking.objects.get(reference=booking_data["reference"])
        self.assertEqual(tx.status, "EXPIRED")
        self.assertEqual(booking.status, "EXPIRED")
        self.assertEqual(booking.payment_status, "FAILED")

        self._create_booking(email="another@example.sz")

    def test_late_payment_is_flagged_when_slot_reallocated(self):
        booking_a = self._create_booking(email="a@example.sz", phone="+268 7600 1111")
        res_a, _ = self._initiate(booking_a, phone="+268 7600 1111")
        tx_a = PaymentTransaction.objects.get(reference=res_a.data["payment"]["reference"])
        past = timezone.now() - timedelta(minutes=1)
        PaymentTransaction.objects.filter(pk=tx_a.pk).update(expires_at=past)
        Booking.objects.filter(reference=booking_a["reference"]).update(hold_expires_at=past)
        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(tx_a, status="PENDING"),
        ):
            expire_overdue_payments()

        booking_b = self._create_booking(email="b@example.sz", phone="+268 7600 2222")
        self._initiate(booking_b, phone="+268 7600 2222")

        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(tx_a, status="SUCCESSFUL"),
        ):
            cb = self.client.post(
                "/api/payments/momo/callback/",
                {"referenceId": str(tx_a.momo_reference_id), "status": "SUCCESSFUL"},
                format="json",
            )
        self.assertEqual(cb.status_code, 200)

        tx_a.refresh_from_db()
        old_booking = Booking.objects.get(reference=booking_a["reference"])
        self.assertEqual(tx_a.status, "LATE_PAYMENT")
        self.assertTrue(tx_a.flagged_for_review)
        self.assertEqual(old_booking.status, "EXPIRED")
        self.assertEqual(old_booking.payment_status, "PAID")
        self.assertEqual(old_booking.access_password, "")

        # New customer still holds the slot.
        b = Booking.objects.get(reference=booking_b["reference"])
        self.assertEqual(b.status, "HOLD")

    def test_late_payment_accepted_if_slot_still_free(self):
        booking_data = self._create_booking()
        res, _ = self._initiate(booking_data)
        tx = PaymentTransaction.objects.get(reference=res.data["payment"]["reference"])
        past = timezone.now() - timedelta(minutes=1)
        PaymentTransaction.objects.filter(pk=tx.pk).update(expires_at=past)
        Booking.objects.filter(reference=booking_data["reference"]).update(hold_expires_at=past)
        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(tx, status="PENDING"),
        ):
            expire_overdue_payments()

        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(tx, status="SUCCESSFUL"),
        ):
            self.client.post(
                "/api/payments/momo/callback/",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )

        tx.refresh_from_db()
        booking = Booking.objects.get(reference=booking_data["reference"])
        self.assertEqual(tx.status, "SUCCESSFUL")
        self.assertIsNotNone(tx.late_payment_detected_at)
        self.assertEqual(booking.status, "CONFIRMED")
        self.assertEqual(booking.payment_status, "PAID")
        self.assertTrue(booking.access_password)

    def test_mismatched_amount_or_currency_requires_admin_review(self):
        booking_data = self._create_booking()
        res, _ = self._initiate(booking_data)
        tx = PaymentTransaction.objects.get(reference=res.data["payment"]["reference"])

        bad_remote = self._remote_status(tx, status="SUCCESSFUL", amount="1.00", currency="SZL")
        with patch.object(MomoCollectionsClient, "get_transaction_status", return_value=bad_remote):
            self.client.post(
                "/api/payments/momo/callback/",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )

        tx.refresh_from_db()
        booking = Booking.objects.get(reference=booking_data["reference"])
        self.assertEqual(tx.status, "REQUIRES_REVIEW")
        self.assertTrue(tx.flagged_for_review)
        self.assertEqual(booking.status, "HOLD")
        self.assertEqual(booking.access_password, "")

    def test_duplicate_payment_initiation_is_idempotent(self):
        booking_data = self._create_booking()
        res1, mocked1 = self._initiate(booking_data)
        res2, mocked2 = self._initiate(booking_data)
        self.assertEqual(res1.status_code, 201)
        self.assertEqual(res2.status_code, 201)
        self.assertEqual(res1.data["payment"]["reference"], res2.data["payment"]["reference"])
        self.assertEqual(PaymentTransaction.objects.filter(booking__reference=booking_data["reference"]).count(), 1)
        self.assertEqual(mocked1.call_count, 1)
        mocked2.assert_not_called()

    def test_simultaneous_booking_attempts_second_is_rejected(self):
        self._create_booking()
        res = self.client.post(
            "/api/bookings/",
            {
                "property_slug": self.prop.slug,
                "booking_type": "HOURLY",
                "date": self.booking_date,
                "start_hour": 11,
                "duration_hours": 2,
                "guests_count": 1,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 409)

    def test_polling_fallback_confirms_when_callback_is_missing(self):
        booking_data = self._create_booking()
        res, _ = self._initiate(booking_data)
        tx = PaymentTransaction.objects.get(reference=res.data["payment"]["reference"])

        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(tx, status="SUCCESSFUL"),
        ):
            result = process_pending_payments()

        self.assertGreaterEqual(result["checked"], 1)
        tx.refresh_from_db()
        booking = Booking.objects.get(reference=booking_data["reference"])
        self.assertEqual(tx.status, "SUCCESSFUL")
        self.assertEqual(booking.status, "CONFIRMED")
        self.assertTrue(booking.access_password)

    def test_callback_secret_is_enforced_when_configured(self):
        booking_data = self._create_booking()
        res, _ = self._initiate(booking_data)
        tx = PaymentTransaction.objects.get(reference=res.data["payment"]["reference"])
        with override_settings(MOMO_CALLBACK_SECRET="top-secret"):
            denied = self.client.post(
                "/api/payments/momo/callback/",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )
            self.assertEqual(denied.status_code, 403)
            with patch.object(
                MomoCollectionsClient,
                "get_transaction_status",
                return_value=self._remote_status(tx, status="PENDING"),
            ):
                allowed = self.client.post(
                    f"/api/payments/momo/callback/?secret=top-secret",
                    {"referenceId": str(tx.momo_reference_id)},
                    format="json",
                )
            self.assertEqual(allowed.status_code, 200)

    def test_refund_flow_and_admin_permissions(self):
        booking_data = self._create_booking()
        res, _ = self._initiate(booking_data)
        tx = PaymentTransaction.objects.get(reference=res.data["payment"]["reference"])
        with patch.object(
            MomoCollectionsClient,
            "get_transaction_status",
            return_value=self._remote_status(tx, status="SUCCESSFUL"),
        ):
            self.client.post(
                "/api/payments/momo/callback/",
                {"referenceId": str(tx.momo_reference_id)},
                format="json",
            )
        tx.refresh_from_db()
        self.assertEqual(tx.status, "SUCCESSFUL")

        # Anonymous cannot access admin payments.
        self.client.force_authenticate(user=None)
        anon = self.client.get("/api/admin/payments/")
        self.assertEqual(anon.status_code, 401)

        self.client.force_authenticate(user=self.admin)
        listing = self.client.get("/api/admin/payments/")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.data[0]["reference"], tx.reference)

        with patch.object(
            MomoDisbursementClient,
            "refund",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ) as mocked_refund:
            refund_res = self.client.post(
                f"/api/admin/payments/{tx.id}/refund/",
                {"reason": "Late payment refund"},
                format="json",
            )
        self.assertEqual(refund_res.status_code, 200, refund_res.data)
        self.assertEqual(refund_res.data["status"], "REFUND_PENDING")
        mocked_refund.assert_called_once()

        with patch.object(
            MomoDisbursementClient,
            "get_refund_status",
            return_value={"status": "SUCCESSFUL"},
        ):
            refreshed = self.client.post(f"/api/admin/payments/{tx.id}/refresh/", {}, format="json")
        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(refreshed.data["status"], "REFUNDED")
        tx.refresh_from_db()
        booking = Booking.objects.get(reference=booking_data["reference"])
        self.assertEqual(booking.payment_status, "REFUNDED")
        self.assertEqual(booking.status, "CANCELLED")

    def test_unconfigured_momo_returns_service_unavailable(self):
        booking_data = self._create_booking()
        with override_settings(MOMO_SUBSCRIPTION_KEY="", MOMO_API_USER="", MOMO_API_KEY=""):
            res = self.client.post(
                "/api/payments/momo/initiate/",
                {"access_token": booking_data["access_token"], "phone": "+268 7600 1122"},
                format="json",
            )
        self.assertEqual(res.status_code, 503)
        self.assertIn("not configured", res.data["detail"].lower())

    def test_payment_endpoints_require_verified_authenticated_owner(self):
        booking_data = self._create_booking()
        owner = Customer.objects.get(phone="+268 7600 1122")
        payload = {"access_token": booking_data["access_token"], "phone": "+268 7600 1122"}

        self.client.force_authenticate(user=None)
        anonymous = self.client.post("/api/payments/momo/initiate/", payload, format="json")
        self.assertEqual(anonymous.status_code, 401)
        anonymous_status = self.client.get(
            f"/api/payments/momo/status/?access_token={booking_data['access_token']}"
        )
        self.assertEqual(anonymous_status.status_code, 401)

        unverified = self._create_customer(email="unverified@example.sz", phone="+268 7600 3344", verified=False)
        self.client.force_authenticate(user=unverified.user)
        blocked = self.client.post("/api/payments/momo/initiate/", payload, format="json")
        self.assertEqual(blocked.status_code, 403, blocked.data)
        self.assertEqual(blocked.data["code"], "identity_verification_required")

        other = self._create_customer(email="other@example.sz", phone="+268 7600 5566")
        self.client.force_authenticate(user=other.user)
        hidden_init = self.client.post("/api/payments/momo/initiate/", payload, format="json")
        self.assertEqual(hidden_init.status_code, 404)
        hidden_status = self.client.get(
            f"/api/payments/momo/status/?access_token={booking_data['access_token']}"
        )
        self.assertEqual(hidden_status.status_code, 404)

        self.client.force_authenticate(user=owner.user)
        initiated, _ = self._initiate(booking_data)
        self.assertEqual(initiated.status_code, 201, initiated.data)
        owner_status = self.client.get(
            f"/api/payments/momo/status/?access_token={booking_data['access_token']}"
        )
        self.assertEqual(owner_status.status_code, 200)
