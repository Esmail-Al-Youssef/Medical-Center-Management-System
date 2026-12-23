"""يمنع المستخدم الذي فرض عليه المدير تغيير كلمة المرور من استخدام النظام قبل تغييرها."""
import time
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext


class MustChangePasswordMiddleware:
    """يحوّل أي طلب من مستخدم must_change_password إلى صفحة تغيير كلمة المرور.

    المسموح فقط: صفحة التغيير وصفحة النجاح وتسجيل الخروج وتبديل اللغة.
    يجب وضعه بعد AuthenticationMiddleware وMessageMiddleware.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def _allowed_paths():
        return {
            reverse("accounts:password_change"),
            reverse("accounts:password_change_done"),
            reverse("accounts:logout"),
            reverse("set_language"),
        }

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            user is not None
            and user.is_authenticated
            and getattr(user, "must_change_password", False)
            and request.path_info not in self._allowed_paths()
        ):
            if request.method in ("GET", "HEAD"):
                messages.warning(request, gettext("يجب تغيير كلمة المرور قبل متابعة استخدام النظام."))
            return redirect("accounts:password_change")
        return self.get_response(request)


class IdleTimeoutMiddleware:
    """يُنهي جلسة المستخدم المسجَّل بعد خمول (افتراضياً 60 دقيقة؛ MCMS_IDLE_TIMEOUT_MINUTES، و0 يعطّل).

    يخزّن آخر نشاط في الجلسة ويحدّثه كل دقيقة على الأكثر (لا كتابة جلسة في كل طلب).
    يجب وضعه بعد AuthenticationMiddleware وMessageMiddleware.
    """

    REFRESH_EVERY = 60

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        minutes = getattr(settings, "MCMS_IDLE_TIMEOUT_MINUTES", 0)
        user = getattr(request, "user", None)
        if minutes and user is not None and user.is_authenticated:
            now = time.time()
            last = request.session.get("mc_last_activity")
            if last is not None and now - last > minutes * 60:
                logout(request)
                messages.info(request, gettext("انتهت جلستك بسبب عدم النشاط. سجّل الدخول من جديد."))
                return redirect(f"{reverse('accounts:login')}?next={request.path}")
            if last is None or now - last > self.REFRESH_EVERY:
                request.session["mc_last_activity"] = now
        return self.get_response(request)


class TwoFactorMiddleware:
    """يفرض التحقق بخطوتين: (1) مستخدم مفعّل 2FA لم يُدخل الرمز في هذه الجلسة ← صفحة التحقق؛
    (2) دور ضمن MCMS_REQUIRE_2FA_ROLES لم يفعّل 2FA بعد ← صفحة الإعداد.
    يُوضع بعد AuthenticationMiddleware وMessageMiddleware.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def _always_allowed(path):
        static_url = getattr(settings, "STATIC_URL", "/static/") or "/static/"
        return path.startswith(static_url) or path in {reverse("accounts:logout"), reverse("set_language"), reverse("manifest")}

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not self._always_allowed(request.path):
            verify_url = reverse("accounts:two_factor_verify")
            setup_url = reverse("accounts:two_factor_setup")
            if user.totp_enabled:
                if not request.session.get("mc_2fa_ok") and request.path != verify_url:
                    return redirect(f"{verify_url}?next={quote(request.get_full_path())}")
            elif user.role in getattr(settings, "MCMS_REQUIRE_2FA_ROLES", []) and request.path != setup_url:
                messages.warning(request, gettext("دورك يتطلب تفعيل التحقق بخطوتين قبل المتابعة."))
                return redirect(setup_url)
        return self.get_response(request)
