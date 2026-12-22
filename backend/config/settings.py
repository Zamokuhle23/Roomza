"""
Django settings for ROOMZA platform.
Supports PostgreSQL + Redis in production and local SQLite + LocMemCache out of the box.
"""

from datetime import timedelta
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "roomza-dev-secret-key-change-in-production-9f8a7b6c5d4e3f2a1b",
)

DEBUG = _env_bool("DJANGO_DEBUG", True)
if not DEBUG and SECRET_KEY.startswith("roomza-dev-secret-key"):
    raise RuntimeError(
        "Set a strong DJANGO_SECRET_KEY in the environment before running with DJANGO_DEBUG=False."
    )

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,*").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    # ROOMZA domain apps
    "apps.core",
    "apps.accounts",
    "apps.locations",
    "apps.properties",
    "apps.bookings",
    "apps.payments",
    "apps.identity",
    "apps.whatsapp",
    "apps.rentals",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# Database: PostgreSQL when POSTGRES_DB is set, otherwise local SQLite
if os.environ.get("POSTGRES_DB"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["POSTGRES_DB"],
            "USER": os.environ.get("POSTGRES_USER", "roomza"),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
            "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
            "PORT": os.environ.get("POSTGRES_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# Cache: Redis when REDIS_URL is set, otherwise in-memory cache
if os.environ.get("REDIS_URL"):
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": os.environ["REDIS_URL"],
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
            },
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "roomza-local-cache",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Mbabane"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = Path(os.environ.get("DJANGO_STATIC_ROOT", str(BASE_DIR / "staticfiles")))
WHITENOISE_MAX_AGE = int(os.environ.get("WHITENOISE_MAX_AGE", "31536000"))

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.environ.get("DJANGO_MEDIA_ROOT", str(BASE_DIR / "media")))
MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
# Identity documents and WhatsApp media are stored outside the public media tree.
PRIVATE_MEDIA_ROOT = Path(os.environ.get("PRIVATE_MEDIA_ROOT", str(BASE_DIR / "private_media")))
PRIVATE_MEDIA_ROOT.mkdir(parents=True, exist_ok=True)

DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.environ.get("DATA_UPLOAD_MAX_MEMORY_SIZE", str(20 * 1024 * 1024)))
FILE_UPLOAD_MAX_MEMORY_SIZE = int(os.environ.get("FILE_UPLOAD_MAX_MEMORY_SIZE", str(5 * 1024 * 1024)))

# Transactional email (Gmail SMTP in production; override backend in tests/dev as needed)
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = _env_bool("EMAIL_USE_SSL", False)
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "20"))
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", EMAIL_HOST_USER or "ROOMZA <no-reply@roomza.sz>")
EMAIL_CODE_TTL_MINUTES = int(os.environ.get("EMAIL_CODE_TTL_MINUTES", "10"))
EMAIL_CODE_RESEND_SECONDS = int(os.environ.get("EMAIL_CODE_RESEND_SECONDS", "60"))
EMAIL_CODE_MAX_ATTEMPTS = int(os.environ.get("EMAIL_CODE_MAX_ATTEMPTS", "5"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# CORS
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]
CORS_ALLOWED_ORIGIN_REGEXES = [
    pattern.strip()
    for pattern in os.environ.get("CORS_ALLOWED_ORIGIN_REGEXES", "").split(",")
    if pattern.strip()
]
CORS_ALLOW_CREDENTIALS = True

# Reverse proxy / HTTPS settings. Enable via environment once TLS terminates at Nginx.
if _env_bool("DJANGO_BEHIND_PROXY", False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = _env_bool("DJANGO_SECURE_SSL_REDIRECT", False)
SESSION_COOKIE_SECURE = _env_bool("DJANGO_SECURE_COOKIES", False)
CSRF_COOKIE_SECURE = _env_bool("DJANGO_SECURE_COOKIES", False)
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = _env_bool("DJANGO_SECURE_HSTS_PRELOAD", False)
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
X_FRAME_OPTIONS = "DENY"

# REST Framework
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.AllowAny",
    ),
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "200/minute",
        "user": "600/minute",
        "identity_public": "60/minute",
        "customer_auth": "30/minute",
        "identity_webhook": "300/minute",
        "whatsapp_webhook": "300/minute",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=8),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# ROOMZA domain configuration
ROOMZA_CURRENCY = "SZL"
ROOMZA_CURRENCY_SYMBOL = "E"
ROOMZA_OVERNIGHT_CHECKIN_HOUR = 19   # 19:00
ROOMZA_OVERNIGHT_CHECKOUT_HOUR = 7   # 07:00 next day
ROOMZA_HOURLY_OPEN_HOUR = 7          # 07:00
ROOMZA_HOURLY_CLOSE_HOUR = 22        # 22:00

# MTN MoMo Collections API Configuration (keep secrets in backend env vars only)
# Both the legacy MOMO_* names and the MTN_MOMO_* names from the integration brief are accepted.
def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.environ.get(name)
        if value not in (None, ""):
            return value
    return default


MOMO_ENV = _env("MOMO_ENV", "MTN_MOMO_ENV", default="sandbox").lower()  # "sandbox" | "production"
# 2026 MTN MoMo API base URLs: production moved to momoapi.momo.africa.
MOMO_BASE_URL = _env(
    "MOMO_BASE_URL",
    "MTN_MOMO_BASE_URL",
    default=(
        "https://momoapi.momo.africa"
        if MOMO_ENV == "production"
        else "https://sandbox.momodeveloper.mtn.com"
    ),
).rstrip("/")
MOMO_TARGET_ENVIRONMENT = _env(
    "MOMO_TARGET_ENVIRONMENT",
    "MTN_MOMO_TARGET_ENVIRONMENT",
    default="mtnswaziland" if MOMO_ENV == "production" else "sandbox",
)
MOMO_CURRENCY = _env(
    "MOMO_CURRENCY",
    "MTN_MOMO_CURRENCY",
    default="SZL" if MOMO_ENV == "production" else "EUR",
)
MOMO_SUBSCRIPTION_KEY = _env("MOMO_SUBSCRIPTION_KEY", "MTN_MOMO_SUBSCRIPTION_KEY", default="")
MOMO_API_USER = _env("MOMO_API_USER", "MTN_MOMO_API_USER", default="")
# Under the 2026 MTN MoMo credential upgrade this value is the API user's Credential Token.
MOMO_API_KEY = _env("MOMO_API_KEY", "MTN_MOMO_API_KEY", default="")
MOMO_CALLBACK_URL = os.environ.get("MOMO_CALLBACK_URL", "")
MOMO_CALLBACK_SECRET = os.environ.get("MOMO_CALLBACK_SECRET", "")
MOMO_COUNTRY_CODE = os.environ.get("MOMO_COUNTRY_CODE", "268")
MOMO_HOLD_MINUTES = int(os.environ.get("MOMO_HOLD_MINUTES", "10"))
MOMO_REQUEST_TIMEOUT_SECONDS = int(os.environ.get("MOMO_REQUEST_TIMEOUT_SECONDS", "25"))
# Separate callback for rental payments so rental and short-stay ledgers never mix.
RENTAL_MOMO_CALLBACK_URL = os.environ.get("RENTAL_MOMO_CALLBACK_URL", "")
RENTAL_MOMO_CALLBACK_SECRET = os.environ.get("RENTAL_MOMO_CALLBACK_SECRET", MOMO_CALLBACK_SECRET)

# Long-term rentals configuration (all fee values are admin-configurable via RentalFeeRule)
RENTAL_VIEWING_RESPONSE_TIMEOUT_SECONDS = int(os.environ.get("RENTAL_VIEWING_RESPONSE_TIMEOUT_SECONDS", "300"))
RENTAL_PAYMENT_WINDOW_MINUTES = int(os.environ.get("RENTAL_PAYMENT_WINDOW_MINUTES", "30"))
RENTAL_DEFAULT_CURRENCY = os.environ.get("RENTAL_DEFAULT_CURRENCY", "SZL")
RENTAL_VIEWING_RESERVATION_FEE = os.environ.get("RENTAL_VIEWING_RESERVATION_FEE", "100.00")
RENTAL_TENANT_FINDER_FEE = os.environ.get("RENTAL_TENANT_FINDER_FEE", "500.00")
RENTAL_LANDLORD_LISTING_FEE = os.environ.get("RENTAL_LANDLORD_LISTING_FEE", "100.00")
RENTAL_FINDER_FEE_PERCENTAGE = os.environ.get("RENTAL_FINDER_FEE_PERCENTAGE", "")
RENTAL_LISTING_FEE_PERCENTAGE = os.environ.get("RENTAL_LISTING_FEE_PERCENTAGE", "")
RENTAL_MARK_PROPERTY_RENTED_ON_SUCCESS = os.environ.get("RENTAL_MARK_PROPERTY_RENTED_ON_SUCCESS", "true").lower() in ("1", "true", "yes")
RENTAL_LANDLORD_TERMS_VERSION = os.environ.get("RENTAL_LANDLORD_TERMS_VERSION", "2026-01")
RENTAL_PHOTO_MAX_MB = int(os.environ.get("RENTAL_PHOTO_MAX_MB", "8"))
RENTAL_MAX_PHOTOS_PER_PROPERTY = int(os.environ.get("RENTAL_MAX_PHOTOS_PER_PROPERTY", "15"))

# Optional Disbursements config for automated MoMo refunds
MOMO_DISBURSEMENT_SUBSCRIPTION_KEY = os.environ.get("MOMO_DISBURSEMENT_SUBSCRIPTION_KEY", "")
MOMO_DISBURSEMENT_API_USER = os.environ.get("MOMO_DISBURSEMENT_API_USER", "")
MOMO_DISBURSEMENT_API_KEY = os.environ.get("MOMO_DISBURSEMENT_API_KEY", "")

# ------------------------------------------------------------------------------
# Public base URL used for registration links and WhatsApp notifications
# ------------------------------------------------------------------------------
ROOMZA_PUBLIC_BASE_URL = _env(
    "ROOMZA_PUBLIC_BASE_URL",
    "FRONTEND_URL",
    default="http://localhost:3000",
).rstrip("/")

# ------------------------------------------------------------------------------
# WhatsApp Business Cloud API (Official Meta Graph API)
# ------------------------------------------------------------------------------
WHATSAPP_ACCESS_TOKEN = os.environ.get("WHATSAPP_ACCESS_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_BUSINESS_ACCOUNT_ID = os.environ.get("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
WHATSAPP_VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
META_APP_SECRET = os.environ.get("META_APP_SECRET", "")
WHATSAPP_API_VERSION = os.environ.get("WHATSAPP_API_VERSION", "v21.0")
WHATSAPP_GRAPH_BASE_URL = os.environ.get("WHATSAPP_GRAPH_BASE_URL", "https://graph.facebook.com").rstrip("/")
WHATSAPP_BUSINESS_PHONE = os.environ.get("WHATSAPP_BUSINESS_PHONE", "")
WHATSAPP_RATE_LIMIT_PER_MINUTE = int(os.environ.get("WHATSAPP_RATE_LIMIT_PER_MINUTE", "20"))
WHATSAPP_CONVERSATION_TTL_SECONDS = int(os.environ.get("WHATSAPP_CONVERSATION_TTL_SECONDS", "1800"))
WHATSAPP_REQUEST_TIMEOUT_SECONDS = int(os.environ.get("WHATSAPP_REQUEST_TIMEOUT_SECONDS", "15"))
WHATSAPP_MAX_TEXT_LENGTH = int(os.environ.get("WHATSAPP_MAX_TEXT_LENGTH", "4000"))
WHATSAPP_MEDIA_MAX_MB = int(os.environ.get("WHATSAPP_MEDIA_MAX_MB", "16"))

# ------------------------------------------------------------------------------
# AI Agent (OpenAI-compatible Chat Completions with tool calling)
# ------------------------------------------------------------------------------
AI_PROVIDER = os.environ.get("AI_PROVIDER", "openai").lower()
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
OPENAI_TIMEOUT_SECONDS = int(os.environ.get("OPENAI_TIMEOUT_SECONDS", "45"))
AI_MAX_TOOL_ROUNDS = int(os.environ.get("AI_MAX_TOOL_ROUNDS", "6"))
AI_HISTORY_LIMIT = int(os.environ.get("AI_HISTORY_LIMIT", "20"))
# Deterministic tool-calling fallback is allowed only outside production and only if explicitly enabled.
AI_LOCAL_FALLBACK = _env("AI_LOCAL_FALLBACK", default="true" if DEBUG else "false").lower() in ("1", "true", "yes")
OPENAI_TRANSCRIBE_MODEL = os.environ.get("OPENAI_TRANSCRIBE_MODEL", "whisper-1")

# ------------------------------------------------------------------------------
# Identity verification abstraction
# ------------------------------------------------------------------------------
IDENTITY_PROVIDER = os.environ.get("IDENTITY_PROVIDER", "manual").lower()
IDENTITY_API_KEY = os.environ.get("IDENTITY_API_KEY", "")
IDENTITY_API_BASE_URL = os.environ.get("IDENTITY_API_BASE_URL", "").rstrip("/")
IDENTITY_PARTNER_ID = os.environ.get("IDENTITY_PARTNER_ID", "")
IDENTITY_WEBHOOK_SECRET = os.environ.get("IDENTITY_WEBHOOK_SECRET", "")
IDENTITY_ENCRYPTION_KEY = os.environ.get("IDENTITY_ENCRYPTION_KEY", "")
IDENTITY_SESSION_TTL_MINUTES = int(os.environ.get("IDENTITY_SESSION_TTL_MINUTES", "30"))
IDENTITY_DOCUMENT_MAX_MB = int(os.environ.get("IDENTITY_DOCUMENT_MAX_MB", "10"))
IDENTITY_RETENTION_DAYS = int(os.environ.get("IDENTITY_RETENTION_DAYS", "30"))
IDENTITY_CONSENT_VERSION = os.environ.get("IDENTITY_CONSENT_VERSION", "2026-01")
IDENTITY_ALLOW_MOCK = os.environ.get("IDENTITY_ALLOW_MOCK", "false").lower() in ("1", "true", "yes")
