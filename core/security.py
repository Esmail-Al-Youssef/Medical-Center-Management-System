"""ترويسات أمان إضافية: Content-Security-Policy وPermissions-Policy ومنع تخزين الصفحات الخاصة مؤقتاً.

MCMS_CSP_MODE: enforce (الافتراضي) | report-only | off.
لا سكربتات مضمّنة في القوالب (كلها ملفات static)، لذلك script-src 'self' فقط.
الأنماط المضمّنة (style="...") مسموحة لأن بعض الصفحات تحسب عرض الأشرطة ديناميكياً.
خطوط Google مسموحة لصفحة الدخول فقط عبر font-src/style-src.
"""
from django.conf import settings

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "font-src 'self' data:",
    "img-src 'self' data: blob:",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
PERMISSIONS_POLICY = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()"


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        mode = getattr(settings, "MCMS_CSP_MODE", "enforce")
        if mode == "enforce":
            response.setdefault("Content-Security-Policy", CSP)
        elif mode == "report-only":
            response.setdefault("Content-Security-Policy-Report-Only", CSP)
        response.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        path = request.path
        static_url = getattr(settings, "STATIC_URL", "/static/") or "/static/"
        if not path.startswith(static_url) and getattr(request, "user", None) is not None and request.user.is_authenticated:
            # بيانات طبية: لا تُخزَّن في متصفح مشترك أو وسيط
            response.setdefault("Cache-Control", "no-store")
        return response
