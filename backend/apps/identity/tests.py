import hashlib
import hmac
import json
import shutil
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Customer
from apps.core.crypto import decrypt_text
from apps.core.storage import private_storage

from .models import IdentityAuditLog, RegistrationSession
from .services import create_registration_session, purge_expired_documents


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"roomza-test-image"
PDF_BYTES = b"%PDF-1.4\nroomza-test-document"


def _file(name="id.png", content=PNG_BYTES, content_type="image/png"):
    return SimpleUploadedFile(name, content, content_type=content_type)


IDENTITY_TEST_SETTINGS = dict(
    IDENTITY_WEBHOOK_SECRET="identity-webhook-secret",
    IDENTITY_ENCRYPTION_KEY="unit-test-encryption-key",
    IDENTITY_SESSION_TTL_MINUTES=30,
    IDENTITY_DOCUMENT_MAX_MB=2,
    IDENTITY_RETENTION_DAYS=1,
    IDENTITY_CONSENT_VERSION="test-2026-01",
    ROOMZA_PUBLIC_BASE_URL="https://roomza.example",
)


@override_settings(**IDENTITY_TEST_SETTINGS)
class IdentityFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.addCleanup(self._cleanup_private_files)
        User = get_user_model()
        self.admin = User.objects.create_superuser("identity-admin", "admin@roomza.sz", "StrongPass123!")
        self.regular = User.objects.create_user("regular", "regular@roomza.sz", "StrongPass123!")

    def _cleanup_private_files(self):
        for session in RegistrationSession.objects.all():
            for field_name in ("id_document", "selfie"):
                field = getattr(session, field_name)
                if field:
                    try:
                        field.delete(save=False)
                    except Exception:
                        pass

    def _submit(self, token, **overrides):
        payload = {
            "full_name": "Sipho Dlamini",
            "email": "sipho@example.sz",
            "password": "StrongPass123!",
            "residential_address": "12 Ngwane Park, Manzini, Eswatini",
            "consent": "true",
            "id_document": _file("national-id.pdf", PDF_BYTES, "application/pdf"),
            "selfie": _file("selfie.png"),
        }
        payload.update(overrides)
        return self.client.post(
            f"/api/identity/registration/{token}/submit/",
            payload,
            format="multipart",
        )

    @override_settings(IDENTITY_PROVIDER="mock", IDENTITY_ALLOW_MOCK=True, DEBUG=True)
    def test_mock_registration_submission_encryption_and_signed_webhook(self):
        session = create_registration_session("+268 7600 1122", full_name="Sipho Dlamini", email="sipho@example.sz")
        token = session.token

        public = self.client.get(f"/api/identity/registration/{token}/")
        self.assertEqual(public.status_code, 200)
        self.assertNotIn("residential_address", public.data)
        self.assertEqual(public.data["status"], "NOT_STARTED")

        res = self._submit(token)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["status"], "PENDING")
        self.assertTrue(res.data["account_linked"])
        self.assertIn("access", res.data)
        self.assertIn("refresh", res.data)
        self.assertEqual(res.data["customer"]["email"], "sipho@example.sz")
        self.assertEqual(res.data["customer"]["identity_status"], "PENDING")
        session.refresh_from_db()
        self.assertEqual(session.status, "PENDING")
        self.assertEqual(session.provider, "mock")
        self.assertTrue(session.provider_reference.startswith("mock-"))
        self.assertTrue(session.id_document.name.startswith("identity/id_documents/"))
        self.assertTrue(private_storage.exists(session.id_document.name))
        with self.assertRaises(ValueError):
            session.id_document.url
        self.assertNotIn("Ngwane Park", session.residential_address_encrypted)
        self.assertEqual(decrypt_text(session.residential_address_encrypted), "12 Ngwane Park, Manzini, Eswatini")

        customer = Customer.objects.get(whatsapp_number="26876001122")
        self.assertEqual(customer.identity_status, "PENDING")
        self.assertIsNotNone(customer.user_id)
        self.assertTrue(customer.has_account)
        self.assertFalse(customer.can_book)
        self.assertEqual(decrypt_text(customer.residential_address_encrypted), "12 Ngwane Park, Manzini, Eswatini")

        # Re-submitting the same link is rejected.
        again = self._submit(token)
        self.assertEqual(again.status_code, 409, again.data)

        payload = {
            "reference": session.provider_reference,
            "status": "VERIFIED",
            "simulated": True,
        }
        raw = json.dumps(payload).encode("utf-8")
        signature = hmac.new(IDENTITY_TEST_SETTINGS["IDENTITY_WEBHOOK_SECRET"].encode(), raw, hashlib.sha256).hexdigest()
        webhook = self.client.post(
            "/api/identity/webhook/mock/",
            data=raw,
            content_type="application/json",
            HTTP_X_IDENTITY_SIGNATURE=f"sha256={signature}",
        )
        self.assertEqual(webhook.status_code, 200, webhook.data)
        session.refresh_from_db()
        customer.refresh_from_db()
        self.assertEqual(session.status, "VERIFIED")
        self.assertEqual(customer.identity_status, "VERIFIED")
        self.assertIsNotNone(customer.identity_verified_at)
        self.assertTrue(customer.can_book)
        self.assertTrue(customer.identity_result.get("summary", {}).get("simulated"))

        # Duplicate callback is idempotent and does not downgrade verification.
        duplicate = self.client.post(
            "/api/identity/webhook/mock/",
            data=raw,
            content_type="application/json",
            HTTP_X_IDENTITY_SIGNATURE=signature,
        )
        self.assertEqual(duplicate.status_code, 200, duplicate.data)
        session.refresh_from_db()
        self.assertEqual(session.status, "VERIFIED")

        bad = self.client.post(
            "/api/identity/webhook/mock/",
            data=raw,
            content_type="application/json",
            HTTP_X_IDENTITY_SIGNATURE="sha256=" + "0" * 64,
        )
        self.assertEqual(bad.status_code, 403)

    @override_settings(IDENTITY_PROVIDER="manual")
    def test_manual_review_flow_admin_permissions_and_document_purge(self):
        session = create_registration_session("+268 7600 3344", full_name="Thandi Maseko")
        res = self._submit(
            session.token,
            full_name="Thandi Maseko",
            email="thandi@example.sz",
            residential_address="Mbabane, Eswatini",
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["status"], "MANUAL_REVIEW")
        self.assertTrue(res.data["account_linked"])
        self.assertIn("access", res.data)
        session.refresh_from_db()
        self.assertEqual(session.provider, "manual")
        customer = Customer.objects.get(whatsapp_number="26876003344")
        self.assertEqual(customer.identity_status, "MANUAL_REVIEW")
        self.assertIsNotNone(customer.user_id)
        self.assertFalse(customer.can_book)
        self.assertTrue(IdentityAuditLog.objects.filter(session=session, action="session.submitted").exists())

        # Public/unauthenticated users cannot access the admin review endpoint.
        self.client.force_authenticate(user=self.regular)
        denied = self.client.post(f"/api/admin/identity/registrations/{session.id}/review/", {"decision": "VERIFIED", "note": "ok"})
        self.assertEqual(denied.status_code, 403)

        self.client.force_authenticate(user=self.admin)
        listing = self.client.get("/api/admin/identity/registrations/?status=MANUAL_REVIEW")
        self.assertEqual(listing.status_code, 200)
        rows = listing.data["results"] if isinstance(listing.data, dict) else listing.data
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "MANUAL_REVIEW")

        docs = self.client.get(f"/api/admin/identity/registrations/{session.id}/documents/?kind=id_document")
        self.assertEqual(docs.status_code, 200)
        # Close the streamed response so Windows releases the private file handle before retention purge.
        list(docs.streaming_content)
        docs.close()

        missing_note = self.client.post(f"/api/admin/identity/registrations/{session.id}/review/", {"decision": "VERIFIED"})
        self.assertEqual(missing_note.status_code, 400)

        review = self.client.post(
            f"/api/admin/identity/registrations/{session.id}/review/",
            {"decision": "VERIFIED", "note": "Checked original national ID and selfie against submitted details."},
        )
        self.assertEqual(review.status_code, 200, review.data)
        self.assertEqual(review.data["status"], "VERIFIED")
        session.refresh_from_db()
        customer.refresh_from_db()
        self.assertEqual(session.status, "VERIFIED")
        self.assertEqual(customer.identity_status, "VERIFIED")
        self.assertIsNotNone(customer.identity_verified_at)
        self.assertTrue(customer.can_book)

        # Completed sessions cannot be reviewed again.
        second = self.client.post(
            f"/api/admin/identity/registrations/{session.id}/review/",
            {"decision": "FAILED", "note": "Changed mind"},
        )
        self.assertEqual(second.status_code, 409)

        # Retention purge deletes both files and private-storage references.
        document_name = session.id_document.name
        selfie_name = session.selfie.name
        RegistrationSession.objects.filter(pk=session.pk).update(
            completed_at=timezone.now() - timedelta(days=5)
        )
        purged = purge_expired_documents()
        self.assertEqual(purged, 1)
        self.assertFalse(private_storage.exists(document_name))
        self.assertFalse(private_storage.exists(selfie_name))
        session.refresh_from_db()
        self.assertEqual(session.id_document.name, "")
        self.assertEqual(session.selfie.name, "")
        self.assertIsNotNone(session.documents_purged_at)
        self.assertFalse(session.residential_address_encrypted and "Mbabane" in session.residential_address_encrypted)

    @override_settings(IDENTITY_PROVIDER="manual")
    def test_invalid_file_type_and_expired_link_are_rejected(self):
        session = create_registration_session("+268 7600 5566", full_name="Expired User")
        missing_password = self._submit(session.token, password="")
        self.assertEqual(missing_password.status_code, 400, missing_password.data)
        self.assertEqual(missing_password.data["code"], "password_required")
        bad = self._submit(
            session.token,
            id_document=_file("id.exe", b"MZ-not-an-id", "application/octet-stream"),
        )
        self.assertEqual(bad.status_code, 400, bad.data)
        self.assertEqual(bad.data["code"], "invalid_file_type")
        self.assertEqual(RegistrationSession.objects.get(pk=session.pk).status, "NOT_STARTED")

        RegistrationSession.objects.filter(pk=session.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )
        expired = self._submit(session.token)
        self.assertEqual(expired.status_code, 410, expired.data)
        self.assertEqual(expired.data["code"], "link_expired")

    @override_settings(IDENTITY_PROVIDER="manual")
    def test_unknown_or_expired_registration_token_returns_404(self):
        res = self.client.get("/api/identity/registration/not-a-real-token/")
        self.assertEqual(res.status_code, 404)
        submit = self._submit("not-a-real-token")
        self.assertEqual(submit.status_code, 404)

    @override_settings(IDENTITY_PROVIDER="manual")
    def test_website_customer_registration_login_me_and_duplicate_protection(self):
        payload = {
            "full_name": "Nomsa Mamba",
            "email": "nomsa@example.sz",
            "whatsapp_number": "+268 7600 7788",
            "password": "StrongPass123!",
            "residential_address": "Fairview, Manzini, Eswatini",
            "consent": "true",
            "id_document": _file("nomsa-id.pdf", PDF_BYTES, "application/pdf"),
            "selfie": _file("nomsa-selfie.png"),
        }
        registered = self.client.post("/api/auth/customer/register/", payload, format="multipart")
        self.assertEqual(registered.status_code, 201, registered.data)
        self.assertIn("access", registered.data)
        self.assertIn("refresh", registered.data)
        self.assertEqual(registered.data["customer"]["email"], "nomsa@example.sz")
        self.assertTrue(registered.data["customer"]["has_account"])
        self.assertFalse(registered.data["customer"]["identity_verified"])
        self.assertEqual(registered.data["registration"]["status"], "MANUAL_REVIEW")

        customer = Customer.objects.get(whatsapp_number="26876007788")
        self.assertIsNotNone(customer.user_id)
        self.assertEqual(customer.user.email, "nomsa@example.sz")

        duplicate = self.client.post(
            "/api/auth/customer/register/",
            {**payload, "whatsapp_number": "+268 7600 8899"},
            format="multipart",
        )
        self.assertEqual(duplicate.status_code, 409, duplicate.data)

        bad_login = self.client.post(
            "/api/auth/customer/login/",
            {"identifier": "nomsa@example.sz", "password": "WrongPass123!"},
            format="json",
        )
        self.assertEqual(bad_login.status_code, 401)

        login = self.client.post(
            "/api/auth/customer/login/",
            {"identifier": "nomsa@example.sz", "password": "StrongPass123!"},
            format="json",
        )
        self.assertEqual(login.status_code, 200, login.data)
        access = login.data["access"]

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        me = self.client.get("/api/auth/customer/me/")
        self.assertEqual(me.status_code, 200, me.data)
        self.assertEqual(me.data["email"], "nomsa@example.sz")
        self.assertFalse(me.data["can_book"])

        self.client.credentials()
        anonymous_me = self.client.get("/api/auth/customer/me/")
        self.assertEqual(anonymous_me.status_code, 401)

    @override_settings(IDENTITY_PROVIDER="manual", WHATSAPP_ACCESS_TOKEN="", WHATSAPP_PHONE_NUMBER_ID="")
    def test_whatsapp_login_link_links_existing_website_account(self):
        owner = get_user_model().objects.create_user(
            username="existing@example.sz", email="existing@example.sz", password="StrongPass123!"
        )
        website_customer = Customer.objects.create(
            user=owner,
            full_name="Existing Customer",
            email="existing@example.sz",
            phone="+268 7600 1234",
            identity_status="VERIFIED",
            identity_verified_at=timezone.now(),
        )
        duplicate_unlinked = Customer.objects.create(
            full_name="Existing Customer",
            email="existing@example.sz",
            phone="+268 7611 4321",
            whatsapp_number="26876114321",
            identity_status="NOT_STARTED",
        )
        session = create_registration_session("+268 7611 4321", full_name="Existing Customer", email="existing@example.sz")

        bad = self.client.post(
            f"/api/identity/registration/{session.token}/login/",
            {"identifier": "existing@example.sz", "password": "WrongPass123!"},
            format="json",
        )
        self.assertEqual(bad.status_code, 401, bad.data)
        session.refresh_from_db()
        self.assertEqual(session.status, "NOT_STARTED")

        linked = self.client.post(
            f"/api/identity/registration/{session.token}/login/",
            {"identifier": "existing@example.sz", "password": "StrongPass123!"},
            format="json",
        )
        self.assertEqual(linked.status_code, 200, linked.data)
        self.assertEqual(linked.data["status"], "VERIFIED")
        self.assertEqual(linked.data["customer"]["id"], website_customer.id)
        self.assertTrue(linked.data["customer"]["account_linked"])
        self.assertTrue(linked.data["customer"]["can_book"])
        self.assertIn("access", linked.data)

        website_customer.refresh_from_db()
        self.assertEqual(website_customer.user_id, owner.id)
        self.assertEqual(website_customer.whatsapp_number, "26876114321")
        self.assertFalse(Customer.objects.filter(pk=duplicate_unlinked.pk).exists())
        self.assertFalse(RegistrationSession.objects.get(pk=session.pk).is_expired)

        # Repeating the same link request is safe and returns the same linked account.
        linked_again = self.client.post(
            f"/api/identity/registration/{session.token}/login/",
            {"identifier": "26876114321", "password": "StrongPass123!"},
            format="json",
        )
        self.assertEqual(linked_again.status_code, 200, linked_again.data)
        self.assertEqual(linked_again.data["customer"]["id"], website_customer.id)
