from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views import View

from accounts.models import ManagerAccess
from core import permissions as perms
from medical_records.models import AuditLog

from .forms import AssistantForm
from .models import HospitalMembership, MembershipRole

User = get_user_model()


class PrimaryManagerMixin(LoginRequiredMixin):
    """المدير الأساسي فقط (عضوية PRIMARY)، والمستشفى يُشتق من عضويته لا من أي مدخل. غير ذلك = 403 على الخادم."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        from core.branches import legacy_compat, owner_has_hospital_context

        if not legacy_compat() and owner_has_hospital_context(request) and request.user.is_active:
            # V5: مالك المنصة داخل المستشفى المختار فقط (المستشفى من الجلسة المتحقَّق منها لا من مدخلات الطلب).
            self.membership, self.hospital = None, request.hospital
            return super().dispatch(request, *args, **kwargs)
        membership = HospitalMembership.objects.filter(user=request.user, role=MembershipRole.PRIMARY).select_related("hospital").first()
        if membership is None or not request.user.is_active or request.user.is_superuser:
            raise PermissionDenied(_("هذه الصفحة للمدير الأساسي للمستشفى فقط."))
        self.membership, self.hospital = membership, membership.hospital
        return super().dispatch(request, *args, **kwargs)

    def assistant_or_404(self, pk):
        """المساعد يجب أن يكون ASSISTANT في المستشفى نفسه: لا الأساسي ولا مالك المنصة ولا مستخدم من مستشفى آخر."""
        return get_object_or_404(User, pk=pk, hospital_membership__hospital=self.hospital, hospital_membership__role=MembershipRole.ASSISTANT)


def _audit(request, user, action, details, hospital):
    AuditLog.objects.create(
        model_name="AssistantManager", object_id=str(user.pk), action=action, performed_by=request.user,
        branch=None, hospital=hospital, details=details[:1800],
    )


class AssistantListView(PrimaryManagerMixin, View):
    def get(self, request):
        rows = User.objects.filter(hospital_membership__hospital=self.hospital, hospital_membership__role=MembershipRole.ASSISTANT).order_by("username")
        from core.permissions import MANAGER_FEATURES

        labels = dict(MANAGER_FEATURES)
        rows = list(rows.prefetch_related("branches", "feature_access"))
        for u in rows:
            u.granted_names = [str(labels.get(a.feature, a.feature)) for a in u.feature_access.all() if a.allowed]
        return render(request, "tenancy/assistant_list.html", {"rows": rows, "hospital": self.hospital})


class AssistantSaveView(PrimaryManagerMixin, View):
    def _form(self, request, instance):
        return AssistantForm(request.POST or None, hospital=self.hospital, instance=instance)

    def get(self, request, pk=None):
        instance = self.assistant_or_404(pk) if pk else None
        return render(request, "tenancy/assistant_form.html", {"form": self._form(request, instance), "instance": instance})

    def post(self, request, pk=None):
        instance = self.assistant_or_404(pk) if pk else None
        form = self._form(request, instance)
        if not form.is_valid():
            return render(request, "tenancy/assistant_form.html", {"form": form, "instance": instance})
        data = form.cleaned_data
        branches = list(data["branches"])
        features = sorted(set(data["features"]) & set(perms.MANAGER_FEATURE_KEYS))
        try:
            with transaction.atomic():
                if instance is None:
                    user = User(username=data["username"], role="ADMIN", is_branch_manager=True)
                else:
                    user = instance
                before_branches = set(user.branches.values_list("name", flat=True)) if user.pk else set()
                before_features = set(user.feature_access.filter(allowed=True).values_list("feature", flat=True)) if user.pk else set()
                user.first_name, user.last_name, user.email = data["first_name"], data["last_name"], data["email"]
                if data["password1"]:
                    user.set_password(data["password1"])
                    user.must_change_password = True
                user.save()
                HospitalMembership.objects.update_or_create(user=user, defaults={"hospital": self.hospital, "role": MembershipRole.ASSISTANT})
                user.branches.set(branches)
                ManagerAccess.objects.filter(user=user).delete()
                ManagerAccess.objects.bulk_create([ManagerAccess(user=user, feature=key, allowed=True) for key in features])
                perms.clear_manager_cache(user.pk)
                after_branches = {b.name for b in branches}
                _audit(
                    request, user, AuditLog.Action.CREATE if instance is None else AuditLog.Action.UPDATE,
                    f"فروع: +{','.join(sorted(after_branches - before_branches)) or '0'} -{','.join(sorted(before_branches - after_branches)) or '0'}"
                    f" | صلاحيات: +{','.join(sorted(set(features) - before_features)) or '0'} -{','.join(sorted(before_features - set(features))) or '0'}"
                    + (" | تغيير كلمة المرور" if data["password1"] else ""),
                    self.hospital,
                )
        except ValidationError as error:
            form.add_error(None, "; ".join(error.messages))
            return render(request, "tenancy/assistant_form.html", {"form": form, "instance": instance})
        messages.success(request, _("تم حفظ المدير المساعد."))
        return redirect("tenancy:assistant_list")


class AssistantToggleView(PrimaryManagerMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        user = self.assistant_or_404(pk)
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
        _audit(request, user, AuditLog.Action.UPDATE, "تفعيل الحساب" if user.is_active else "تعطيل الحساب", self.hospital)
        messages.success(request, _("تم تفعيل الحساب.") if user.is_active else _("تم تعطيل الحساب."))
        return redirect("tenancy:assistant_list")
