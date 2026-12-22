import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Booking, Customer
from apps.identity.models import RegistrationSession
from apps.locations.models import Location
from apps.payments.models import PaymentTransaction
from apps.payments.momo import MomoCollectionsClient
from apps.payments.services import reconcile_transaction
from apps.properties.models import Property

from .ai import LLMResponse, OpenAIProvider, ScriptedAIProvider, run_agent
from .client import WhatsAppCloudClient
from .models import SupportEscalation, WhatsAppConversation, WhatsAppMessage
from .services import (
    get_or_create_conversation,
    notify_booking_payment,
    process_webhook_payload,
)
from .tools import ToolContext, execute_tool, resolve_customer_by_phone


WA_TEST_SETTINGS = dict(
    DEBUG=True,
    WHATSAPP_ACCESS_TOKEN="test-wa-token",
    WHATSAPP_PHONE_NUMBER_ID="1234567890",
    WHATSAPP_BUSINESS_ACCOUNT_ID="waba-test",
    WHATSAPP_VERIFY_TOKEN="verify-token",
    META_APP_SECRET="meta-app-secret",
    WHATSAPP_API_VERSION="v21.0",
    WHATSAPP_GRAPH_BASE_URL="https://graph.example.test",
    WHATSAPP_RATE_LIMIT_PER_MINUTE=100,
    WHATSAPP_CONVERSATION_TTL_SECONDS=1800,
    WHATSAPP_REQUEST_TIMEOUT_SECONDS=5,
    WHATSAPP_MAX_TEXT_LENGTH=4000,
    WHATSAPP_MEDIA_MAX_MB=2,
    ROOMZA_PUBLIC_BASE_URL="https://roomza.example",
    AI_PROVIDER="openai",
    OPENAI_API_KEY="",
    AI_LOCAL_FALLBACK=True,
    AI_HISTORY_LIMIT=20,
    AI_MAX_TOOL_ROUNDS=5,
    IDENTITY_PROVIDER="manual",
    IDENTITY_ALLOW_MOCK=True,
    IDENTITY_ENCRYPTION_KEY="unit-test-encryption-key",
    IDENTITY_SESSION_TTL_MINUTES=30,
    IDENTITY_RETENTION_DAYS=30,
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
)


@override_settings(**WA_TEST_SETTINGS)
class WhatsAppBaseTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.location = Location.objects.create(name="Ngwane Park", slug="ngwane-park", region="Manzini")
        self.prop = Property.objects.create(
            location=self.location,
            title="Obsidian Test Suite",
            slug="obsidian-test-suite",
            description="Test luxury suite for WhatsApp flows",
            hourly_rate=Decimal("50.00"),
            overnight_rate=Decimal("200.00"),
        )
        User = get_user_model()
        self.User = User
        self.admin = User.objects.create_superuser("wa-admin", "admin@roomza.sz", "StrongPass123!")
        self.regular = User.objects.create_user("wa-user", "user@roomza.sz", "StrongPass123!")
        verified_user = User.objects.create_user(
            username="verified@example.sz", email="verified@example.sz", password="StrongPass123!"
        )
        other_user = User.objects.create_user(
            username="other@example.sz", email="other@example.sz", password="StrongPass123!"
        )
        self.verified = Customer.objects.create(
            user=verified_user,
            full_name="Verified Guest",
            email="verified@example.sz",
            phone="+268 7600 1122",
            whatsapp_number="26876001122",
            identity_status="VERIFIED",
            identity_verified_at=timezone.now(),
        )
        self.other = Customer.objects.create(
            user=other_user,
            full_name="Other Guest",
            email="other@example.sz",
            phone="+268 7600 7788",
            whatsapp_number="26876007788",
            identity_status="VERIFIED",
            identity_verified_at=timezone.now(),
        )
        self.booking_date = (timezone.localdate() + timedelta(days=3)).isoformat()

    def _clear_media(self):
        for msg in WhatsAppMessage.objects.exclude(media_file=""):
            try:
                msg.media_file.delete(save=False)
            except Exception:
                pass

    def _payload(self, text="Hello", *, wa_id="26876001122", msg_id="wamid.in.1", profile_name="Verified Guest", message_type="text"):
        if message_type == "text":
            message = {"from": wa_id, "id": msg_id, "timestamp": "1766000000", "type": "text", "text": {"body": text}}
        else:
            message = {"from": wa_id, "id": msg_id, "timestamp": "1766000000", "type": message_type}
        return {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "waba-test",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "metadata": {"display_phone_number": "26876000000", "phone_number_id": "1234567890"},
                                "contacts": [{"profile": {"name": profile_name}, "wa_id": wa_id}],
                                "messages": [message],
                            },
                        }
                    ],
                }
            ],
        }

    def _post_webhook(self, payload, *, secret="meta-app-secret"):
        raw = json.dumps(payload).encode("utf-8")
        sig = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        return self.client.post(
            "/api/whatsapp/webhook/",
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=f"sha256={sig}",
        )


class WhatsAppWebhookTests(WhatsAppBaseTests):
    def test_webhook_verification_and_signature_enforcement(self):
        ok = self.client.get("/api/whatsapp/webhook/?hub.mode=subscribe&hub.verify_token=verify-token&hub.challenge=challenge-123")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.content, b"challenge-123")

        bad_token = self.client.get("/api/whatsapp/webhook/?hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=challenge-123")
        self.assertEqual(bad_token.status_code, 403)

        raw = json.dumps(self._payload()).encode("utf-8")
        bad_sig = self.client.post(
            "/api/whatsapp/webhook/",
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256="sha256=" + "0" * 64,
        )
        self.assertEqual(bad_sig.status_code, 403)
        self.assertEqual(WhatsAppConversation.objects.count(), 0)

    def test_signed_text_webhook_is_processed_and_duplicate_is_ignored(self):
        payload = self._payload("Hello ROOMZA")
        with patch.object(WhatsAppCloudClient, "send_text", return_value="wamid.out.1") as send_mock, patch.object(
            WhatsAppCloudClient, "mark_read", return_value=True
        ), patch("apps.whatsapp.services.run_agent", return_value="Hello! How can I help?") as agent_mock:
            res = self._post_webhook(payload)
            self.assertEqual(res.status_code, 200, res.data)
            self.assertEqual(res.data["summary"]["messages"], 1)
            self.assertEqual(WhatsAppConversation.objects.count(), 1)
            conversation = WhatsAppConversation.objects.get()
            self.assertEqual(conversation.phone_number, "26876001122")
            self.assertEqual(conversation.customer_id, self.verified.id)
            self.assertEqual(conversation.profile_name, "Verified Guest")

            inbound = WhatsAppMessage.objects.get(direction="INBOUND")
            self.assertEqual(inbound.body, "Hello ROOMZA")
            self.assertEqual(inbound.status, "processed")
            outbound = WhatsAppMessage.objects.get(direction="OUTBOUND")
            self.assertEqual(outbound.body, "Hello! How can I help?")
            self.assertEqual(outbound.status, "sent")
            self.assertEqual(outbound.wa_message_id, "wamid.out.1")
            send_mock.assert_called_once_with("26876001122", "Hello! How can I help?")
            agent_mock.assert_called_once()

            duplicate = self._post_webhook(payload)
            self.assertEqual(duplicate.status_code, 200)
            self.assertEqual(duplicate.data["summary"]["duplicates"], 1)
            self.assertEqual(WhatsAppMessage.objects.filter(direction="INBOUND").count(), 1)
            self.assertEqual(agent_mock.call_count, 1)

    def test_status_callback_updates_outbound_delivery_status(self):
        conversation = get_or_create_conversation("26876001122", profile_name="Verified Guest")
        outbound = WhatsAppMessage.objects.create(
            conversation=conversation,
            wa_message_id="wamid.out.status",
            direction="OUTBOUND",
            body="Hello",
            status="sent",
        )
        payload = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "statuses": [
                                    {"id": "wamid.out.status", "status": "delivered", "recipient_id": "26876001122"}
                                ]
                            },
                        }
                    ]
                }
            ],
        }
        result = process_webhook_payload(payload)
        self.assertEqual(result["statuses"], 1)
        outbound.refresh_from_db()
        self.assertEqual(outbound.status, "delivered")

    def test_voice_note_is_downloaded_privately_and_transcribed(self):
        self.addCleanup(self._clear_media)
        self._clear_media()
        payload = self._payload(message_type="voice")
        payload["entry"][0]["changes"][0]["value"]["messages"][0]["voice"] = {
            "id": "media-voice-1",
            "mime_type": "audio/ogg",
        }
        transcriber = MagicMock()
        transcriber.transcribe.return_value = "I need a room in Ngwane Park tomorrow"
        with patch.object(
            WhatsAppCloudClient,
            "download_media",
            return_value=(b"fake-ogg-audio", "audio/ogg", "voice.ogg"),
        ), patch("apps.whatsapp.services.get_transcriber", return_value=transcriber), patch.object(
            WhatsAppCloudClient, "send_text", return_value="wamid.out.voice"
        ), patch.object(
            WhatsAppCloudClient, "mark_read", return_value=True
        ), patch(
            "apps.whatsapp.services.run_agent", return_value="Let me check availability for you."
        ) as agent_mock:
            res = self._post_webhook(payload)
        self.assertEqual(res.status_code, 200, res.data)
        inbound = WhatsAppMessage.objects.get(direction="INBOUND")
        self.assertEqual(inbound.message_type, "voice")
        self.assertEqual(inbound.body, "I need a room in Ngwane Park tomorrow")
        self.assertTrue(inbound.media_file.name.startswith("whatsapp/media/"))
        self.assertEqual(inbound.media_mime_type, "audio/ogg")
        self.assertTrue(inbound.wa_message_id)
        agent_mock.assert_called_once()
        self.assertEqual(agent_mock.call_args.args[1], "I need a room in Ngwane Park tomorrow")

    def test_screenshot_or_image_never_verifies_payment(self):
        payload = self._payload(message_type="image")
        payload["entry"][0]["changes"][0]["value"]["messages"][0]["image"] = {
            "id": "media-img-1",
            "mime_type": "image/jpeg",
        }
        with patch.object(
            WhatsAppCloudClient, "download_media", return_value=(b"\xff\xd8\xfffake-jpeg", "image/jpeg", "proof.jpg")
        ), patch.object(WhatsAppCloudClient, "send_text", return_value="wamid.out.img") as send_mock, patch.object(
            WhatsAppCloudClient, "mark_read", return_value=True
        ), patch("apps.whatsapp.services.run_agent") as agent_mock:
            res = self._post_webhook(payload)
        self.assertEqual(res.status_code, 200, res.data)
        agent_mock.assert_not_called()
        send_mock.assert_called_once()
        reply = send_mock.call_args.args[1].lower()
        self.assertIn("cannot verify payments", reply)
        inbound = WhatsAppMessage.objects.get(direction="INBOUND")
        self.assertEqual(inbound.status, "ignored")


class WhatsAppAdminTests(WhatsAppBaseTests):
    def test_human_takeover_pauses_ai_and_admin_reply_works(self):
        conversation = get_or_create_conversation("26876001122", profile_name="Verified Guest")
        conversation.human_takeover = True
        conversation.save(update_fields=["human_takeover", "updated_at"])
        with patch.object(WhatsAppCloudClient, "send_text", return_value="wamid.out") as send_mock, patch.object(
            WhatsAppCloudClient, "mark_read", return_value=True
        ), patch("apps.whatsapp.services.run_agent") as agent_mock:
            res = self._post_webhook(self._payload("I need help with a refund"))
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.data["summary"]["ignored"], 1)
            agent_mock.assert_not_called()
            send_mock.assert_not_called()

        # Unauthenticated and non-admin users cannot access admin WhatsApp APIs.
        self.assertIn(self.client.get("/api/admin/whatsapp/conversations/").status_code, (401, 403))
        self.client.force_authenticate(user=self.regular)
        self.assertEqual(self.client.get("/api/admin/whatsapp/conversations/").status_code, 403)
        self.client.force_authenticate(user=None)

        self.client.force_authenticate(user=self.admin)
        listing = self.client.get("/api/admin/whatsapp/conversations/?search=26876001122")
        self.assertEqual(listing.status_code, 200, listing.data)
        rows = listing.data["results"] if isinstance(listing.data, dict) else listing.data
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertTrue(row["human_takeover"])
        self.assertEqual(row["customer_name"], "Verified Guest")

        with patch.object(WhatsAppCloudClient, "send_text", return_value="wamid.admin.reply") as send_mock:
            reply = self.client.post(
                f"/api/admin/whatsapp/conversations/{conversation.id}/reply/",
                {"body": "Hello, I am the ROOMZA support agent handling your request."},
            )
        self.assertEqual(reply.status_code, 201, reply.data)
        self.assertEqual(reply.data["direction"], "OUTBOUND")
        self.assertEqual(reply.data["status"], "sent")
        send_mock.assert_called_once()
        outbound = WhatsAppMessage.objects.get(wa_message_id="wamid.admin.reply")
        self.assertEqual(outbound.payload.get("sent_by_admin_username"), "wa-admin")

        empty = self.client.post(f"/api/admin/whatsapp/conversations/{conversation.id}/reply/", {"body": "  "})
        self.assertEqual(empty.status_code, 400)

        release = self.client.post(f"/api/admin/whatsapp/conversations/{conversation.id}/release/")
        self.assertEqual(release.status_code, 200)
        self.assertFalse(release.data["human_takeover"])

        stats = self.client.get("/api/admin/whatsapp/stats/")
        self.assertEqual(stats.status_code, 200)
        self.assertTrue(stats.data["whatsapp_configured"])
        self.assertIn("open_escalations", stats.data)

    def test_admin_can_assign_and_resolve_escalations(self):
        conversation = get_or_create_conversation("26876001122")
        context = ToolContext(conversation=conversation, whatsapp_number="26876001122")
        created = execute_tool("contact_support", {"reason": "Refund question", "details": "Customer asks about refund"}, context)
        self.assertTrue(created["ok"])
        escalation = SupportEscalation.objects.get(pk=created["escalation_id"])

        self.assertIn(self.client.post(f"/api/admin/whatsapp/escalations/{escalation.id}/resolve/", {"note": "x"}).status_code, (401, 403))
        self.client.force_authenticate(user=self.admin)
        self.client.force_authenticate(user=self.regular)
        self.assertEqual(
            self.client.post(f"/api/admin/whatsapp/escalations/{escalation.id}/resolve/", {"note": "x"}).status_code,
            403,
        )
        self.client.force_authenticate(user=self.admin)
        missing = self.client.post(f"/api/admin/whatsapp/escalations/{escalation.id}/resolve/", {"note": ""})
        self.assertEqual(missing.status_code, 400)
        assigned = self.client.post(f"/api/admin/whatsapp/escalations/{escalation.id}/assign/")
        self.assertEqual(assigned.status_code, 200)
        self.assertEqual(assigned.data["status"], "IN_PROGRESS")
        resolved = self.client.post(
            f"/api/admin/whatsapp/escalations/{escalation.id}/resolve/",
            {"note": "Refund policy explained and customer confirmed."},
        )
        self.assertEqual(resolved.status_code, 200, resolved.data)
        self.assertEqual(resolved.data["status"], "RESOLVED")
        escalation.refresh_from_db()
        self.assertIsNotNone(escalation.resolved_at)


class WhatsAppAgentAndToolTests(WhatsAppBaseTests):
    def test_llm_agent_executes_backend_tool_and_returns_final_reply(self):
        conversation = get_or_create_conversation("26876001122", profile_name="Verified Guest")
        arguments = json.dumps(
            {
                "location": "Ngwane Park",
                "check_in_date": self.booking_date,
                "duration": 2,
                "booking_type": "HOURLY",
                "check_in_time": "10:00",
            }
        )
        provider = ScriptedAIProvider(
            [
                LLMResponse(
                    tool_calls=[
                        {
                            "id": "call_search_1",
                            "type": "function",
                            "function": {"name": "search_rooms", "arguments": arguments},
                        }
                    ]
                ),
                LLMResponse(content="Obsidian Test Suite is available for E100 total. Would you like to book it?"),
            ]
        )
        with patch("apps.whatsapp.ai.get_ai_provider", return_value=provider):
            reply = run_agent(conversation, "Do you have a room in Ngwane Park on that date for 2 hours?", current_message_id=None)
        self.assertIn("Obsidian Test Suite", reply)
        self.assertEqual(len(provider.calls), 2)
        second_messages = provider.calls[1][0]
        tool_messages = [m for m in second_messages if m.get("role") == "tool"]
        self.assertEqual(len(tool_messages), 1)
        self.assertEqual(tool_messages[0]["tool_call_id"], "call_search_1")
        tool_result = json.loads(tool_messages[0]["content"])
        self.assertTrue(tool_result["ok"])
        self.assertEqual(tool_result["results_count"], 1)
        self.assertEqual(tool_result["rooms"][0]["room_id"], self.prop.id)
        conversation.refresh_from_db()
        self.assertEqual(conversation.state.get("last_search", {}).get("booking_type"), "HOURLY")

    def test_local_sandbox_agent_searches_rooms_and_sends_registration_link(self):
        conversation = get_or_create_conversation("26876001122")
        with override_settings(OPENAI_API_KEY="", AI_LOCAL_FALLBACK=True, DEBUG=True):
            reply = run_agent(conversation, f"Do you have a room in Ngwane Park on {self.booking_date} for 2 hours?")
        self.assertIn("Obsidian Test Suite", reply)
        self.assertIn("Room", reply)
        conversation.refresh_from_db()
        options = conversation.state.get("last_search_results") or []
        self.assertEqual(len(options), 1)
        self.assertEqual(options[0]["room_id"], self.prop.id)

        # A verified customer can create a hold through the deterministic sandbox fallback.
        with override_settings(OPENAI_API_KEY="", AI_LOCAL_FALLBACK=True, DEBUG=True):
            book_reply = run_agent(conversation, f"Book room {self.prop.id}")
        self.assertIn("booking reference", book_reply.lower())
        booking = Booking.objects.get(customer=self.verified)
        self.assertEqual(booking.status, "HOLD")
        self.assertEqual(booking.payment_status, "UNPAID")

    def test_verified_customer_without_account_gets_link_and_resumes_after_account_creation(self):
        legacy = Customer.objects.create(
            full_name="Legacy Verified Guest",
            email="legacy@example.sz",
            phone="+268 7600 4400",
            whatsapp_number="26876004400",
            identity_status="VERIFIED",
            identity_verified_at=timezone.now(),
        )
        conversation = get_or_create_conversation("26876004400")
        context = ToolContext(conversation=conversation, whatsapp_number="26876004400")
        booking_args = {
            "room_id": self.prop.id,
            "check_in": f"{self.booking_date}T10:00",
            "duration": 2,
            "booking_type": "HOURLY",
            "guests_count": 1,
        }
        created = execute_tool("create_booking", booking_args, context)
        self.assertFalse(created["ok"])
        self.assertEqual(created["error"]["code"], "registration_required")
        conversation.refresh_from_db()
        pending = conversation.state.get("pending_booking")
        self.assertEqual(pending["room_id"], self.prop.id)
        self.assertEqual(pending["booking_type"], "HOURLY")

        start = execute_tool(
            "start_registration",
            {**booking_args, "full_name": "Legacy Verified Guest", "email": "legacy@example.sz"},
            context,
        )
        self.assertTrue(start["ok"], start)
        self.assertFalse(start["account_exists"])
        self.assertIn("/register/", start["registration_url"])
        conversation.refresh_from_db()
        self.assertEqual(conversation.state["pending_booking"]["room_id"], self.prop.id)

        legacy_user = self.User.objects.create_user(
            username="legacy@example.sz", email="legacy@example.sz", password="StrongPass123!"
        )
        legacy.user = legacy_user
        legacy.save(update_fields=["user", "updated_at"])

        with override_settings(OPENAI_API_KEY="", AI_LOCAL_FALLBACK=True, DEBUG=True):
            reply = run_agent(conversation, "I'm back, please continue")
        self.assertIn("booking reference", reply.lower())
        booking = Booking.objects.get(customer=legacy)
        self.assertEqual(booking.status, "HOLD")
        conversation.refresh_from_db()
        self.assertIsNone(conversation.state.get("pending_booking"))

    def test_existing_account_login_links_whatsapp_and_resumes_pending_booking(self):
        owner = self.User.objects.create_user(
            username="existingwa@example.sz", email="existingwa@example.sz", password="StrongPass123!"
        )
        website_customer = Customer.objects.create(
            user=owner,
            full_name="Existing WhatsApp Guest",
            email="existingwa@example.sz",
            phone="+268 7600 5500",
            identity_status="VERIFIED",
            identity_verified_at=timezone.now(),
        )
        Customer.objects.create(
            full_name="Existing WhatsApp Guest",
            email="existingwa@example.sz",
            phone="+268 7600 6600",
            whatsapp_number="26876006600",
            identity_status="NOT_STARTED",
        )
        conversation = get_or_create_conversation("26876006600")
        context = ToolContext(conversation=conversation, whatsapp_number="26876006600")
        booking_args = {
            "room_id": self.prop.id,
            "check_in": f"{self.booking_date}T12:00",
            "duration": 2,
            "booking_type": "HOURLY",
            "guests_count": 1,
        }
        denied = execute_tool("create_booking", booking_args, context)
        self.assertFalse(denied["ok"])
        self.assertEqual(denied["error"]["code"], "registration_required")
        start = execute_tool(
            "start_registration", {**booking_args, "email": "existingwa@example.sz"}, context
        )
        self.assertTrue(start["ok"], start)
        session = RegistrationSession.objects.latest("id")

        with patch.object(WhatsAppCloudClient, "send_text", return_value="wamid.link"):
            linked = self.client.post(
                f"/api/identity/registration/{session.token}/login/",
                {"identifier": "existingwa@example.sz", "password": "StrongPass123!"},
                format="json",
            )
        self.assertEqual(linked.status_code, 200, linked.data)
        self.assertEqual(linked.data["customer"]["id"], website_customer.id)
        self.assertEqual(Customer.objects.filter(whatsapp_number="26876006600").count(), 1)

        with override_settings(OPENAI_API_KEY="", AI_LOCAL_FALLBACK=True, DEBUG=True):
            reply = run_agent(conversation, "Done, I'm back")
        self.assertIn("booking reference", reply.lower())
        website_customer.refresh_from_db()
        booking = Booking.objects.get(customer=website_customer)
        self.assertEqual(booking.property_id, self.prop.id)
        conversation.refresh_from_db()
        self.assertIsNone(conversation.state.get("pending_booking"))

    def test_unverified_customer_cannot_create_booking_and_attacker_cannot_access_other_customer(self):
        unverified_user = self.User.objects.create_user(
            username="unverified@example.sz", email="unverified@example.sz", password="StrongPass123!"
        )
        unverified = Customer.objects.create(
            user=unverified_user,
            full_name="Unverified Guest",
            email="unverified@example.sz",
            phone="+268 7600 9900",
            whatsapp_number="26876009900",
            identity_status="PENDING",
        )
        conversation = get_or_create_conversation("26876009900")
        context = ToolContext(conversation=conversation, whatsapp_number="26876009900")
        result = execute_tool(
            "create_booking",
            {
                "room_id": self.prop.id,
                "check_in": f"{self.booking_date}T10:00",
                "duration": 2,
                "booking_type": "HOURLY",
                "guests_count": 1,
            },
            context,
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "identity_verification_required")
        self.assertEqual(Booking.objects.count(), 0)

        other_conversation = get_or_create_conversation("26876007788")
        attacker_context = ToolContext(conversation=other_conversation, whatsapp_number="26876007788")
        unauthorized = execute_tool("get_customer_bookings", {"customer_id": self.verified.id}, attacker_context)
        self.assertFalse(unauthorized["ok"])
        self.assertEqual(unauthorized["error"]["code"], "unauthorized")
        missing = execute_tool("check_payment_status", {"booking_reference": "RMZ-NOPE00"}, attacker_context)
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["error"]["code"], "booking_not_found")
        self.assertIsNotNone(resolve_customer_by_phone("+268 7600 7788"))

    def test_booking_payment_and_confirmed_access_pin_flow_reuses_momo_backend(self):
        conversation = get_or_create_conversation("26876001122", profile_name="Verified Guest")
        context = ToolContext(conversation=conversation, whatsapp_number="26876001122", customer=self.verified)
        created = execute_tool(
            "create_booking",
            {
                "room_id": self.prop.id,
                "check_in": f"{self.booking_date}T10:00",
                "duration": 2,
                "booking_type": "HOURLY",
                "guests_count": 1,
            },
            context,
        )
        self.assertTrue(created["ok"], created)
        self.assertEqual(created["booking"]["status"], "HOLD")
        self.assertEqual(created["booking"]["payment_status"], "UNPAID")
        reference = created["booking"]["reference"]

        reused = execute_tool(
            "create_booking",
            {
                "room_id": self.prop.id,
                "check_in": f"{self.booking_date}T10:00",
                "duration": 2,
                "booking_type": "HOURLY",
                "guests_count": 1,
            },
            context,
        )
        self.assertTrue(reused["ok"])
        self.assertTrue(reused.get("reused"))
        self.assertEqual(Booking.objects.filter(customer=self.verified).count(), 1)

        with patch.object(
            MomoCollectionsClient,
            "request_to_pay",
            return_value={"http_status": 202, "request_payload": {}, "response_body": {}},
        ):
            initiated = execute_tool(
                "initiate_payment",
                {"booking_reference": reference, "customer_phone_number": "+268 7600 1122", "payment_method": "MTN_MOMO"},
                context,
            )
        self.assertTrue(initiated["ok"], initiated)
        self.assertEqual(initiated["payment"]["transaction_status"], "PENDING")
        self.assertFalse(initiated["payment"]["confirmed"])
        booking = Booking.objects.get(reference=reference)
        tx = PaymentTransaction.objects.get(booking=booking)
        self.assertEqual(booking.status, "HOLD")
        self.assertEqual(booking.payment_status, "PENDING")

        # Only independent MTN status reconciliation can confirm the booking.
        remote = {
            "status": "SUCCESSFUL",
            "amount": str(tx.amount),
            "currency": tx.currency,
            "externalId": tx.external_id,
            "financialTransactionId": "MTN-FIN-001",
            "payer": {"partyIdType": "MSISDN", "partyId": tx.phone},
            "reason": {"code": "SUCCESS", "message": "Transaction successful"},
        }
        reconcile_transaction(tx.id, remote, source="test")
        booking.refresh_from_db()
        tx.refresh_from_db()
        self.assertEqual(tx.status, "SUCCESSFUL")
        self.assertEqual(booking.status, "CONFIRMED")
        self.assertEqual(booking.payment_status, "PAID")
        self.assertTrue(booking.access_password)

        checked = execute_tool("check_payment_status", {"booking_reference": reference}, context)
        self.assertTrue(checked["ok"], checked)
        self.assertTrue(checked["confirmed"])
        self.assertEqual(checked["access_pin"], booking.access_password)
        self.assertIn("PIN", checked["access_instructions"])

        cancelled = execute_tool("cancel_booking", {"booking_reference": reference}, context)
        self.assertTrue(cancelled["ok"], cancelled)
        self.assertTrue(cancelled["was_paid"])
        self.assertTrue(cancelled["refund_review_required"])

    def test_payment_notification_contains_required_confirmation_and_is_deduplicated(self):
        booking = Booking.objects.create(
            property=self.prop,
            customer=self.verified,
            booking_type="HOURLY",
            start_datetime=timezone.now() + timedelta(days=2),
            end_datetime=timezone.now() + timedelta(days=2, hours=2),
            duration_hours=2,
            guests_count=1,
            unit_price=Decimal("50.00"),
            total_price=Decimal("100.00"),
            currency="SZL",
            status="CONFIRMED",
            payment_status="PAID",
            access_password="123456",
        )
        tx = PaymentTransaction.objects.create(
            booking=booking,
            reference="RMZP-TEST000001",
            amount=Decimal("100.00"),
            currency="SZL",
            phone="26876001122",
            status="SUCCESSFUL",
            external_id=booking.reference,
        )
        with patch.object(WhatsAppCloudClient, "send_text", return_value="wamid.payment.1") as send_mock:
            first = notify_booking_payment(booking, tx, "CONFIRMED")
            second = notify_booking_payment(booking, tx, "CONFIRMED")
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        send_mock.assert_called_once()
        sent_to, sent_body = send_mock.call_args.args
        self.assertEqual(sent_to, "26876001122")
        self.assertIn("Payment successful! Your ROOMZA booking is confirmed.", sent_body)
        self.assertIn(booking.reference, sent_body)
        self.assertIn("123456", sent_body)
        self.assertEqual(WhatsAppMessage.objects.filter(direction="OUTBOUND").count(), 1)
