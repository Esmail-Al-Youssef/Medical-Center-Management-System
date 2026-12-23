"""
عروض (Views) تطبيق accounts: تسجيل الدخول/الخروج، وإنشاء مستخدمين
جدد من قِبل مدير النظام فقط.

كل حماية الصلاحيات هنا تتم على مستوى الخادم فعلياً عبر
core.mixins.RoleRequiredMixin أو LoginRequiredMixin الأصلي من
Django — وليس بإخفاء رابط في القالب، وفق قاعدة الأمان الإلزامية.
"""
from django.contrib.auth import views as auth_views
from django.contrib.admin.models import LogEntry, ADDITION, CHANGE
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password, check_password
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.utils import timezone
from django.forms.utils import ErrorDict
from django.utils.translation import gettext, gettext_lazy as _
from django.views.decorators.debug import sensitive_post_parameters
from django.utils.decorators import method_decorator
from datetime import timedelta
import hashlib
import hmac
import secrets
from django.shortcuts import get_object_or_404, redirect, render
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView, View

from core.mixins import RoleRequiredMixin

from .forms import AvatarForm, LoginForm, StaffCreationForm, StaffPasswordChangeForm, StaffSetPasswordForm, StaffUpdateForm, PasswordResetOTPRequestForm, PasswordResetOTPVerifyForm
from core import sms

from .models import User, UserRole, PasswordResetOTP
from .phone import find_account_by_phone
from . import login_throttle
from .security import get_password_reset_client_ip


class LoginView(auth_views.LoginView):
    """
    عرض تسجيل الدخول. نرث من LoginView الأصلي لـDjango (الذي يتعامل
    فعلياً مع CSRF، إعادة التوجيه الآمنة، وقفل الجلسة القديمة عند
    تسجيل دخول جديد) ونخصص فقط القالب ونموذج الإدخال.
    """

    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True  # مستخدم مسجَّل دخوله مسبقاً يُعاد توجيهه بدل رؤية نموذج الدخول من جديد


    def post(self, request, *args, **kwargs):
        self._locked = login_throttle.is_locked(request, request.POST.get("username", ""))
        if self._locked:
            form = self.get_form()
            form.cleaned_data = {}  # لا نستدعي authenticate أثناء الحجب
            form._errors = ErrorDict()
            form.add_error(None, gettext("محاولات فاشلة كثيرة. حاول مجدداً بعد 15 دقيقة."))
            return self.form_invalid(form)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        if not getattr(self, "_locked", False):
            login_throttle.record_failure(self.request, self.request.POST.get("username", ""))
        return super().form_invalid(form)

    def form_valid(self, form):
        response = super().form_valid(form)
        login_throttle.clear_user(self.request, self.request.POST.get("username", ""))
        # الافتراضي الآمن هو انتهاء الجلسة عند إغلاق المتصفح.
        # لا نغيّر إعداداً عاماً؛ نمدد هذه الجلسة فقط عند اختيار "تذكرني".
        if self.request.POST.get("remember_me") == "1":
            from django.conf import settings
            self.request.session.set_expiry(settings.SESSION_COOKIE_AGE)
        else:
            self.request.session.set_expiry(0)
        return response


class PasswordResetOTPRequestView(View):
    """طلب رمز استعادة كلمة المرور عبر SMS إلى رقم الهاتف المسجّل. الرد موحّد دائماً (لا كشف لوجود الحساب)."""

    template_name = "accounts/password_reset_form.html"
    success_url = reverse_lazy("accounts:password_reset_done")

    def get(self, request):
        request.session.pop("password_reset_otp_id", None)
        request.session.pop("password_reset_verified", None)
        return self.render(request, PasswordResetOTPRequestForm())

    def post(self, request):
        form = PasswordResetOTPRequestForm(request.POST)
        if not form.is_valid():
            return self.render(request, form)
        phone = form.cleaned_data["phone"].strip()
        request.session.pop("password_reset_otp_id", None)
        request.session.pop("password_reset_verified", None)
        request.session.pop("password_reset_phone", None)
        # يفشل بأمان: لا مزوّد رسائل = لا استعادة (ولا يُطبع الرمز في أي سجل).
        if not sms.is_enabled():
            messages.warning(
                request,
                gettext("استعادة كلمة المرور عبر الرسائل النصية غير مفعّلة حالياً. راجع مدير النظام."),
            )
            return HttpResponseRedirect(self.success_url)
        request.session["password_reset_phone"] = phone
        user, account_phone = find_account_by_phone(phone)
        if user:
            ip = get_password_reset_client_ip(request)
            ip_hash = hmac.new(settings.SECRET_KEY.encode(), ip.encode(), hashlib.sha256).hexdigest() if ip else ""
            code = None
            challenge = None
            # نقفل صف الحساب أثناء فحص الحدود وإنشاء التحدّي كي لا يتجاوز طلبان متوازيان نافذة إعادة الإرسال.
            with transaction.atomic():
                user = get_user_model().objects.select_for_update().get(pk=user.pk)
                now = timezone.now()
                recent_user = PasswordResetOTP.objects.filter(user=user, created_at__gte=now - timedelta(minutes=15))
                recent_ip = PasswordResetOTP.objects.filter(request_ip_hash=ip_hash, created_at__gte=now - timedelta(minutes=15)) if ip_hash else PasswordResetOTP.objects.none()
                throttled = (recent_user.filter(created_at__gte=now - timedelta(seconds=60)).exists()
                             or recent_user.count() >= 3 or recent_ip.count() >= 5)
                if not throttled:
                    code = f"{secrets.randbelow(1_000_000):06d}"
                    PasswordResetOTP.objects.filter(user=user, consumed_at__isnull=True).update(consumed_at=now)
                    challenge = PasswordResetOTP.objects.create(
                        user=user, code_hash=make_password(code),
                        expires_at=now + timedelta(minutes=5), request_ip_hash=ip_hash)
            if challenge and code:
                text = gettext("رمز استعادة كلمة المرور: %(code)s (صالح 5 دقائق). لا تشاركه مع أحد.") % {"code": code}
                if sms.send_sms(account_phone, text):
                    request.session["password_reset_otp_id"] = challenge.pk
                    request.session.pop("password_reset_verified", None)
                else:
                    challenge.consumed_at = timezone.now()
                    challenge.save(update_fields=["consumed_at"])
        return HttpResponseRedirect(self.success_url)

    def render(self, request, form):
        from django.shortcuts import render
        return render(request, self.template_name, {"form": form})


class PasswordResetOTPDoneView(View):
    """Completion page for the SMS OTP request flow."""
    def get(self, request):
        from django.shortcuts import render
        return render(request, "accounts/password_reset_done.html")

class PasswordResetVerifyView(View):
    template_name = "accounts/password_reset_verify.html"

    def get(self, request):
        return self.render(request, PasswordResetOTPVerifyForm())

    def post(self, request):
        form = PasswordResetOTPVerifyForm(request.POST)
        if not form.is_valid():
            return self.render(request, form)
        challenge_id = request.session.get("password_reset_otp_id")
        if not challenge_id:
            messages.error(request, gettext("انتهت جلسة الاستعادة. اطلب رمزاً جديداً."))
            return redirect("accounts:password_reset")
        now = timezone.now()
        with transaction.atomic():
            try:
                challenge = PasswordResetOTP.objects.select_for_update().get(pk=challenge_id)
            except (PasswordResetOTP.DoesNotExist, ValueError, TypeError):
                challenge = None
            if (not challenge or challenge.consumed_at or challenge.verified_at
                    or challenge.expires_at <= now or challenge.attempts >= 5):
                messages.error(request, gettext("الرمز غير صالح أو انتهت صلاحيته. اطلب رمزاً جديداً."))
                return redirect("accounts:password_reset")
            challenge.attempts += 1
            if not check_password(form.cleaned_data["code"], challenge.code_hash):
                challenge.save(update_fields=["attempts"])
                if challenge.attempts >= 5:
                    challenge.consumed_at = now
                    challenge.save(update_fields=["attempts", "consumed_at"])
                form.add_error("code", gettext("رمز التحقق غير صحيح."))
                return self.render(request, form)
            challenge.verified_at = now
            challenge.save(update_fields=["attempts", "verified_at"])
        request.session.cycle_key()
        request.session["password_reset_verified"] = True
        return redirect("accounts:password_reset_new_password")

    def render(self, request, form):
        from django.shortcuts import render
        return render(request, self.template_name, {"form": form})


@method_decorator(sensitive_post_parameters("new_password1", "new_password2"), name="dispatch")
class PasswordResetNewPasswordView(View):
    template_name = "accounts/password_reset_new_password.html"

    def get_challenge(self, request, lock=False):
        if not request.session.get("password_reset_verified"):
            return None
        challenge_id = request.session.get("password_reset_otp_id")
        qs = PasswordResetOTP.objects.select_related("user")
        if lock:
            qs = qs.select_for_update()
        try:
            challenge = qs.get(pk=challenge_id)
        except (PasswordResetOTP.DoesNotExist, ValueError, TypeError):
            return None
        if challenge.consumed_at or not challenge.verified_at or challenge.expires_at <= timezone.now():
            return None
        return challenge

    def get(self, request):
        challenge = self.get_challenge(request)
        if not challenge:
            return redirect("accounts:password_reset")
        return self.render(request, StaffSetPasswordForm(challenge.user))

    def post(self, request):
        with transaction.atomic():
            challenge = self.get_challenge(request, lock=True)
            if not challenge:
                messages.error(request, gettext("انتهت صلاحية جلسة الاستعادة. ابدأ من جديد."))
                return redirect("accounts:password_reset")
            form = StaffSetPasswordForm(challenge.user, request.POST)
            if not form.is_valid():
                return self.render(request, form)
            form.save()
            challenge.consumed_at = timezone.now()
            challenge.save(update_fields=["consumed_at"])
        request.session.pop("password_reset_otp_id", None)
        request.session.pop("password_reset_verified", None)
        request.session.pop("password_reset_phone", None)
        return redirect("accounts:password_reset_otp_complete")

    def render(self, request, form):
        from django.shortcuts import render
        return render(request, self.template_name, {"form": form})


class PasswordResetOTPCompleteView(View):
    def get(self, request):
        from django.shortcuts import render
        return render(request, "accounts/password_reset_complete.html")


class PasswordChangeView(auth_views.PasswordChangeView):
    """
    تغيير كلمة المرور لمستخدم مسجَّل دخوله ويعرف كلمة مروره الحالية
    (مختلف عن استعادة كلمة المرور عبر البريد الإلكتروني أعلاه، والتي
    هي لمن نسي كلمة مروره بالكامل). Django يتحقق تلقائياً من تسجيل
    الدخول هنا (login_required مطبَّق أصلاً داخل PasswordChangeView).
    """

    template_name = "accounts/password_change_form.html"
    form_class = StaffPasswordChangeForm
    success_url = reverse_lazy("accounts:password_change_done")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["forced_change"] = bool(getattr(self.request.user, "must_change_password", False))
        return context


class PasswordChangeDoneView(auth_views.PasswordChangeDoneView):
    template_name = "accounts/password_change_done.html"


class LogoutView(auth_views.LogoutView):
    """
    عرض تسجيل الخروج. يقبل فقط طلبات POST (سلوك Django الآمن
    الافتراضي منذ الإصدارات الحديثة)، وهو ما يطابق استخدام <form
    method="post"> في templates/base.html (الدورة 11) بدل رابط <a>
    عادي — تسجيل الخروج عبر GET عرضة لهجمات CSRF بسيطة، لذلك هذا
    التصميم مقصود وليس تفصيلاً عرضياً.
    """

    next_page = reverse_lazy("accounts:login")


def staff_scope(queryset, actor):
    """مدير الفرع يرى ويدير موظفي فرعه فقط، وبلا مدراء نظام ولا مدراء فروع."""
    from core.branches import allowed_branches, user_is_branch_manager

    if not user_is_branch_manager(actor):
        return queryset
    ids = [b.pk for b in allowed_branches(actor)]
    return queryset.filter(branches__in=ids).exclude(role=UserRole.ADMIN).exclude(pk=actor.pk).distinct()


class StaffCreateView(RoleRequiredMixin, LoginRequiredMixin, SuccessMessageMixin, CreateView):
    """
    إنشاء مستخدم جديد (موظف/طبيب/ممرض/إلخ) — محصور بدور ADMIN فقط
    على مستوى الخادم فعلياً عبر allowed_roles. أي محاولة وصول مباشرة
    لهذا الرابط من مستخدم بدور آخر تُرفض بـ403، بغض النظر عمّا إذا
    كان الرابط ظاهراً في واجهته أم لا.
    """

    allowed_roles = [UserRole.ADMIN]
    form_class = StaffCreationForm
    template_name = "accounts/staff_form.html"
    success_url = reverse_lazy("accounts:staff_create")
    success_message = _("تم إنشاء المستخدم بنجاح.")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["actor"] = self.request.user
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.object.role == UserRole.ADMIN:
            LogEntry.objects.log_actions(
                user_id=self.request.user.pk,
                queryset=User.objects.filter(pk=self.object.pk),
                action_flag=ADDITION,
                change_message="Created application ADMIN role account via staff management.",
            )
        return response


class StaffListView(RoleRequiredMixin, LoginRequiredMixin, ListView):
    """قائمة حسابات الموظفين، متاحة لمدير النظام فقط."""

    allowed_roles = [UserRole.ADMIN]
    model = User
    template_name = "accounts/staff_list.html"
    context_object_name = "staff_members"
    ordering = ("role", "first_name", "last_name", "username")
    paginate_by = 30

    def get_queryset(self):
        # لا نعرض حسابات المرضى ضمن إدارة حسابات طاقم المركز.
        return staff_scope(super().get_queryset().exclude(role=UserRole.PATIENT).filter(deleted_at__isnull=True), self.request.user)


class StaffUpdateView(RoleRequiredMixin, LoginRequiredMixin, SuccessMessageMixin, UpdateView):
    allowed_roles = [UserRole.ADMIN]
    model = User
    form_class = StaffUpdateForm
    template_name = "accounts/staff_form.html"
    success_url = reverse_lazy("accounts:staff_list")
    success_message = _("تم تحديث بيانات المستخدم بنجاح.")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["actor"] = self.request.user
        return kwargs

    def form_valid(self, form):
        old_role = self.get_object().role
        response = super().form_valid(form)
        if old_role != UserRole.ADMIN and self.object.role == UserRole.ADMIN:
            LogEntry.objects.log_actions(
                user_id=self.request.user.pk,
                queryset=User.objects.filter(pk=self.object.pk),
                action_flag=CHANGE,
                change_message="Granted application ADMIN role via staff management.",
            )
        return response

    def get_queryset(self):
        return staff_scope(super().get_queryset().exclude(role=UserRole.PATIENT).filter(deleted_at__isnull=True), self.request.user)


class StaffToggleActiveView(RoleRequiredMixin, LoginRequiredMixin, View):
    """تفعيل/تعطيل عبر POST فقط؛ لا حذف فعلياً لأي حساب."""
    allowed_roles = [UserRole.ADMIN]

    def post(self, request, pk):
        member = get_object_or_404(staff_scope(User.objects.exclude(role=UserRole.PATIENT).filter(deleted_at__isnull=True), request.user), pk=pk)
        if member.pk == request.user.pk and member.is_active:
            messages.error(request, gettext("لا يمكنك تعطيل حسابك الحالي."))
        else:
            member.is_active = not member.is_active
            member.save(update_fields=["is_active"])
            messages.success(request, gettext("تم تفعيل الحساب.") if member.is_active else gettext("تم تعطيل الحساب."))
        return redirect("accounts:staff_list")


AVATAR_CONTENT_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


class ProfileView(LoginRequiredMixin, View):
    """الملف الشخصي: رفع/تغيير/إزالة الصورة الشخصية (اختيارية) للمستخدم نفسه فقط."""

    template_name = "accounts/profile.html"

    def get(self, request):
        return render(request, self.template_name, {"form": AvatarForm()})

    def post(self, request):
        form = AvatarForm(request.POST, request.FILES)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        user = request.user
        old_name = user.avatar.name if user.avatar else ""
        upload = form.cleaned_data.get("avatar")
        if upload:
            user.avatar.save(upload.name, upload, save=False)
            user.save(update_fields=["avatar"])
            messages.success(request, gettext("تم تحديث صورتك الشخصية."))
        else:
            user.avatar = ""
            user.save(update_fields=["avatar"])
            messages.success(request, gettext("تمت إزالة صورتك الشخصية."))
        if old_name and old_name != (user.avatar.name if user.avatar else ""):
            try:
                user.avatar.storage.delete(old_name)
            except OSError:
                pass
        return redirect("accounts:profile")


class AvatarView(LoginRequiredMixin, View):
    """يقدّم الصورة الشخصية للمسجَّلين فقط (لا مسار /media/ عام). المريض يرى صورته وحدها."""

    def get(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        if request.user.pk != target.pk and request.user.role == UserRole.PATIENT:
            raise Http404
        if not target.avatar:
            raise Http404
        try:
            handle = target.avatar.open("rb")
        except (OSError, ValueError):
            raise Http404
        ext = target.avatar.name[target.avatar.name.rfind("."):].lower()
        response = FileResponse(handle, content_type=AVATAR_CONTENT_TYPES.get(ext, "application/octet-stream"))
        response["Cache-Control"] = "private, max-age=3600"
        response["X-Content-Type-Options"] = "nosniff"
        return response
