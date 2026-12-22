"""Official Meta WhatsApp Business Cloud API client."""

from __future__ import annotations

import logging
import time
from urllib.parse import urlparse

import requests
from django.conf import settings

from apps.core.phone import digits_only, normalize_phone

logger = logging.getLogger("roomza.whatsapp.client")


class WhatsAppError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, payload: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}


class WhatsAppConfigurationError(WhatsAppError):
    pass


def _extract_error(resp: requests.Response) -> str:
    try:
        data = resp.json()
    except Exception:
        return (resp.text or "").strip()[:300] or f"WhatsApp API request failed with HTTP {resp.status_code}."
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            return str(error.get("message") or error.get("error_user_msg") or error.get("code") or "WhatsApp API error")[:400]
        if error:
            return str(error)[:400]
    return str(data)[:400]


class WhatsAppCloudClient:
    def __init__(self):
        self.access_token = str(getattr(settings, "WHATSAPP_ACCESS_TOKEN", "") or "")
        self.phone_number_id = str(getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "") or "")
        self.api_version = str(getattr(settings, "WHATSAPP_API_VERSION", "v21.0") or "v21.0")
        self.graph_base_url = str(getattr(settings, "WHATSAPP_GRAPH_BASE_URL", "https://graph.facebook.com") or "").rstrip("/")
        self.timeout = int(getattr(settings, "WHATSAPP_REQUEST_TIMEOUT_SECONDS", 15) or 15)

    def is_configured(self) -> bool:
        return bool(self.access_token and self.phone_number_id)

    def _require_configured(self) -> None:
        if not self.is_configured():
            raise WhatsAppConfigurationError(
                "WhatsApp Cloud API credentials are not configured. Set WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID."
            )

    @property
    def messages_url(self) -> str:
        return f"{self.graph_base_url}/{self.api_version}/{self.phone_number_id}/messages"

    def _safe_json(self, resp: requests.Response) -> dict:
        try:
            data = resp.json()
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _request(self, method: str, url: str, *, json_body: dict | None = None, params: dict | None = None) -> requests.Response:
        self._require_configured()
        headers = {"Authorization": f"Bearer {self.access_token}"}
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = requests.request(
                    method,
                    url,
                    headers=headers,
                    json=json_body,
                    params=params,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(0.4 * (attempt + 1))
                    continue
                raise WhatsAppError(f"Could not reach WhatsApp Cloud API: {exc}") from exc
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(0.5 * (attempt + 1))
                continue
            return resp
        raise WhatsAppError(f"WhatsApp Cloud API request failed: {last_exc}")

    def _send_message(self, payload: dict) -> str:
        resp = self._request("POST", self.messages_url, json_body=payload)
        data = self._safe_json(resp)
        if resp.status_code not in (200, 201) or data.get("error"):
            raise WhatsAppError(_extract_error(resp), status_code=resp.status_code, payload=data)
        messages = data.get("messages") or []
        if messages and isinstance(messages[0], dict):
            return str(messages[0].get("id") or "")
        return ""

    def send_text(self, to: str, body: str, *, preview_url: bool = False) -> str:
        max_len = int(getattr(settings, "WHATSAPP_MAX_TEXT_LENGTH", 4000) or 4000)
        text = str(body or "").strip()
        if not text:
            raise WhatsAppError("Cannot send an empty WhatsApp message.")
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": normalize_phone(to) or digits_only(to),
            "type": "text",
            "text": {"body": text[:max_len], "preview_url": bool(preview_url)},
        }
        return self._send_message(payload)

    def send_buttons(self, to: str, body: str, buttons: list[dict]) -> str:
        prepared = []
        for btn in buttons[:3]:
            title = str(btn.get("title") or "")[:20]
            if not title:
                continue
            prepared.append({"type": "reply", "reply": {"id": str(btn.get("id") or title)[:256], "title": title}})
        if not prepared:
            raise WhatsAppError("Interactive buttons require at least one button.")
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": normalize_phone(to) or digits_only(to),
            "type": "interactive",
            "interactive": {
                "type": "button",
                "body": {"text": str(body or "")[:1024]},
                "action": {"buttons": prepared},
            },
        }
        return self._send_message(payload)

    def send_list(self, to: str, body: str, button_text: str, sections: list[dict]) -> str:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": normalize_phone(to) or digits_only(to),
            "type": "interactive",
            "interactive": {
                "type": "list",
                "body": {"text": str(body or "")[:1024]},
                "action": {
                    "button": str(button_text or "Choose")[:20],
                    "sections": sections,
                },
            },
        }
        return self._send_message(payload)

    def send_template(self, to: str, template_name: str, *, language_code: str = "en", components: list | None = None) -> str:
        template: dict = {
            "name": template_name,
            "language": {"code": language_code},
        }
        if components:
            template["components"] = components
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": normalize_phone(to) or digits_only(to),
            "type": "template",
            "template": template,
        }
        return self._send_message(payload)

    def mark_read(self, wa_message_id: str) -> bool:
        if not wa_message_id or not self.is_configured():
            return False
        payload = {
            "messaging_product": "whatsapp",
            "status": "read",
            "message_id": wa_message_id,
        }
        try:
            resp = self._request("POST", self.messages_url, json_body=payload)
            return resp.status_code in (200, 201)
        except WhatsAppError:
            logger.warning("Could not mark WhatsApp message %s as read", wa_message_id)
            return False

    def download_media(self, media_id: str) -> tuple[bytes, str, str]:
        """Download media privately. Returns (content, mime_type, filename)."""
        self._require_configured()
        if not media_id:
            raise WhatsAppError("Missing WhatsApp media id.")
        meta_url = f"{self.graph_base_url}/{self.api_version}/{media_id}"
        resp = self._request("GET", meta_url)
        meta = self._safe_json(resp)
        if resp.status_code != 200 or not meta.get("url"):
            raise WhatsAppError(_extract_error(resp), status_code=resp.status_code, payload=meta)
        media_url = str(meta["url"])
        parsed = urlparse(media_url)
        if parsed.scheme not in ("https", "http"):
            raise WhatsAppError("WhatsApp returned an invalid media URL.")
        max_bytes = int(getattr(settings, "WHATSAPP_MEDIA_MAX_MB", 16) or 16) * 1024 * 1024
        try:
            media_resp = requests.get(
                media_url,
                headers={"Authorization": f"Bearer {self.access_token}"},
                timeout=self.timeout,
                stream=True,
            )
        except requests.RequestException as exc:
            raise WhatsAppError(f"Could not download WhatsApp media: {exc}") from exc
        if media_resp.status_code != 200:
            raise WhatsAppError(f"WhatsApp media download failed with HTTP {media_resp.status_code}.")
        content = bytearray()
        for chunk in media_resp.iter_content(chunk_size=65536):
            if not chunk:
                continue
            content.extend(chunk)
            if len(content) > max_bytes:
                raise WhatsAppError("WhatsApp media exceeds the allowed size limit.")
        mime = str(meta.get("mime_type") or media_resp.headers.get("Content-Type") or "application/octet-stream")
        filename = str(meta.get("filename") or f"wa-{media_id}")
        return bytes(content), mime, filename


def get_whatsapp_client() -> WhatsAppCloudClient:
    return WhatsAppCloudClient()
