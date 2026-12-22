from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Booking, Customer
from apps.locations.models import Location
from apps.properties.models import Property


class RoomzaBookingAndSecurityTests(TestCase):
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
        self.tomorrow = (timezone.localdate() + timedelta(days=2)).isoformat()
        self.bongani_user, self.bongani = self._create_customer(
            "Bongani Dlamini", "bongani@example.sz", "+268 7600 1122"
        )

    def _create_customer(self, full_name, email, phone, verified=True):
        user = self.User.objects.create_user(username=email, email=email, password="StrongPass123!")
        customer = Customer.objects.create(
            user=user,
            full_name=full_name,
            email=email,
            phone=phone,
            whatsapp_number=phone,
            identity_status="VERIFIED" if verified else "PENDING",
            identity_verified_at=timezone.now() if verified else None,
        )
        return user, customer

    def test_hourly_booking_pricing_overlap_and_password_concealment(self):
        # 1. Create a 2-hour booking at 10:00 -> should cost E100.00 and NOT reveal access_password
        self.client.force_authenticate(user=self.bongani_user)
        res = self.client.post(
            "/api/bookings/",
            {
                "property_slug": self.prop.slug,
                "booking_type": "HOURLY",
                "date": self.tomorrow,
                "start_hour": 10,
                "duration_hours": 2,
                "guests_count": 1,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(Decimal(res.data["total_price"]), Decimal("100.00"))
        self.assertEqual(res.data["status"], "HOLD")
        self.assertIsNone(res.data["access_password"])

        ref = res.data["reference"]
        token = res.data["access_token"]

        # 2. Overlapping booking 11:00 - 13:00 must be rejected with 409 Conflict
        other_user, _ = self._create_customer("Another Guest", "guest2@example.sz", "+268 7600 9999")
        self.client.force_authenticate(user=other_user)
        overlap = self.client.post(
            "/api/bookings/",
            {
                "property_slug": self.prop.slug,
                "booking_type": "HOURLY",
                "date": self.tomorrow,
                "start_hour": 11,
                "duration_hours": 2,
                "guests_count": 1,
            },
            format="json",
        )
        self.assertEqual(overlap.status_code, 409)

        # 3. Lookup before confirmation must NOT reveal access_password even if set internally
        booking = Booking.objects.get(reference=ref)
        booking.access_password = "998877"
        booking.save()

        self.client.force_authenticate(user=self.bongani_user)
        lookup_pending = self.client.get(f"/api/bookings/lookup/?token={token}")
        self.assertEqual(lookup_pending.status_code, 200)
        self.assertIsNone(lookup_pending.data["access_password"])

        # Other customers cannot see this booking.
        self.client.force_authenticate(user=other_user)
        other_lookup = self.client.get(f"/api/bookings/lookup/?token={token}")
        self.assertEqual(other_lookup.status_code, 404)
        other_ref_lookup = self.client.get(f"/api/bookings/lookup/?reference={ref}")
        self.assertEqual(other_ref_lookup.status_code, 404)

        # 4. Admin confirms booking -> owner lookup now reveals access_password
        self.client.force_authenticate(user=self.admin)
        confirm_res = self.client.post(
            f"/api/admin/bookings/{booking.id}/confirm/",
            {"access_password": "654321"},
            format="json",
        )
        self.assertEqual(confirm_res.status_code, 200)

        self.client.force_authenticate(user=self.bongani_user)
        lookup_confirmed = self.client.get(f"/api/bookings/lookup/?reference={ref}")
        self.assertEqual(lookup_confirmed.status_code, 200)
        self.assertEqual(lookup_confirmed.data["access_password"], "654321")
        self.assertTrue(lookup_confirmed.data["access_unlocked"])

    def test_overnight_pricing_and_hourly_slot_blocking(self):
        self.client.force_authenticate(user=self.bongani_user)
        res = self.client.post(
            "/api/bookings/",
            {
                "property_slug": self.prop.slug,
                "booking_type": "OVERNIGHT",
                "date": self.tomorrow,
                "nights": 2,
                "guests_count": 2,
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(Decimal(res.data["total_price"]), Decimal("400.00"))

        # Check availability on that date: 19:00 onwards must be unavailable, while 18:00 is still free
        self.client.force_authenticate(user=None)
        avail = self.client.get(f"/api/properties/{self.prop.slug}/availability/?date={self.tomorrow}")
        self.assertEqual(avail.status_code, 200)
        slots = {s["hour"]: s for s in avail.data["hourly_slots"]}
        self.assertTrue(slots[18]["available"])
        self.assertFalse(slots[19]["available"])

    def test_anonymous_and_unverified_customers_cannot_book_or_lookup(self):
        payload = {
            "property_slug": self.prop.slug,
            "booking_type": "OVERNIGHT",
            "date": self.tomorrow,
            "nights": 1,
            "guests_count": 1,
        }
        anonymous = self.client.post("/api/bookings/", payload, format="json")
        self.assertEqual(anonymous.status_code, 401)

        unverified_user, _ = self._create_customer(
            "Unverified Guest", "unverified@example.sz", "+268 7600 0000", verified=False
        )
        self.client.force_authenticate(user=unverified_user)
        unverified = self.client.post("/api/bookings/", payload, format="json")
        self.assertEqual(unverified.status_code, 403)
        self.assertEqual(unverified.data["code"], "identity_verification_required")

        admin_like_user = self.User.objects.create_user(
            username="staff-without-customer", email="staff@example.sz", password="StrongPass123!"
        )
        self.client.force_authenticate(user=admin_like_user)
        no_customer = self.client.post("/api/bookings/", payload, format="json")
        self.assertEqual(no_customer.status_code, 403)
        self.assertEqual(no_customer.data["code"], "customer_account_required")

        self.client.force_authenticate(user=None)
        lookup = self.client.get("/api/bookings/lookup/?reference=RMZ-TEST123")
        self.assertEqual(lookup.status_code, 401)
