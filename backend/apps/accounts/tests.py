import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Customer
from apps.core.phone import normalize_phone

from .models import EmailLoginCode


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_HOST="smtp.test.local",
    EMAIL_PORT=587,
    EMAIL_USE_TLS=True,
    EMAIL_HOST_USER="roomza@example.test",
    EMAIL_HOST_PASSWORD="test-password",
    DEFAULT_FROM_EMAIL="ROOMZA <roomza@example.test>",
    EMAIL_CODE_TTL_MINUTES=10,
    EMAIL_CODE_RESEND_SECONDS=60,
    EMAIL_CODE_MAX_ATTEMPTS=5,
)
class CustomerEmailLoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.User = get_user_model()
        self.user = self.User.objects.create_user(
            username="emailuser@example.sz",
            email="emailuser@example.sz",
            password="StrongPass123!",
            first_name="Email",
            last_name="User",
        )
        self.customer = Customer.objects.create(
            user=self.user,
            full_name="Email User",
            email="emailuser@example.sz",
            phone="+268 7600 5555",
            whatsapp_number=normalize_phone("+268 7600 5555"),
            identity_status="VERIFIED",
            identity_verified_at=timezone.now(),
        )

    def _request_code(self, email="emailuser@example.sz"):
        return self.client.post(
            "/api/auth/customer/email/request-code/",
            {"email": email},
            format="json",
        )

    def _latest_code(self):
        self.assertGreaterEqual(len(mail.outbox), 1)
        match = re.search(r"\b(\d{6})\b", mail.outbox[-1].body)
        self.assertIsNotNone(match)
        return match.group(1)

    def _verify_code(self, code, email="emailuser@example.sz"):
        return self.client.post(
            "/api/auth/customer/email/verify-code/",
            {"email": email, "code": code},
            format="json",
        )

    def test_email_code_login_sends_verifies_once_and_marks_email_verified(self):
        requested = self._request_code("EmailUser@Example.SZ")
        self.assertEqual(requested.status_code, 200, requested.data)
        self.assertIn("If a ROOMZA customer account exists", requested.data["detail"])
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["emailuser@example.sz"])
        self.assertIn("ROOMZA", email.subject)
        code = self._latest_code()
        self.assertEqual(EmailLoginCode.objects.filter(customer=self.customer).count(), 1)
        self.assertNotIn(code, EmailLoginCode.objects.get(customer=self.customer).code_hash)

        wrong = self._verify_code("000000" if code != "000000" else "111111")
        self.assertEqual(wrong.status_code, 401, wrong.data)
        self.assertEqual(wrong.data["code"], "invalid_code")
        self.assertEqual(EmailLoginCode.objects.get(customer=self.customer).attempts, 1)

        verified = self._verify_code(code)
        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertIn("access", verified.data)
        self.assertIn("refresh", verified.data)
        self.assertEqual(verified.data["customer"]["email"], "emailuser@example.sz")
        self.assertTrue(verified.data["customer"]["email_verified"])
        self.assertIsNotNone(verified.data["customer"]["email_verified_at"])
        self.customer.refresh_from_db()
        self.assertIsNotNone(self.customer.email_verified_at)

        reused = self._verify_code(code)
        self.assertEqual(reused.status_code, 401, reused.data)
        self.assertEqual(reused.data["code"], "code_expired")

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {verified.data['access']}")
        profile = self.client.get("/api/auth/customer/me/")
        self.assertEqual(profile.status_code, 200, profile.data)
        self.assertTrue(profile.data["email_verified"])

    def test_unknown_or_unlinked_email_gets_generic_response_and_no_email(self):
        requested = self._request_code("nobody@example.sz")
        self.assertEqual(requested.status_code, 200, requested.data)
        self.assertIn("If a ROOMZA customer account exists", requested.data["detail"])
        self.assertEqual(len(mail.outbox), 0)
        verify = self._verify_code("123456", "nobody@example.sz")
        self.assertEqual(verify.status_code, 401, verify.data)
        self.assertEqual(verify.data["code"], "invalid_code")
        invalid = self._request_code("not-an-email")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.data["code"], "invalid_email")

    def test_code_resend_cooldown_expiry_and_attempt_limit(self):
        first = self._request_code()
        self.assertEqual(first.status_code, 200, first.data)
        cooldown = self._request_code()
        self.assertEqual(cooldown.status_code, 429, cooldown.data)
        self.assertEqual(cooldown.data["code"], "code_recently_sent")
        self.assertEqual(len(mail.outbox), 1)

        row = EmailLoginCode.objects.get(customer=self.customer)
        EmailLoginCode.objects.filter(pk=row.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        expired = self._verify_code(self._latest_code())
        self.assertEqual(expired.status_code, 401, expired.data)
        self.assertEqual(expired.data["code"], "code_expired")

        EmailLoginCode.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(minutes=5))
        second = self._request_code()
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(len(mail.outbox), 2)
        new_code = self._latest_code()
        wrong_code = "000000" if new_code != "000000" else "111111"
        for _ in range(5):
            attempted = self._verify_code(wrong_code)
            self.assertEqual(attempted.status_code, 401, attempted.data)
        self.assertEqual(EmailLoginCode.objects.filter(customer=self.customer, used_at__isnull=True).count(), 0)
        blocked = self._verify_code(new_code)
        self.assertEqual(blocked.status_code, 401, blocked.data)
        self.assertEqual(blocked.data["code"], "code_expired")

    def test_delivery_failure_returns_503_and_removes_unsent_code(self):
        with patch("apps.accounts.services.send_mail", side_effect=OSError("SMTP unavailable")):
            failed = self._request_code()
        self.assertEqual(failed.status_code, 503, failed.data)
        self.assertEqual(failed.data["code"], "email_delivery_failed")
        self.assertEqual(EmailLoginCode.objects.filter(customer=self.customer).count(), 0)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend", EMAIL_HOST="")
    def test_email_not_configured_is_reported_safely(self):
        not_configured = self._request_code()
        self.assertEqual(not_configured.status_code, 503, not_configured.data)
        self.assertEqual(not_configured.data["code"], "email_not_configured")
        self.assertEqual(len(mail.outbox), 0)

    def test_password_login_still_works(self):
        response = self.client.post(
            "/api/auth/customer/login/",
            {"identifier": "emailuser@example.sz", "password": "StrongPass123!"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("access", response.data)
        self.assertEqual(response.data["customer"]["email"], "emailuser@example.sz")
