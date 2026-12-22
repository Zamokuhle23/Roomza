"""WhatsApp webhook processing, message persistence and outbound notifications."""

from __future__ import annotations

import hashlib
import hmac
import logging
import mimetypes
import os
import re
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.bookings.models import Booking
from apps.core.phone import normalize_phone
from apps.payments.models import PaymentTransaction

from .ai import run_agent
from .client import WhatsAppError, get_whatsapp_client
from .models import WhatsAppConversation, WhatsAppMessage
from .multimodal import get_transcriber
from .tools import resolve_customer_by_phone

logger = logging.getLogger("roomza.whatsapp.services")


class WebhookVerificationError(Exception):
    pass


def verify_webhook_signature(body: bytes, signature_header: str | None) -> bool:
    secret = str(getattr(settings, "META_APP_SECRET", "") or "")
    if not secret:
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def _conversation_ttl() -> timedelta:
    seconds = int(getattr(settings, "WHATSAPP_CONVERSATION_TTL_SECONDS", 1800) or 1800)
    return timedelta(seconds=max(seconds, 300))


def get_or_create_conversation(phone: str, *, profile_name: str = "") -> WhatsAppConversation:
    normalized = normalize_phone(phone)
    if not normalized:
        raise ValueError("A valid WhatsApp phone number is required.")
    now = timezone.now()
    conversation, created = WhatsAppConversation.objects.get_or_create(
        phone_number=normalized,
        defaults={
            "profile_name": profile_name[:160],
            "last_message_at": now,
            "expires_at": now + _conversation_ttl(),
        },
    )
    changed_fields: list[str] = []
    if not created and conversation.is_expired and conversation.state:
        conversation.state = {}
        changed_fields.append("state")
    if conversation.is_expired or conversation.expires_at is None:
        conversation.expires_at = now + _conversation_ttl()
        changed_fields.append("expires_at")
    if profile_name and conversation.profile_name != profile_name[:160]:
        conversation.profile_name = profile_name[:160]
        changed_fields.append("profile_name")
    customer = resolve_customer_by_phone(normalized)
    if customer and conversation.customer_id != customer.id:
        conversation.customer = customer
        changed_fields.append("customer")
    if changed_fields:
        conversation.save(update_fields=list(dict.fromkeys(changed_fields + ["updated_at"])))
    return conversation


def _rate_limit_key(phone: str) -> str:
    minute_bucket = int(timezone.now().timestamp() // 60)
    return f"wa:rate:{phone}:{minute_bucket}"


def _check_rate_limit(phone: str) -> tuple[bool, int]:
    limit = max(int(getattr(settings, "WHATSAPP_RATE_LIMIT_PER_MINUTE", 20) or 20), 1)
    key = _rate_limit_key(phone)
    if cache.add(key, 1, timeout=90):
        return False, 1
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=90)
        count = 1
    return count > limit, count


def _status_rank(status: str) -> int:
    return {
        WhatsAppMessage.STATUS_QUEUED: 0,
        WhatsAppMessage.STATUS_SENT: 1,
        WhatsAppMessage.STATUS_DELIVERED: 2,
        WhatsAppMessage.STATUS_READ: 3,
    }.get(status, -1)


def process_webhook_payload(payload: dict) -> dict:
    summary = {"messages": 0, "duplicates": 0, "statuses": 0, "ignored": 0, "errors": 0}
    if not isinstance(payload, dict):
        return summary
    entries = payload.get("entry") or []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict) or change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            profiles: dict[str, str] = {}
            for contact in value.get("contacts") or []:
                if isinstance(contact, dict) and contact.get("wa_id"):
                    profile = contact.get("profile") or {}
                    profiles[str(contact["wa_id"])] = str(profile.get("name") or "")
            for status_obj in value.get("statuses") or []:
                try:
                    updated = update_message_status(status_obj)
                    summary["statuses"] += 1 if updated else 0
                except Exception:
                    logger.exception("Failed to process WhatsApp status update")
                    summary["errors"] += 1
            for message in value.get("messages") or []:
                if not isinstance(message, dict):
                    continue
                try:
                    result = handle_inbound_message(message, profiles=profiles)
                    key = result.get("result")
                    if key == "duplicate":
                        summary["duplicates"] += 1
                    elif key in ("ignored", "takeover"):
                        summary["ignored"] += 1
                    else:
                        summary["messages"] += 1
                except Exception:
                    logger.exception("Failed to process WhatsApp inbound message")
                    summary["errors"] += 1
    return summary


def _safe_media_filename(media_id: str, mime_type: str, original: str) -> str:
    base = os.path.basename(str(original or "wa-media"))
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)[:80] or "wa-media"
    if "." not in base:
        ext = mimetypes.guess_extension(str(mime_type or "")) or ".bin"
        base += ext
    return f"{media_id[:40]}-{base}"


def _download_media(message: WhatsAppMessage, media_id: str, mime_hint: str = "") -> bytes | None:
    client = get_whatsapp_client()
    if not client.is_configured():
        return None
    try:
        content, mime_type, filename = client.download_media(media_id)
    except WhatsAppError as exc:
        logger.warning("WhatsApp media download failed for %s: %s", media_id, exc)
        message.error = str(exc)[:500]
        return None
    message.media_mime_type = (mime_type or mime_hint or "")[:120]
    message.media_file.save(
        _safe_media_filename(media_id, message.media_mime_type, filename),
        ContentFile(content),
        save=False,
    )
    return content


def _extract_message_content(message: WhatsAppMessage, raw: dict) -> tuple[str, bool]:
    """Populate message body/media and return (body_for_agent, should_process)."""
    message_type = str(raw.get("type") or "unknown")
    message.message_type = message_type
    if message_type == "text":
        body = str((raw.get("text") or {}).get("body") or "").strip()
        message.body = body
        return body, bool(body)
    if message_type == "interactive":
        interactive = raw.get("interactive") or {}
        kind = interactive.get("type")
        selected = interactive.get(kind) if kind in ("button_reply", "list_reply") else {}
        selected = selected if isinstance(selected, dict) else {}
        title = str(selected.get("title") or "").strip()
        selected_id = str(selected.get("id") or "").strip()
        body = title or selected_id
        message.body = body
        return body, bool(body)
    if message_type == "button":
        button = raw.get("button") or {}
        body = str(button.get("text") or button.get("payload") or "").strip()
        message.body = body
        return body, bool(body)
    if message_type in ("image", "video", "document", "audio", "voice", "sticker"):
        media = raw.get(message_type) or {}
        media_id = str(media.get("id") or "")
        message.media_id = media_id
        message.media_mime_type = str(media.get("mime_type") or "")[:120]
        caption = str(media.get("caption") or "").strip()
        message.body = caption
        return caption, bool(media_id)
    if message_type == "location":
        loc = raw.get("location") or {}
        lat = loc.get("latitude")
        lng = loc.get("longitude")
        body = f"I shared my location: {lat}, {lng}" if lat is not None and lng is not None else "I shared my location."
        message.body = body
        return body, True
    if message_type == "contacts":
        message.body = "Shared a contact card."
        return message.body, True
    if message_type == "reaction":
        message.body = ""
        return "", False
    return "", False


def handle_inbound_message(message_data: dict, *, profiles: dict | None = None) -> dict:
    wa_message_id = str(message_data.get("id") or "").strip()
    sender = str(message_data.get("from") or "").strip()
    if not sender:
        return {"result": "ignored"}
    profile_name = str((profiles or {}).get(sender) or "")
    if wa_message_id and WhatsAppMessage.objects.filter(wa_message_id=wa_message_id).exists():
        return {"result": "duplicate"}

    conversation = get_or_create_conversation(sender, profile_name=profile_name)
    inbound = WhatsAppMessage(
        conversation=conversation,
        wa_message_id=wa_message_id or None,
        direction=WhatsAppMessage.DIRECTION_INBOUND,
        payload=message_data,
        status=WhatsAppMessage.STATUS_RECEIVED,
    )
    try:
        with transaction.atomic():
            inbound.save()
    except IntegrityError:
        return {"result": "duplicate"}

    now = timezone.now()
    conversation.last_message_at = now
    conversation.expires_at = now + _conversation_ttl()
    conversation.save(update_fields=["last_message_at", "expires_at", "updated_at"])

    try:
        get_whatsapp_client().mark_read(wa_message_id)
    except Exception:
        pass

    body, should_process = _extract_message_content(inbound, message_data)
    content_note = ""
    is_landlord_sender = False
    if inbound.media_id or message_data.get("type") == "interactive":
        try:
            from apps.rentals.whatsapp_flow import is_registered_landlord_phone

            is_landlord_sender = is_registered_landlord_phone(sender)
        except Exception:
            logger.exception("Could not determine landlord role for WhatsApp sender")

    if inbound.media_id:
        content = _download_media(inbound, inbound.media_id, inbound.media_mime_type)
        if message_data.get("type") in ("audio", "voice"):
            if content is not None:
                transcriber = get_transcriber()
                transcript = transcriber.transcribe(
                    content,
                    filename=inbound.media_file.name if inbound.media_file else "voice.ogg",
                    content_type=inbound.media_mime_type or "audio/ogg",
                )
                if transcript:
                    inbound.body = transcript
                    body = transcript
                    should_process = True
                else:
                    content_note = (
                        "I received your voice note, but voice transcription isn't available right now. "
                        "Please type your message and I'll help right away."
                    )
                    should_process = False
            else:
                content_note = "I couldn't download that voice note. Please type your message and I'll help."
                should_process = False
        elif message_data.get("type") in ("image", "video", "document", "sticker"):
            # Media is stored privately for administrator review, never in the public media tree.
            caption = str((message_data.get(message_data.get("type")) or {}).get("caption") or "").strip()
            if is_landlord_sender and message_data.get("type") == "image":
                if content is None:
                    content_note = "I couldn't download that property photo. Please resend it or use the Landlord Dashboard upload."
                    should_process = False
                else:
                    marker = "Landlord attached a property photograph in this message."
                    body = f"{caption}\n[{marker}]".strip() if caption else marker
                    inbound.body = body
                    should_process = True
                    content_note = ""
            elif caption:
                content_note = (
                    "I can discuss the caption you sent, but for your security I cannot verify payments or identity "
                    "from photos or screenshots. Payments are confirmed only by MTN MoMo and verification only "
                    "through the secure registration link."
                )
            else:
                content_note = (
                    "I received your file and stored it securely for the ROOMZA team. I cannot verify payments or identity "
                    "from screenshots/photos here — payments are confirmed automatically by MTN MoMo and identity through "
                    "the secure browser link. Please type what you need help with."
                )
                should_process = False

    inbound.save()

    if conversation.human_takeover:
        inbound.status = WhatsAppMessage.STATUS_PROCESSED
        inbound.save(update_fields=["status", "updated_at"])
        return {"result": "takeover", "conversation_id": conversation.id, "message_id": inbound.id}

    if not should_process:
        if content_note:
            send_text_message(conversation, content_note)
        inbound.status = WhatsAppMessage.STATUS_IGNORED
        inbound.error = "Unsupported or empty message content."
        inbound.save(update_fields=["status", "error", "updated_at"])
        return {"result": "ignored", "conversation_id": conversation.id, "message_id": inbound.id}

    limited, count = _check_rate_limit(conversation.phone_number)
    if limited:
        inbound.status = WhatsAppMessage.STATUS_IGNORED
        inbound.error = "Rate limit exceeded."
        inbound.save(update_fields=["status", "error", "updated_at"])
        if count == int(getattr(settings, "WHATSAPP_RATE_LIMIT_PER_MINUTE", 20) or 20) + 1:
            try:
                send_text_message(
                    conversation,
                    "You're sending messages very quickly. Please wait a moment and send one message at a time.",
                )
            except Exception:
                logger.exception("Could not send WhatsApp rate limit notice")
        return {"result": "ignored", "conversation_id": conversation.id, "message_id": inbound.id}

    try:
        try:
            from apps.rentals.whatsapp_flow import maybe_handle_rental_reply

            rental_reply = maybe_handle_rental_reply(conversation, inbound.body, message_data)
        except Exception:
            logger.exception("Rental WhatsApp response handler failed for message %s", inbound.id)
            rental_reply = None
        if rental_reply is not None:
            send_text_message(conversation, rental_reply)
            inbound.status = WhatsAppMessage.STATUS_PROCESSED
            inbound.save(update_fields=["status", "updated_at"])
            return {"result": "processed", "conversation_id": conversation.id, "message_id": inbound.id, "rental_handler": True}
        reply = run_agent(
            conversation,
            inbound.body,
            profile_name=profile_name,
            current_message_id=inbound.id,
        )
        if content_note and message_data.get("type") in ("image", "video", "document", "sticker"):
            reply = f"{content_note}\n\n{reply}".strip()
        send_text_message(conversation, reply)
        inbound.status = WhatsAppMessage.STATUS_PROCESSED
        inbound.save(update_fields=["status", "updated_at"])
        return {"result": "processed", "conversation_id": conversation.id, "message_id": inbound.id}
    except Exception as exc:
        logger.exception("Failed to handle WhatsApp message %s", inbound.id)
        inbound.status = WhatsAppMessage.STATUS_FAILED
        inbound.error = type(exc).__name__
        inbound.save(update_fields=["status", "error", "updated_at"])
        try:
            send_text_message(
                conversation,
                "I'm sorry, something went wrong while handling that. A ROOMZA team member will follow up here.",
            )
        except Exception:
            logger.exception("Could not send WhatsApp failure notice")


def send_text_message(
    conversation: WhatsAppConversation,
    body: str,
    *,
    payload_extra: dict | None = None,
) -> WhatsAppMessage:
    text = str(body or "").strip()
    if not text:
        raise WhatsAppError("Cannot send an empty WhatsApp message.")
    outbound = WhatsAppMessage(
        conversation=conversation,
        direction=WhatsAppMessage.DIRECTION_OUTBOUND,
        message_type="text",
        body=text,
        payload=payload_extra or {},
        status=WhatsAppMessage.STATUS_QUEUED,
    )
    try:
        wa_message_id = get_whatsapp_client().send_text(conversation.phone_number, text)
        outbound.wa_message_id = wa_message_id or None
        outbound.status = WhatsAppMessage.STATUS_SENT
        outbound.save()
        now = timezone.now()
        conversation.last_message_at = now
        conversation.expires_at = now + _conversation_ttl()
        conversation.save(update_fields=["last_message_at", "expires_at", "updated_at"])
        return outbound
    except WhatsAppError as exc:
        outbound.status = WhatsAppMessage.STATUS_FAILED
        outbound.error = str(exc)[:1000]
        outbound.save()
        raise


def send_buttons_message(
    conversation: WhatsAppConversation,
    body: str,
    buttons: list[dict],
    *,
    payload_extra: dict | None = None,
) -> WhatsAppMessage:
    text = str(body or "").strip()
    if not text:
        raise WhatsAppError("Cannot send an empty WhatsApp message.")
    if not buttons:
        raise WhatsAppError("Interactive buttons require at least one button.")
    outbound = WhatsAppMessage(
        conversation=conversation,
        direction=WhatsAppMessage.DIRECTION_OUTBOUND,
        message_type="interactive",
        body=text,
        payload={"buttons": buttons, **(payload_extra or {})},
        status=WhatsAppMessage.STATUS_QUEUED,
    )
    try:
        wa_message_id = get_whatsapp_client().send_buttons(conversation.phone_number, text, buttons)
        outbound.wa_message_id = wa_message_id or None
        outbound.status = WhatsAppMessage.STATUS_SENT
        outbound.save()
        now = timezone.now()
        conversation.last_message_at = now
        conversation.expires_at = now + _conversation_ttl()
        conversation.save(update_fields=["last_message_at", "expires_at", "updated_at"])
        return outbound
    except WhatsAppError as exc:
        outbound.status = WhatsAppMessage.STATUS_FAILED
        outbound.error = str(exc)[:1000]
        outbound.save()
        raise


def send_admin_reply(conversation: WhatsAppConversation, body: str, *, admin_user=None) -> WhatsAppMessage:
    text = str(body or "").strip()
    if not text:
        raise WhatsAppError("Reply message cannot be empty.")
    max_len = int(getattr(settings, "WHATSAPP_MAX_TEXT_LENGTH", 4000) or 4000)
    if len(text) > max_len:
        raise WhatsAppError(f"Reply is too long (maximum {max_len} characters).")
    extra = {"sent_by_admin_id": getattr(admin_user, "id", None), "sent_by_admin_username": getattr(admin_user, "username", "")}
    return send_text_message(conversation, text, payload_extra=extra)


def update_message_status(status_obj: dict) -> bool:
    if not isinstance(status_obj, dict):
        return False
    wa_id = str(status_obj.get("id") or "").strip()
    raw_status = str(status_obj.get("status") or "").lower().strip()
    if not wa_id or raw_status not in ("sent", "delivered", "read", "failed"):
        return False
    message = WhatsAppMessage.objects.filter(wa_message_id=wa_id, direction=WhatsAppMessage.DIRECTION_OUTBOUND).first()
    if not message:
        return False
    if raw_status == "failed":
        message.status = WhatsAppMessage.STATUS_FAILED
        errors = status_obj.get("errors") or []
        if errors and isinstance(errors[0], dict):
            message.error = str(errors[0].get("title") or errors[0].get("message") or errors[0].get("code") or "Delivery failed")[:1000]
        else:
            message.error = "WhatsApp delivery failed."
    else:
        if _status_rank(raw_status) >= _status_rank(message.status):
            message.status = raw_status
    message.save(update_fields=["status", "error", "updated_at"])
    if raw_status == "failed" and isinstance(message.payload, dict):
        if message.payload.get("notification") == "rental_landlord_availability":
            viewing_reference = str(message.payload.get("viewing_reference") or "")
            if viewing_reference:
                try:
                    from apps.rentals.services import reconcile_landlord_notification_failure

                    reconcile_landlord_notification_failure(viewing_reference, error=message.error)
                except Exception:
                    logger.exception("Could not reconcile rental WhatsApp delivery failure for %s", viewing_reference)
    return True


# ---------------------------------------------------------------------------
# Proactive payment notifications
# ---------------------------------------------------------------------------


def _payment_notification_body(booking: Booking, tx: PaymentTransaction | None, status: str) -> str | None:
    reference = booking.reference
    property_title = booking.property.title if booking.property_id else "your ROOMZA suite"
    amount = tx.amount if tx else booking.total_price
    currency = tx.currency if tx else booking.currency
    prefix = "E" if currency == "SZL" else f"{currency} "
    if status == "CONFIRMED":
        lines = [
            "Payment successful! Your ROOMZA booking is confirmed.",
            f"Booking reference: {reference}",
            f"Property: {property_title}",
            f"Check-in: {timezone.localtime(booking.start_datetime).strftime('%d %b %Y, %H:%M')}",
            f"Check-out: {timezone.localtime(booking.end_datetime).strftime('%d %b %Y, %H:%M')}",
            f"Amount paid: {prefix}{amount} via MTN MoMo",
        ]
        if booking.access_password:
            lines.append(f"Access PIN: {booking.access_password}")
        instructions = booking.access_instructions or (
            booking.property.default_access_instructions if booking.property_id else ""
        )
        if instructions:
            lines.append(instructions)
        lines.append("Keep your access PIN private. We look forward to hosting you.")
        return "\n".join(lines)
    if tx and tx.status in ("PENDING", "INITIATED"):
        return (
            f"Payment request sent for ROOMZA booking {reference}. Please check your MTN MoMo phone and approve "
            f"the {prefix}{amount} transaction. Your booking is not confirmed until payment is verified."
        )
    if status == "LATE":
        return (
            f"Your MTN MoMo payment for ROOMZA booking {reference} arrived after the temporary hold expired. "
            "A ROOMZA administrator has been notified and will review it. We will update you here."
        )
    if status == "REVIEW":
        return (
            f"Your payment for ROOMZA booking {reference} needs a quick ROOMZA administrator review. "
            "We will update you here once it has been checked."
        )
    if status in ("FAILED", "EXPIRED"):
        return (
            f"Payment for ROOMZA booking {reference} was not completed, so the temporary hold has been released. "
            "You can start a new booking here on WhatsApp or on the ROOMZA website."
        )
    if status == "REFUNDED":
        return f"Your refund for ROOMZA booking {reference} has been processed by MTN MoMo."
    if status == "REFUND_FAILED":
        return f"A ROOMZA administrator will follow up regarding the refund for booking {reference}."
    return None


def notify_identity_status(session) -> WhatsAppMessage | None:
    """Best-effort WhatsApp update after registration/verification status changes."""
    try:
        client = get_whatsapp_client()
        if not client.is_configured():
            logger.info("Skipping WhatsApp identity notification because Cloud API is not configured.")
            return None
        status = str(session.status or "")
        messages = {
            "VERIFIED": (
                "Your ROOMZA account is linked and your identity verification is complete ✅\n"
                "Message me here to continue — any pending room booking will resume automatically."
            ),
            "FAILED": (
                "We couldn't complete your ROOMZA identity verification with the details provided. "
                "Reply here and a ROOMZA team member will help you, or ask me for a new registration link."
            ),
            "MANUAL_REVIEW": (
                "Thanks — your ROOMZA registration was received and is awaiting verification review. "
                "We'll update you here as soon as the review is complete."
            ),
            "PENDING": (
                "Thanks — your ROOMZA registration was received and verification is in progress. "
                "We'll update you here once it is complete."
            ),
        }
        body = messages.get(status)
        if not body or not session.whatsapp_number:
            return None
        cache_key = f"wa:identity-notify:{session.id}:{status}"
        if not cache.add(cache_key, 1, timeout=24 * 60 * 60):
            return None
        conversation = get_or_create_conversation(session.whatsapp_number)
        if conversation.human_takeover:
            return None
        return send_text_message(
            conversation,
            body,
            payload_extra={"notification": "identity", "status": status, "registration_session_id": session.id},
        )
    except Exception:
        logger.exception("Could not send WhatsApp identity notification for session %s", getattr(session, "pk", None))
        return None


def notify_booking_payment_by_ids(booking_id: int, tx_id: int | None, status: str) -> WhatsAppMessage | None:
    booking = (
        Booking.objects.select_related("property", "customer")
        .filter(pk=booking_id)
        .first()
    )
    if not booking:
        return None
    tx = PaymentTransaction.objects.filter(pk=tx_id).first() if tx_id else None
    return notify_booking_payment(booking, tx, status)


def notify_booking_payment(booking: Booking, tx: PaymentTransaction | None, status: str) -> WhatsAppMessage | None:
    """Best-effort proactive WhatsApp notification. Never breaks payment processing."""
    try:
        client = get_whatsapp_client()
        if not client.is_configured():
            logger.info("Skipping WhatsApp payment notification because Cloud API is not configured.")
            return None
        customer = booking.customer
        if not customer:
            return None
        phone = customer.whatsapp_number or customer.phone
        if not phone:
            return None
        body = _payment_notification_body(booking, tx, status)
        if not body:
            return None
        conversation = get_or_create_conversation(phone, profile_name=customer.full_name or "")
        if conversation.human_takeover:
            return None
        # Avoid duplicate proactive notifications for the same booking/status.
        cache_key = f"wa:payment-notify:{booking.id}:{status}:{tx.id if tx else 0}"
        if not cache.add(cache_key, 1, timeout=24 * 60 * 60):
            return None
        return send_text_message(conversation, body, payload_extra={"notification": "payment", "status": status})
    except Exception:
        logger.exception("Could not send WhatsApp payment notification for booking %s", getattr(booking, "pk", None))
        return None
