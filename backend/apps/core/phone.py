"""Phone number helpers shared by WhatsApp, identity and payment flows."""

from __future__ import annotations

import re


def digits_only(phone: str | None) -> str:
    return re.sub(r"\D", "", str(phone or ""))


def normalize_phone(phone: str | None, default_country_code: str = "268") -> str:
    """Normalise a phone number to international digits without a leading '+'.

    Eswatini local numbers are 8 digits; they are prefixed with 268. Numbers
    already in international format are preserved without punctuation.
    """
    digits = digits_only(phone)
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 8:
        digits = f"{default_country_code}{digits}"
    elif len(digits) == 9 and digits.startswith("0"):
        digits = f"{default_country_code}{digits[1:]}"
    return digits


def phone_matches(a: str | None, b: str | None) -> bool:
    left = normalize_phone(a)
    right = normalize_phone(b)
    if not left or not right:
        return False
    if left == right:
        return True
    shorter = min(len(left), len(right))
    if shorter < 8:
        return False
    return left[-shorter:] == right[-shorter:]


def to_e164(phone: str | None, default_country_code: str = "268") -> str:
    normalized = normalize_phone(phone, default_country_code)
    return f"+{normalized}" if normalized else ""
