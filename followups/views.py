"""
عروض تطبيق followups.

وفق مصفوفة الصلاحيات (docs/ARCHITECTURE.md): الإدارة الكاملة
(جدولة وتسجيل نتيجة) متاحة لـADMIN وFollow-up Staff، الطبيب يرى فقط
متابعات مرضاه (عبر OwnedRecordMixin)، وموظف الاستقبال يجدول فقط.
"""
from django.utils.translation import gettext_lazy as _, gettext
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.db import transaction
from django.contrib.messages.views import SuccessMessageMixin
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.views.generic import CreateView, ListView, UpdateView

from accounts.models import UserRole
from core.mixins import OwnedRecordMixin, RoleRequiredMixin
from patients.models import Patient

from .forms import FollowUpOutcomeForm, FollowUpScheduleForm
from .models import FollowUp
from medical_records.models import AuditLog
from notifications.models import NotificationType
from notifications.services import create_notification


class FollowUpListView(OwnedRecordMixin, LoginRequiredMixin, ListView):
    """
    يدعم ?overdue=1 لعرض المتابعات المتأخرة فقط (باستخدام نفس منطق
    FollowUp.is_overdue، الدورة 60، لكن كفلترة QuerySet مباشرة —
    نفس الازدواجية الموثَّقة في followups/admin.py، الدورة 61، وليست
    تكراراً عرضياً).
    """

    model = FollowUp
    template_name = "followups/followup_list.html"
    context_object_name = "followups"
    paginate_by = 25

    def _filter_queryset_for_user(self, queryset, user):
        role = getattr(user, "role", None)
        if role in [UserRole.ADMIN, UserRole.FOLLOWUP_STAFF, UserRole.RECEPTIONIST]:
            from core.branches import scope_current

            result = scope_current(queryset)
        elif role == UserRole.DOCTOR and hasattr(user, "doctor_profile"):
            result = queryset.filter(visit__doctor=user.doctor_profile)
        else:
            return queryset.none()

        if self.request.GET.get("overdue") == "1":
            from django.utils import timezone

            from .models import FollowUpStatus

            result = result.filter(status=FollowUpStatus.PENDING, scheduled_date__lt=timezone.now().date())
        return result


class FollowUpStaffMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN, UserRole.FOLLOWUP_STAFF, UserRole.RECEPTIONIST]


class FollowUpCreateView(FollowUpStaffMixin, SuccessMessageMixin, CreateView):
    model = FollowUp
    form_class = FollowUpScheduleForm
    template_name = "followups/followup_schedule_form.html"
    success_message = _("تم جدولة المتابعة بنجاح.")
    success_url = reverse_lazy("followups:followup_list")

    def dispatch(self, request, *args, **kwargs):
        from core.branches import scope_patients_current

        self.patient = get_object_or_404(scope_patients_current(Patient.objects.all()), pk=kwargs["patient_pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["patient"] = self.patient
        return kwargs

    @transaction.atomic
    def form_valid(self, form):
        form.instance.patient = self.patient
        form.instance.created_by = self.request.user
        visit = form.cleaned_data.get("visit")
        if visit and visit.patient_id != self.patient.pk:
            form.add_error("visit", gettext("الزيارة المحددة لا تخص هذا المريض."))
            return self.form_invalid(form)
        response = super().form_valid(form)
        AuditLog.objects.create(
            model_name="FollowUp", object_id=str(self.object.pk),
            action=AuditLog.Action.CREATE, performed_by=self.request.user,
            details=gettext("تمت جدولة متابعة للمريض."),
        )
        doctor_user = getattr(getattr(self.object.visit, "doctor", None), "user", None) if self.object.visit_id else None
        if doctor_user:
            create_notification(
                user=doctor_user, notification_type=NotificationType.FOLLOWUP,
                message=gettext("تمت جدولة متابعة للمريض %(patient_name)s بتاريخ %(scheduled_date)s.") % {"patient_name": self.patient.full_name, "scheduled_date": self.object.scheduled_date},
                related_object=self.object,
            )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["patient"] = self.patient
        return context


class FollowUpOutcomeUpdateView(FollowUpStaffMixin, SuccessMessageMixin, UpdateView):
    """
    تسجيل نتيجة متابعة موجودة. ليست RoleRequiredMixin منفصلة عن
    FollowUpStaffMixin هنا لأن الدور المخوَّل لتسجيل النتيجة هو نفسه
    المخوَّل للجدولة في مصفوفة الصلاحيات (موظف المتابعة والمدير)،
    عدا موظف الاستقبال الذي يُجدوِل فقط ولا يُسجِّل نتائج طبية —
    لذلك allowed_roles مُعاد تعريفها هنا تحديداً بدون RECEPTIONIST.
    """

    allowed_roles = [UserRole.ADMIN, UserRole.FOLLOWUP_STAFF]

    model = FollowUp
    form_class = FollowUpOutcomeForm
    template_name = "followups/followup_outcome_form.html"
    success_message = _("تم تسجيل نتيجة المتابعة.")
    success_url = reverse_lazy("followups:followup_list")

    def get_queryset(self):
        from core.branches import scope_current

        return scope_current(super().get_queryset())

    @transaction.atomic
    def form_valid(self, form):
        response = super().form_valid(form)
        AuditLog.objects.create(
            model_name="FollowUp", object_id=str(self.object.pk),
            action=AuditLog.Action.UPDATE, performed_by=self.request.user,
            details=gettext("تم تحديث نتيجة المتابعة إلى: %(status)s.") % {"status": self.object.get_status_display()},
        )
        doctor_user = getattr(getattr(self.object.visit, "doctor", None), "user", None) if self.object.visit_id else None
        if doctor_user:
            create_notification(
                user=doctor_user, notification_type=NotificationType.FOLLOWUP,
                message=gettext("تم تسجيل نتيجة متابعة للمريض %(patient_name)s بتاريخ %(scheduled_date)s.") % {"patient_name": self.object.patient.full_name, "scheduled_date": self.object.scheduled_date},
                related_object=self.object,
            )
        return response


@login_required
def patient_journey(request, patient_pk):
    """ملخص رحلة المريض من سجلات المتابعة وطلبات المختبر الفعلية."""
    role = getattr(request.user, "role", None)
    if role not in (UserRole.ADMIN, UserRole.FOLLOWUP_STAFF, UserRole.DOCTOR):
        raise PermissionDenied(gettext("لا تملك صلاحية عرض رحلة هذا المريض."))

    from core.branches import scope_patients_current

    patient = get_object_or_404(Patient.objects.all() if role == UserRole.DOCTOR else scope_patients_current(Patient.objects.all()), pk=patient_pk)
    followups = FollowUp.objects.filter(patient=patient).select_related(
        "visit", "visit__doctor", "created_by"
    ).order_by("-scheduled_date", "-created_at")

    lab_orders = None
    if role == UserRole.DOCTOR:
        doctor = getattr(request.user, "doctor_profile", None)
        if not doctor:
            raise PermissionDenied(gettext("حساب الطبيب غير مرتبط بملف طبيب."))
        if not followups.filter(visit__doctor=doctor).exists():
            raise PermissionDenied(gettext("لا تملك صلاحية عرض متابعة هذا المريض."))
        followups = followups.filter(visit__doctor=doctor)
        from laboratory.models import LabOrder
        lab_orders = LabOrder.objects.filter(
            patient=patient, ordered_by=doctor
        ).prefetch_related("items__test").order_by("-created_at")[:8]
    elif role == UserRole.ADMIN:
        from laboratory.models import LabOrder
        lab_orders = LabOrder.objects.filter(
            patient=patient
        ).prefetch_related("items__test").order_by("-created_at")[:8]

    latest_note = followups.exclude(outcome="", adherence_note="").first()
    return render(request, "followups/patient_journey.html", {
        "patient": patient,
        "followups": followups[:30],
        "latest_note": latest_note,
        "lab_orders": lab_orders,
    })
