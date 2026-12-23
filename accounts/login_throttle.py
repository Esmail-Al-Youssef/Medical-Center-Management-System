"""حدّ محاولات تسجيل الدخول الفاشلة (بلا مكتبات): 5 محاولات فاشلة لاسم المستخدم أو 20 لعنوان IP خلال 15 دقيقة ثم حجب مؤقت.

يعتمد على cache الافتراضي (LocMem لكل عملية؛ يكفي لخادم waitress بعملية واحدة. لعدة عمليات اضبط CACHES على Redis/DB).
IP من `get_password_reset_client_ip` (لا يُثق بـ X-Forwarded-For). النجاح يصفّر عدّاد المستخدم فقط.
"""
import hashlib

from django.core.cache import cache

from .security import get_password_reset_client_ip

USER_LIMIT = 5
IP_LIMIT = 20
WINDOW_SECONDS = 15 * 60


def _keys(request, username):
    ident = hashlib.sha256((username or "").strip().lower().encode("utf-8")).hexdigest()[:32]
    ip = get_password_reset_client_ip(request) or "unknown"
    return f"login-fail:user:{ident}", f"login-fail:ip:{ip}"


def is_locked(request, username):
    user_key, ip_key = _keys(request, username)
    return (cache.get(user_key, 0) >= USER_LIMIT) or (cache.get(ip_key, 0) >= IP_LIMIT)


def record_failure(request, username):
    for key in _keys(request, username):
        if cache.add(key, 1, WINDOW_SECONDS):
            continue
        try:
            cache.incr(key)
        except ValueError:  # انتهت صلاحية المفتاح بين add وincr
            cache.add(key, 1, WINDOW_SECONDS)


def clear_user(request, username):
    cache.delete(_keys(request, username)[0])
