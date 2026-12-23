"""شاشات إدارة كلمات المرور لمدير النظام (ADMIN فقط، على مستوى الخادم).

القائمة والتفاصيل للقراءة. كل إجراء يغيّر شيئاً هو POST فقط ويمر بالتسلسل:
صلاحية الدور ← صلاحية إدارة هذا الحساب ← منع إدارة النفس ← حدّ المحاولات
← تأكيد كلمة مرور المدير ← التنفيذ ← تسجيل الحدث. لا تُسجَّل كلمات المرور في أي مكان.
"""
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.generic import ListView, View

from core.choice_labels import translated_choices
from core.mixins import RoleRequiredMixin

from . import password_admin as services
from .forms import STAFF_ROLE_CHOICES, AdminReauthForm, AdminSetPasswordForm
from .models import PasswordAdminEvent, UserRole

Action = PasswordAdminEvent.Action
DETAIL_EVENTS_LIMIT = 15


class PasswordAdminAccessMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN]


class PasswordAdminListView(PasswordAdminAccessMixin, ListView):
    template_name = "accounts/password_admin_list.html"
    context_object_name = "members"
    paginate_by = 30

    def get_queryset(self):
        queryset = services.manageable_users(self.request.user).order_by(
            "role", "first_name", "last_name", "username"
        )
        params = self.request.GET
        query = params.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(username__icontains=query)
                | Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(email__icontains=query)
            )
        role = params.get("role", "")
        if role in {choice[0] for choice in STAFF_ROLE_CHOICES}:
            queryset = queryset.filter(role=role)
        status = params.get("status", "")
        if status == "active":
            queryset = queryset.filter(is_active=True)
        elif status == "inactive":
            queryset = queryset.filter(is_active=False)
        if params.get("forced") == "1":
            queryset = queryset.filter(must_change_password=True)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        context.update(
            {
                "role_choices": translated_choices(STAFF_ROLE_CHOICES),
                "f_q": self.request.GET.get("q", "").strip(),
                "f_role": self.request.GET.get("role", ""),
                "f_status": self.request.GET.get("status", ""),
                "f_forced": self.request.GET.get("forced") == "1",
                "querystring": params.urlencode(),
            }
        )
        return context


class _TargetMixin:
    """جلب الحساب المستهدف مع رفض (وتسجيل) ما لا يحق للمدير إدارته."""

    def get_target(self, request, pk):
        from .models import User

        target = User.objects.exclude(role=UserRole.PATIENT).filter(pk=pk).first()
        if target is None:
            raise Http404
        if not services.can_manage(request.user, target):
            services.record_event(request, Action.DENIED, target, "target not manageable by actor")
            raise PermissionDenied(gettext("لا تملك صلاحية إدارة كلمة مرور هذا الحساب."))
        return target

    def render_detail(self, request, target, status=200, **extra):
        events = PasswordAdminEvent.objects.filter(target=target)[:DETAIL_EVENTS_LIMIT]
        set_form = extra.pop("set_form", None)
        context = {
            "target": target,
            "is_self": target.pk == request.user.pk,
            "events": events,
            "set_form": set_form if set_form is not None else AdminSetPasswordForm(actor=request.user, target=target),
            "revealed_password": extra.pop("revealed_password", None),
        }
        context.update(extra)
        response = render(request, "accounts/password_admin_detail.html", context, status=status)
        response["Cache-Control"] = "no-store"
        return response


@method_decorator(never_cache, name="dispatch")
class PasswordAdminDetailView(PasswordAdminAccessMixin, _TargetMixin, View):
    def get(self, request, pk):
        return self.render_detail(request, self.get_target(request, pk))


@method_decorator(never_cache, name="dispatch")
@method_decorator(sensitive_post_parameters("admin_password", "new_password1", "new_password2"), name="dispatch")
class PasswordAdminActionView(PasswordAdminAccessMixin, _TargetMixin, View):
    """يُنشأ بـ as_view(action=...): set | generate | force_on | force_off | sessions."""

    action = None
    http_method_names = ["get", "head", "options", "post"]

    def get(self, request, pk):
        # بعد POST فيه أخطاء يبقى عنوان الصفحة رابط الإجراء؛ تبديل اللغة (أو التحديث) يفتحه بـ GET
        # فكان يعطي 405. نعيد المدير إلى صفحة التفاصيل دون تنفيذ أي إجراء (الصلاحيات تُفحص هناك وفي dispatch).
        return redirect("accounts:password_admin_detail", pk=pk)

    def post(self, request, pk):
        target = self.get_target(request, pk)
        detail_url = redirect("accounts:password_admin_detail", pk=target.pk)

        if target.pk == request.user.pk:
            services.record_event(request, Action.DENIED, target, f"self-target:{self.action}")
            messages.error(
                request,
                gettext("لا يمكنك تنفيذ هذا الإجراء على حسابك. استخدم صفحة تغيير كلمة المرور."),
            )
            return detail_url

        if services.is_rate_limited(request.user):
            services.record_event(request, Action.RATE_LIMITED, target, self.action or "")
            messages.error(
                request,
                gettext("تم تجاوز عدد المحاولات المسموح. انتظر 15 دقيقة ثم أعد المحاولة."),
            )
            return detail_url

        if self.action == "set":
            form = AdminSetPasswordForm(request.POST, actor=request.user, target=target)
        else:
            form = AdminReauthForm(request.POST, actor=request.user)

        if not form.is_valid():
            if form.reauth_failed:
                services.record_event(request, Action.REAUTH_FAILED, target, self.action or "")
                messages.error(request, gettext("كلمة مرور المدير غير صحيحة. لم يُنفَّذ أي إجراء."))
            if self.action == "set":
                return self.render_detail(request, target, status=200, set_form=form)
            if not form.reauth_failed:
                messages.error(request, gettext("أدخل كلمة مرور المدير لتأكيد الإجراء."))
            return detail_url

        handler = getattr(self, f"do_{self.action}", None)
        if handler is None:  # حماية: لا يُفترض الوصول إليها
            raise Http404
        with transaction.atomic():
            return handler(request, target, form) or detail_url

    # ---- الإجراءات -------------------------------------------------------
    def do_set(self, request, target, form):
        must_change = form.cleaned_data["must_change"]
        services.apply_password(target, form.cleaned_data["new_password1"], must_change)
        services.terminate_user_sessions(target)
        services.record_event(
            request, Action.SET_PASSWORD, target, f"must_change={'yes' if must_change else 'no'}"
        )
        messages.success(request, gettext("تم تعيين كلمة المرور وإنهاء جلسات المستخدم."))

    def do_generate(self, request, target, form):
        temporary = services.generate_temporary_password(target)
        services.apply_password(target, temporary, True)
        services.terminate_user_sessions(target)
        services.record_event(request, Action.GENERATE_PASSWORD, target, "must_change=yes")
        # تُعرض مرة واحدة في هذا الرد فقط ولا تُخزَّن في الجلسة ولا في الرابط.
        return self.render_detail(request, target, revealed_password=temporary)

    def do_force_on(self, request, target, form):
        target.must_change_password = True
        target.save(update_fields=["must_change_password"])
        services.record_event(request, Action.FORCE_CHANGE_ON, target)
        messages.success(request, gettext("سيُطلب من المستخدم تغيير كلمة المرور عند دخوله التالي."))

    def do_force_off(self, request, target, form):
        target.must_change_password = False
        target.save(update_fields=["must_change_password"])
        services.record_event(request, Action.FORCE_CHANGE_OFF, target)
        messages.success(request, gettext("أُلغي إلزام تغيير كلمة المرور."))

    def do_sessions(self, request, target, form):
        removed = services.terminate_user_sessions(target)
        services.record_event(request, Action.END_SESSIONS, target, f"sessions={removed}")
        messages.success(request, gettext("تم إنهاء جلسات المستخدم النشطة."))
