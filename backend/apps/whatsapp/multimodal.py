"""Multimodal preparation: speech-to-text abstraction for WhatsApp voice notes."""

from __future__ import annotations

import logging

import requests
from django.conf import settings

logger = logging.getLogger("roomza.whatsapp.multimodal")


class BaseTranscriber:
    def transcribe(self, content: bytes, *, filename: str = "voice.ogg", content_type: str = "audio/ogg") -> str | None:
        raise NotImplementedError


class NullTranscriber(BaseTranscriber):
    def transcribe(self, content: bytes, *, filename: str = "voice.ogg", content_type: str = "audio/ogg") -> str | None:
        return None


class OpenAITranscriber(BaseTranscriber):
    def __init__(self):
        self.api_key = str(getattr(settings, "OPENAI_API_KEY", "") or "")
        self.base_url = str(getattr(settings, "OPENAI_BASE_URL", "https://api.openai.com/v1") or "").rstrip("/")
        self.model = str(getattr(settings, "OPENAI_TRANSCRIBE_MODEL", "whisper-1") or "whisper-1")
        self.timeout = int(getattr(settings, "OPENAI_TIMEOUT_SECONDS", 45) or 45)

    def transcribe(self, content: bytes, *, filename: str = "voice.ogg", content_type: str = "audio/ogg") -> str | None:
        if not self.api_key or not content:
            return None
        try:
            resp = requests.post(
                f"{self.base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": (filename, content, content_type or "audio/ogg")},
                data={"model": self.model, "language": "en"},
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            logger.warning("Voice note transcription request failed: %s", exc)
            return None
        if resp.status_code != 200:
            logger.warning("Voice note transcription failed with HTTP %s", resp.status_code)
            return None
        try:
            text = str((resp.json() or {}).get("text") or "").strip()
            return text or None
        except Exception:
            return None


def get_transcriber() -> BaseTranscriber:
    if getattr(settings, "OPENAI_API_KEY", ""):
        return OpenAITranscriber()
    return NullTranscriber()
