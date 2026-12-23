"""إعدادات التطوير المحلي فقط؛ لا تستخدمها لخدمة عامة أو إنتاجية."""
from .base import *  # noqa: F401,F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

# البريد الإلكتروني غير مستخدم في النظام (الاستعادة والتفعيل عبر SMS).
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
DEFAULT_FROM_EMAIL = "no-reply@example.invalid"
