"""إعدادات نشر Django خلف reverse proxy موثوق أو Quick Tunnel محمي بالبريد.

لا تسمح هذه الإعدادات بنطاق wildcard. يجب تمرير المضيف الدقيق عبر
DJANGO_ALLOWED_HOSTS، والأصل HTTPS الدقيق عبر DJANGO_CSRF_TRUSTED_ORIGINS.
يجب أن تبقى خدمة Waitress مربوطة بـ127.0.0.1 عند استخدام SECURE_PROXY_SSL_HEADER.
"""
import os
from urllib.parse import urlparse

from .base import *  # noqa: F401,F403

DEBUG = False

_truthy = {"1", "true", "yes", "on"}
def _env_bool(name, default="false"):
    return os.environ.get(name, default).strip().lower() in _truthy

_allowed_hosts_env = os.environ.get("DJANGO_ALLOWED_HOSTS", "")
ALLOWED_HOSTS = [host.strip() for host in _allowed_hosts_env.split(",") if host.strip()]
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise RuntimeError(
        "حدّد DJANGO_ALLOWED_HOSTS بأسماء مضيفين صريحة؛ لا يُسمح بقيمة wildcard."
    )

_csrf_env = os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "")
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in _csrf_env.split(",") if origin.strip()]
for origin in CSRF_TRUSTED_ORIGINS:
    parsed = urlparse(origin)
    if parsed.scheme != "https" or not parsed.netloc or parsed.path not in ("", "/"):
        raise RuntimeError(
            "كل قيمة في DJANGO_CSRF_TRUSTED_ORIGINS يجب أن تكون أصلاً HTTPS كاملاً دون مسار."
        )

# Trust forwarded HTTPS only because the application listener is loopback-only
# behind Cloudflare/nginx. Never expose Waitress directly to the network.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = False
# Only the loopback-bound Waitress listener used as cloudflared's origin may
# consume CF-Connecting-IP for OTP rate limiting. Local UI has a separate port.
CLOUDFLARE_TRUSTED_ORIGIN_PORT = int(os.environ.get("CLOUDFLARE_TRUSTED_ORIGIN_PORT", "8001"))
SECURE_SSL_REDIRECT = _env_bool("DJANGO_SECURE_SSL_REDIRECT", "true")
SECURE_REDIRECT_EXEMPT = [r"^healthz/$", r"^readyz/$"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

SECURE_HSTS_SECONDS = max(0, int(os.environ.get("DJANGO_HSTS_SECONDS", "0")))
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
SECURE_HSTS_PRELOAD = SECURE_HSTS_SECONDS > 0

FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2000

# Static files are served by WhiteNoise. Patient/radiology media are NOT added
# to static paths and must continue to use authenticated application views.
MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}
WHITENOISE_AUTOREFRESH = False
WHITENOISE_MAX_AGE = 31536000

# البريد الإلكتروني غير مستخدم في النظام (الاستعادة والتفعيل عبر SMS: انظر SMS_* في .env).
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
DEFAULT_FROM_EMAIL = "no-reply@example.invalid"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "mcms.security": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}

# مراقبة الأخطاء اختيارياً: عيّن SENTRY_DSN وثبّت sentry-sdk (لا بيانات شخصية تُرسل).
_sentry_dsn = os.environ.get("SENTRY_DSN", "").strip()
if _sentry_dsn:
    try:
        import sentry_sdk

        sentry_sdk.init(dsn=_sentry_dsn, send_default_pii=False, traces_sample_rate=float(os.environ.get("SENTRY_TRACES", "0")))
    except ImportError:  # pragma: no cover
        pass

# وضع التوافق القديم يمنح تخمينات (مستشفى/فرع وحيد، وصول سريري للمالك): ممنوع في الإنتاج.
if MCMS_LEGACY_COMPAT:  # noqa: F405
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("MCMS_LEGACY_COMPAT ممنوع في الإنتاج: عطّله (MCMS_LEGACY_COMPAT=0).")
