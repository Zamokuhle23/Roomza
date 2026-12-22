"""
MTN Mobile Money (MoMo) Collections + Disbursements client for ROOMZA.

Configuration is sourced from Django settings (environment variables only).
The production base URL follows the 2026 MTN MoMo API migration to
https://momoapi.momo.africa and the token endpoint now requires the
X-Target-Environment header. Credentials are never exposed to the frontend.
"""

from __future__ import annotations

import base64
import logging
import re
from decimal import Decimal

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger("roomza.payments.momo")

DEFAULT_SANDBOX_BASE_URL = "https://sandbox.momodeveloper.mtn.com"
DEFAULT_PRODUCTION_BASE_URL = "https://momoapi.momo.africa"


class MomoError(Exception):
    def __init__(self, message: str, *, status_code: int | None = None, payload: dict | None = None, code: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}
        self.code = code


class MomoConfigurationError(MomoError):
    pass


class MomoRequestError(MomoError):
    pass


def normalize_msisdn(phone: str, *, country_code: str | None = None) -> str:
    digits = re.sub(r"\D", "", phone or "")
    cc = country_code or getattr(settings, "MOMO_COUNTRY_CODE", "268")
    if len(digits) == 8:
        digits = f"{cc}{digits}"
    if not (8 <= len(digits) <= 15):
        raise ValueError("Enter a valid MTN MoMo phone number (e.g. +268 76XX XXXX).")
    return digits


def _extract_error(resp: requests.Response) -> str:
    try:
        data = resp.json()
    except Exception:
        text = (resp.text or "").strip()
        return text[:300] or f"MTN MoMo request failed with HTTP {resp.status_code}."
    if isinstance(data, dict):
        for key in ("message", "detail", "error", "errorMessage"):
            if data.get(key):
                return str(data[key])
    return str(data)[:300] or f"MTN MoMo request failed with HTTP {resp.status_code}."


class _MomoClientBase:
    product: str = "collection"

    def __init__(self):
        env = str(getattr(settings, "MOMO_ENV", "sandbox")).lower()
        self.environment = env
        default_base = DEFAULT_PRODUCTION_BASE_URL if env == "production" else DEFAULT_SANDBOX_BASE_URL
        self.base_url = str(getattr(settings, "MOMO_BASE_URL", "") or default_base).rstrip("/")
        self.target_environment = str(
            getattr(settings, "MOMO_TARGET_ENVIRONMENT", "") or ("mtnswaziland" if env == "production" else "sandbox")
        )
        self.subscription_key = str(getattr(settings, "MOMO_SUBSCRIPTION_KEY", "") or "")
        self.api_user = str(getattr(settings, "MOMO_API_USER", "") or "")
        self.api_key = str(getattr(settings, "MOMO_API_KEY", "") or "")
        self.timeout = int(getattr(settings, "MOMO_REQUEST_TIMEOUT_SECONDS", 25) or 25)

    def is_configured(self) -> bool:
        return bool(self.subscription_key and self.api_user and self.api_key)

    def _require_configured(self) -> None:
        if not self.is_configured():
            raise MomoConfigurationError(
                "MTN MoMo credentials are not configured. Set MOMO_SUBSCRIPTION_KEY, MOMO_API_USER and MOMO_API_KEY in backend/.env."
            )

    @property
    def token_url(self) -> str:
        return f"{self.base_url}/{self.product}/token/"

    def _token_cache_key(self) -> str:
        return f"roomza:momo:token:{self.product}:{self.environment}:{self.api_user}:{self.base_url}"

    def get_access_token(self, *, force_refresh: bool = False) -> str:
        self._require_configured()
        cache_key = self._token_cache_key()
        if not force_refresh:
            cached = cache.get(cache_key)
            if cached:
                return cached

        credentials = base64.b64encode(f"{self.api_user}:{self.api_key}".encode("utf-8")).decode("ascii")
        headers = {
            "Authorization": f"Basic {credentials}",
            "Ocp-Apim-Subscription-Key": self.subscription_key,
            "X-Target-Environment": self.target_environment,
            "Cache-Control": "no-cache",
        }
        try:
            resp = requests.post(self.token_url, headers=headers, timeout=self.timeout)
        except requests.RequestException as exc:
            raise MomoRequestError(f"Could not reach MTN MoMo token endpoint: {exc}") from exc

        if resp.status_code not in (200, 201):
            raise MomoRequestError(
                _extract_error(resp),
                status_code=resp.status_code,
                payload=self._safe_json(resp),
                code="token_failed",
            )

        data = self._safe_json(resp)
        token = data.get("access_token")
        if not token:
            raise MomoRequestError("MTN MoMo token response did not include an access_token.", payload=data, code="token_missing")

        try:
            expires_in = int(data.get("expires_in", 3600))
        except (TypeError, ValueError):
            expires_in = 3600
        cache.set(cache_key, token, max(expires_in - 60, 60))
        return token

    def _auth_headers(self, token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "X-Target-Environment": self.target_environment,
            "Ocp-Apim-Subscription-Key": self.subscription_key,
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
        }

    def _request(self, method: str, path: str, *, json_body: dict | None = None, extra_headers: dict | None = None) -> requests.Response:
        url = f"{self.base_url}{path}"
        token = self.get_access_token()
        headers = self._auth_headers(token)
        if extra_headers:
            headers.update(extra_headers)

        try:
            resp = requests.request(method, url, headers=headers, json=json_body, timeout=self.timeout)
            if resp.status_code == 401:
                token = self.get_access_token(force_refresh=True)
                headers = self._auth_headers(token)
                if extra_headers:
                    headers.update(extra_headers)
                resp = requests.request(method, url, headers=headers, json=json_body, timeout=self.timeout)
        except requests.RequestException as exc:
            raise MomoRequestError(f"Could not reach MTN MoMo API: {exc}") from exc
        return resp

    @staticmethod
    def _safe_json(resp: requests.Response) -> dict:
        try:
            data = resp.json()
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}


class MomoCollectionsClient(_MomoClientBase):
    product = "collection"

    def request_to_pay(
        self,
        *,
        reference_id: str,
        amount: str | Decimal,
        currency: str,
        phone: str,
        external_id: str,
        payer_message: str,
        payee_note: str,
        callback_url: str | None = None,
    ) -> dict:
        self._require_configured()
        payload = {
            "amount": str(amount),
            "currency": currency,
            "externalId": str(external_id),
            "payer": {"partyIdType": "MSISDN", "partyId": str(phone)},
            "payerMessage": payer_message[:160],
            "payeeNote": payee_note[:160],
        }
        extra_headers = {"X-Reference-Id": str(reference_id)}
        if callback_url:
            extra_headers["X-Callback-Url"] = callback_url
        resp = self._request("POST", "/collection/v1_0/requesttopay", json_body=payload, extra_headers=extra_headers)
        if resp.status_code not in (200, 201, 202):
            raise MomoRequestError(
                _extract_error(resp),
                status_code=resp.status_code,
                payload=self._safe_json(resp),
                code="request_to_pay_failed",
            )
        return {
            "http_status": resp.status_code,
            "request_payload": payload,
            "response_body": self._safe_json(resp),
        }

    def get_transaction_status(self, reference_id: str) -> dict:
        self._require_configured()
        resp = self._request("GET", f"/collection/v1_0/requesttopay/{reference_id}")
        if resp.status_code != 200:
            raise MomoRequestError(
                _extract_error(resp),
                status_code=resp.status_code,
                payload=self._safe_json(resp),
                code="status_failed",
            )
        data = self._safe_json(resp)
        if not data:
            raise MomoRequestError("MTN MoMo returned an empty transaction status response.", payload={}, code="status_empty")
        return data


class MomoDisbursementClient(_MomoClientBase):
    product = "disbursement"
    refund_api_version = "v2_0"

    def __init__(self):
        super().__init__()
        self.subscription_key = str(getattr(settings, "MOMO_DISBURSEMENT_SUBSCRIPTION_KEY", "") or "")
        self.api_user = str(getattr(settings, "MOMO_DISBURSEMENT_API_USER", "") or "")
        self.api_key = str(getattr(settings, "MOMO_DISBURSEMENT_API_KEY", "") or "")

    def refund(
        self,
        *,
        reference_id: str,
        amount: str | Decimal,
        currency: str,
        external_id: str,
        payer_message: str,
        payee_note: str,
        reference_id_to_refund: str,
        callback_url: str | None = None,
    ) -> dict:
        self._require_configured()
        payload = {
            "amount": str(amount),
            "currency": currency,
            "externalId": str(external_id),
            "payerMessage": payer_message[:160],
            "payeeNote": payee_note[:160],
            "referenceIdToRefund": str(reference_id_to_refund),
        }
        extra_headers = {"X-Reference-Id": str(reference_id)}
        if callback_url:
            extra_headers["X-Callback-Url"] = callback_url
        resp = self._request(
            "POST",
            f"/disbursement/{self.refund_api_version}/refund",
            json_body=payload,
            extra_headers=extra_headers,
        )
        if resp.status_code not in (200, 201, 202):
            raise MomoRequestError(
                _extract_error(resp),
                status_code=resp.status_code,
                payload=self._safe_json(resp),
                code="refund_failed",
            )
        return {
            "http_status": resp.status_code,
            "request_payload": payload,
            "response_body": self._safe_json(resp),
        }

    def get_refund_status(self, reference_id: str) -> dict:
        self._require_configured()
        resp = self._request("GET", f"/disbursement/{self.refund_api_version}/refund/{reference_id}")
        if resp.status_code != 200:
            raise MomoRequestError(
                _extract_error(resp),
                status_code=resp.status_code,
                payload=self._safe_json(resp),
                code="refund_status_failed",
            )
        data = self._safe_json(resp)
        if not data:
            raise MomoRequestError("MTN MoMo returned an empty refund status response.", payload={}, code="refund_status_empty")
        return data
