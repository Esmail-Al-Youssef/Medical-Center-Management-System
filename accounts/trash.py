"""سلة محذوفات المستخدمين (حذف ناعم).

القواعد:
- «نقل للسلة» = تعطيل الحساب + ختم deleted_at/deleted_by؛ لا حذف فعلياً ولا فقدان لأي سجل مرتبط.
- مدير الفرع يحذف/يستعيد موظفي فرعه فقط (نفس staff_scope)، ولا يصل لسلة فرع آخر.
- مالك المنصة يرى سلة كل المستشفيات (كما يرى قائمة المستخدمين)، وهو الوحيد الذي يحذف نهائياً،
  ولا يتم ذلك إلا لحساب بلا أي سجلات مرتبطة؛ وإلا يبقى مؤرشفاً في السلة.
- لا يُنقل للسلة: الحساب نفسه، المالك/superuser، مدراء النظام/المستشفى (دور ADMIN).
"""
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError, RestrictedError
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.translation import gettext
from django.views.generic import ListView, View

from core.audit import audit
from core.mixins import RoleRequiredMixin

from .models import User, UserRole


def _hospital_of(member):
    membership = getattr(member, "hospital_membership", None)
    return getattr(membership, "hospital", None)


def base_queryset(request, *, trashed):
    """الحسابات الظاهرة للفاعل: داخل نطاقه، وفي السلة أو خارجها."""
    from .views import staff_scope

    qs = User.objects.exclude(role=UserRole.PATIENT)
    qs = qs.filter(deleted_at__isnull=not trashed)
    qs = staff_scope(qs, request.user)
    # مالك المنصة: كل المستشفيات (مثل قائمة المستخدمين التي يراها)؛ مدير الفرع محصور بفروعه عبر staff_scope.
    return qs


def delete_block_reason(actor, member):
    """سبب منع نقل الحساب للسلة، أو None إن كان مسموحاً."""
    if member.pk == actor.pk:
        return gettext("لا يمكنك حذف حسابك الحالي.")
    if member.is_superuser or member.is_staff:
        return gettext("لا يمكن حذف حساب مالك المنصة.")
    if member.role == UserRole.ADMIN or member.is_branch_manager:
        return gettext("لا يمكن حذف حساب مدير. غيّر دوره أولاً أو تواصل مع مالك المنصة.")
    return None


class _TrashBase(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN]


class StaffTrashListView(_TrashBase, ListView):
    template_name = "accounts/staff_trash.html"
    context_object_name = "trashed"
    paginate_by = 30

    def get_queryset(self):
        return base_queryset(self.request, trashed=True).select_related("deleted_by").order_by("-deleted_at")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["can_purge"] = bool(self.request.user.is_superuser)
        return ctx


class StaffDeleteView(_TrashBase, View):
    """نقل حساب للسلة (POST فقط)."""

    def post(self, request, pk):
        member = get_object_or_404(base_queryset(request, trashed=False), pk=pk)
        reason = delete_block_reason(request.user, member)
        if reason:
            messages.error(request, reason)
            audit(request, model_name="User", object_id=member.pk, action="DELETE", outcome="DENIED",
                  details="trash blocked", hospital=_hospital_of(member))
            return redirect("accounts:staff_list")
        with transaction.atomic():
            member.is_active = False
            member.deleted_at = timezone.now()
            member.deleted_by = request.user
            member.save(update_fields=["is_active", "deleted_at", "deleted_by"])
        audit(request, model_name="User", object_id=member.pk, action="DELETE", details="moved to trash",
              hospital=_hospital_of(member))
        messages.success(request, gettext("تم نقل الحساب إلى سلة المحذوفات."))
        return redirect("accounts:staff_list")


class StaffRestoreView(_TrashBase, View):
    def post(self, request, pk):
        member = get_object_or_404(base_queryset(request, trashed=True), pk=pk)
        with transaction.atomic():
            member.deleted_at = None
            member.deleted_by = None
            member.is_active = True
            member.save(update_fields=["is_active", "deleted_at", "deleted_by"])
        audit(request, model_name="User", object_id=member.pk, action="UPDATE", details="restored from trash",
              hospital=_hospital_of(member))
        messages.success(request, gettext("تمت استعادة الحساب وتفعيله."))
        return redirect("accounts:staff_trash")


class StaffPurgeView(_TrashBase, View):
    """حذف نهائي: لمالك المنصة فقط، ولحساب بلا أي سجلات مرتبطة."""

    def post(self, request, pk):
        if not request.user.is_superuser:
            audit(request, model_name="User", object_id=pk, action="DELETE", outcome="DENIED", details="purge not owner")
            messages.error(request, gettext("الحذف النهائي لمالك المنصة فقط."))
            return redirect("accounts:staff_trash")
        member = get_object_or_404(base_queryset(request, trashed=True), pk=pk)
        hospital = _hospital_of(member)
        if delete_block_reason(request.user, member):
            messages.error(request, delete_block_reason(request.user, member))
            return redirect("accounts:staff_trash")
        if member.audit_logs.exists():
            messages.warning(request, gettext("للحساب سجلات مرتبطة، لذلك يبقى مؤرشفاً في السلة ولا يُحذف نهائياً."))
            return redirect("accounts:staff_trash")
        object_id = member.pk
        try:
            with transaction.atomic():
                member.delete()
        except (ProtectedError, RestrictedError, IntegrityError):
            messages.warning(request, gettext("للحساب سجلات مرتبطة، لذلك يبقى مؤرشفاً في السلة ولا يُحذف نهائياً."))
            return redirect("accounts:staff_trash")
        audit(request, model_name="User", object_id=object_id, action="DELETE", details="purged from trash",
              hospital=hospital)
        messages.success(request, gettext("تم حذف الحساب نهائياً."))
        return redirect("accounts:staff_trash")
