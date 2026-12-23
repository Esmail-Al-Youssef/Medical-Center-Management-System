"""اسم إعدادات قديم للتوافق؛ يحيل الآن إلى إعدادات الإنتاج الآمنة.

يتطلب هذا الملف DJANGO_ALLOWED_HOSTS وDJANGO_CSRF_TRUSTED_ORIGINS صريحين.
لا تُستخدم قائمة trycloudflare عامة أو wildcard.
"""
from .production import *  # noqa: F401,F403
