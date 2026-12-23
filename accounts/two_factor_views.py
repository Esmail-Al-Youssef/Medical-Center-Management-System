"""التحقق بخطوتين (TOTP): الإعداد/التعطيل من الملف الشخصي، والتحقق بعد تسجيل الدخول."""
from django import forms
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext, gettext_lazy as _
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.generic import View

from . import totp

ISSUER = "Medical Center"
SESSION_OK = "mc_2fa_ok"
SESSION_PENDING = "mc_2fa_pending_secret"
FAIL_LIMIT = 5
FAIL_WINDOW = 15 * 60


class CodeForm(forms.Form):
    code = forms.CharField(
        label=_("رمز التحقق (6 أرقام) أو رمز استرداد"), max_length=24,
        widget=forms.TextInput(attrs={"class": "form-control", "inputmode": "numeric", "autocomplete": "one-time-code", "autofocus": True, "dir": "ltr"}),
    )


class DisableForm(CodeForm):
    password = forms.CharField(label=_("كلمة المرور الحالية"), widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "current-password"}))
    field_order = ["password", "code"]


def _fail_key(user):
    return f"totp-fail:{user.pk}"


def _too_many(user):
    return cache.get(_fail_key(user), 0) >= FAIL_LIMIT


def _record_fail(user):
    if not cache.add(_fail_key(user), 1, FAIL_WINDOW):
        try:
            cache.incr(_fail_key(user))
        except ValueError:
            cache.add(_fail_key(user), 1, FAIL_WINDOW)


def _check_code(user, secret, code):
    """يتحقق من الرمز مع منع إعادة استخدام نفس الرمز (replay) وحدّ المحاولات. يعيد True/False."""
    if _too_many(user):
        return False
    counter = totp.verify(secret, code)
    if counter is None:
        _record_fail(user)
        return False
    used_key = f"totp-used:{user.pk}:{counter}"
    if not cache.add(used_key, 1, 120):
        _record_fail(user)
        return False
    cache.delete(_fail_key(user))
    return True


@method_decorator([never_cache, sensitive_post_parameters()], name="dispatch")
class TwoFactorSetupView(LoginRequiredMixin, View):
    template_name = "accounts/two_factor_setup.html"

    def _context(self, request, form):
        user = request.user
        context = {"form": form, "enabled": user.totp_enabled}
        if not user.totp_enabled:
            secret = request.session.get(SESSION_PENDING)
            if not secret:
                secret = totp.generate_secret()
                request.session[SESSION_PENDING] = secret
            context.update(secret=totp.group(secret), uri=totp.provisioning_uri(secret, user.username, ISSUER))
        return context

    def get(self, request):
        form = DisableForm() if request.user.totp_enabled else CodeForm()
        return render(request, self.template_name, self._context(request, form))

    def post(self, request):
        user = request.user
        if user.totp_enabled:  # تعطيل: كلمة المرور + رمز حالي
            form = DisableForm(request.POST)
            if form.is_valid():
                if user.check_password(form.cleaned_data["password"]) and _check_code(user, user.totp_secret, form.cleaned_data["code"]):
                    user.totp_enabled, user.totp_secret, user.totp_recovery = False, "", ""
                    user.save(update_fields=["totp_enabled", "totp_secret", "totp_recovery"])
                    request.session.pop(SESSION_OK, None)
                    messages.success(request, gettext("تم تعطيل التحقق بخطوتين."))
                    return redirect("accounts:two_factor_setup")
                form.add_error(None, gettext("كلمة المرور أو الرمز غير صحيح."))
            return render(request, self.template_name, self._context(request, form))
        form = CodeForm(request.POST)  # تفعيل: رمز من التطبيق يثبت أن المفتاح أُضيف
        secret = request.session.get(SESSION_PENDING)
        if form.is_valid() and secret:
            if _check_code(user, secret, form.cleaned_data["code"]):
                codes, stored = totp.generate_recovery_codes()
                user.totp_secret, user.totp_enabled, user.totp_recovery = secret, True, stored
                user.save(update_fields=["totp_secret", "totp_enabled", "totp_recovery"])
                request.session.pop(SESSION_PENDING, None)
                request.session[SESSION_OK] = True
                messages.success(request, gettext("تم تفعيل التحقق بخطوتين."))
                # تُعرض رموز الاسترداد مرة واحدة فقط (لا تُخزَّن بنص صريح)
                response = render(request, self.template_name, {**self._context(request, DisableForm()), "recovery_codes": codes})
                response["Cache-Control"] = "no-store"
                return response
            form.add_error("code", gettext("الرمز غير صحيح. تأكد من ساعة هاتفك وحاول مجدداً."))
        return render(request, self.template_name, self._context(request, form))


@method_decorator([never_cache, sensitive_post_parameters()], name="dispatch")
class TwoFactorVerifyView(LoginRequiredMixin, View):
    template_name = "accounts/two_factor_verify.html"

    def _next(self, request):
        target = request.GET.get("next") or request.POST.get("next") or ""
        if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            return target
        return reverse("dashboard:home")

    def get(self, request):
        if not request.user.totp_enabled or request.session.get(SESSION_OK):
            return redirect(self._next(request))
        return render(request, self.template_name, {"form": CodeForm(), "next": self._next(request)})

    def post(self, request):
        user = request.user
        if not user.totp_enabled:
            return redirect(self._next(request))
        form = CodeForm(request.POST)
        if form.is_valid():
            code = form.cleaned_data["code"]
            if not _too_many(user) and not code.strip().isdigit():
                ok, remaining = totp.consume_recovery(user.totp_recovery, code)
                if ok:  # رمز استرداد صالح: يُستهلك
                    user.totp_recovery = remaining
                    user.save(update_fields=["totp_recovery"])
                    cache.delete(_fail_key(user))
                    request.session[SESSION_OK] = True
                    messages.warning(request, gettext("استُخدم رمز استرداد. تبقّى %(n)d رمز.") % {"n": len([h for h in remaining.split("\n") if h])})
                    return redirect(self._next(request))
            if _check_code(user, user.totp_secret, code):
                request.session[SESSION_OK] = True
                return redirect(self._next(request))
            if _too_many(user):
                logout(request)
                messages.error(request, gettext("محاولات كثيرة. سجّل الدخول من جديد بعد 15 دقيقة."))
                return redirect("accounts:login")
            form.add_error("code", gettext("الرمز غير صحيح."))
        return render(request, self.template_name, {"form": form, "next": self._next(request)})
