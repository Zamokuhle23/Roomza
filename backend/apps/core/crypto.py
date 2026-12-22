"""Small authenticated-encryption helper using only the Python standard library.

Used for sensitive identity fields such as residential addresses. The key is
derived from IDENTITY_ENCRYPTION_KEY (falling back to DJANGO_SECRET_KEY in
development). Production deployments should set a dedicated high-entropy key.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os

from django.conf import settings

_VERSION = "v1"


def _derive_keys() -> tuple[bytes, bytes]:
    secret = str(
        getattr(settings, "IDENTITY_ENCRYPTION_KEY", "")
        or getattr(settings, "SECRET_KEY", "")
        or "roomza-dev-encryption-key"
    ).encode("utf-8")
    master = hashlib.pbkdf2_hmac("sha256", secret, b"roomza-identity-encryption-v1", 120_000, dklen=32)
    enc_key = hmac.new(master, b"encryption", hashlib.sha256).digest()
    mac_key = hmac.new(master, b"authentication", hashlib.sha256).digest()
    return enc_key, mac_key


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    chunks = []
    counter = 0
    while sum(len(chunk) for chunk in chunks) < length:
        chunks.append(hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return b"".join(chunks)[:length]


def encrypt_text(plaintext: str) -> str:
    if plaintext is None:
        return ""
    data = str(plaintext).encode("utf-8")
    enc_key, mac_key = _derive_keys()
    nonce = os.urandom(16)
    stream = _keystream(enc_key, nonce, len(data))
    ciphertext = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(nonce + ciphertext + tag).decode("ascii")
    return f"{_VERSION}:{token}"


def decrypt_text(token: str) -> str:
    if not token:
        return ""
    if not token.startswith(f"{_VERSION}:"):
        raise ValueError("Unsupported encrypted value format.")
    try:
        raw = base64.urlsafe_b64decode(token.split(":", 1)[1].encode("ascii"))
    except Exception as exc:
        raise ValueError("Invalid encrypted value.") from exc
    if len(raw) < 16 + 32:
        raise ValueError("Invalid encrypted value.")
    nonce, ciphertext, tag = raw[:16], raw[16:-32], raw[-32:]
    enc_key, mac_key = _derive_keys()
    expected = hmac.new(mac_key, nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, tag):
        raise ValueError("Encrypted value failed integrity verification.")
    stream = _keystream(enc_key, nonce, len(ciphertext))
    return bytes(a ^ b for a, b in zip(ciphertext, stream)).decode("utf-8")


def mask_text(value: str, visible: int = 4) -> str:
    if not value:
        return ""
    value = str(value)
    if len(value) <= visible:
        return "*" * len(value)
    return "*" * (len(value) - visible) + value[-visible:]
