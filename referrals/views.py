"""
عروض تطبيق referrals.

كل عرض يغيّر حالة تحويل يستدعي state_machine.transition() فعلياً
(الدورة 52) — لا يوجد أي مكان هنا يُعيِّن referral.status مباشرة.
PermissionDenied وReferralTransitionError من state_machine تُعرَّف
كأخطاء واضحة تُعرض للمستخدم بدل فشل صامت.
"""
from django.utils.translation import gettext
from django.contrib import messages
from django.db import transaction
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import CreateView, DetailView, FormView, ListView

from accounts.models import UserRole
from patients.models import Patient

from appointments.models import Appointment
from medical_records.models import AuditLog

from .forms import (
    ReferralAppointmentForm,
    ReferralCreateForm,
    ReferralDeclineForm,
    ReferralNeedsInfoForm,
    ReferralReturnReportForm,
)
from .models import Referral, ReferralStatus
from .state_machine import transition




def referral_queryset_for_user(user):
    """نطاق موحد للتحويلات: المدير/الاستقبال تشغيلياً، والطبيب طرف التحويل فقط."""
    queryset = Referral.objects.select_related("patient", "referring_doctor__user", "target_doctor__user")
    role = getattr(user, "role", None)
    if role in [UserRole.ADMIN, UserRole.RECEPTIONIST]:
        from core.branches import scope_current

        return scope_current(queryset)
    if role == UserRole.DOCTOR:
        doctor = getattr(user, "doctor_profile", None)
        if doctor is not None:
            from django.db.models import Q
            return queryset.filter(Q(referring_doctor=doctor) | Q(target_doctor=doctor))
    return queryset.none()


class ReferralAccessMixin:
    """يمنع الوصول المباشر إلى تحويل لا يكون المستخدم طرفاً فيه."""
    def get_queryset(self):
        return referral_queryset_for_user(self.request.user)


class ReferralListView(ReferralAccessMixin, LoginRequiredMixin, ListView):
    model = Referral
    template_name = "referrals/referral_list.html"
    context_object_name = "referrals"
    paginate_by = 25

class ReferralDetailView(ReferralAccessMixin, LoginRequiredMixin, DetailView):
    model = Referral
    template_name = "referrals/referral_detail.html"
    context_object_name = "referral"


class ReferralCreateView(LoginRequiredMixin, CreateView):
    """
    إنشاء تحويل جديد بحالة DRAFT (القيمة الافتراضية). محصور ضمنياً
    بالطبيب فقط عبر dispatch() — وليس عبر Mixin عام، لأن الطبيب
    المحوِّل يُحدَّد من doctor_profile الخاص بالمستخدم نفسه مباشرة،
    وهذا التحقق مرتبط بالبيانات (وجود doctor_profile) وليس فقط بالدور.
    """

    model = Referral
    form_class = ReferralCreateForm
    template_name = "referrals/referral_form.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if getattr(request.user, "role", None) != UserRole.DOCTOR or not hasattr(request.user, "doctor_profile"):
            raise PermissionDenied(gettext("يجب أن تكون مسجَّل دخولك كطبيب لإنشاء تحويل."))
        doctor = request.user.doctor_profile
        # لا يكفي التحقق من دور الطبيب: يجب أن تكون له علاقة علاجية
        # مثبتة بالمريض، وإلا أمكن استغلال patient_pk للوصول إلى سجل
        # مريض آخر وإنشاء تحويل باسمه (IDOR على مستوى سير العمل).
        from django.db.models import Q
        accessible_patients = Patient.objects.filter(
            Q(appointments__doctor=doctor) | Q(visits__doctor=doctor)
        ).distinct()
        self.patient = get_object_or_404(accessible_patients, pk=kwargs["patient_pk"])
        self.extra_context = {**(self.extra_context or {}), "patient": self.patient}
        return super().dispatch(request, *args, **kwargs)

    @transaction.atomic
    def form_valid(self, form):
        form.instance.patient = self.patient
        form.instance.referring_doctor = self.request.user.doctor_profile
        response = super().form_valid(form)
        AuditLog.objects.create(
            model_name="Referral", object_id=str(self.object.pk),
            action=AuditLog.Action.CREATE, performed_by=self.request.user,
            details=gettext("إنشاء تحويل طبي جديد بحالة مسوَّدة."),
        )
        messages.success(self.request, gettext("تم إنشاء التحويل كمسوَّدة. يمكنك إرساله الآن."))
        return response

    def get_success_url(self):
        return reverse("referrals:referral_detail", kwargs={"pk": self.object.pk})


def _handle_transition(request, pk, to_status, note=""):
    """
    دالة مساعدة مشتركة لكل الانتقالات البسيطة (بلا بيانات إضافية
    مثل سبب رفض) — تجنُّباً لتكرار نفس نمط try/except في كل View.
    """
    referral = get_object_or_404(referral_queryset_for_user(request.user), pk=pk)
    try:
        transition(referral=referral, to_status=to_status, user=request.user, note=note)
        messages.success(request, gettext("تم تحديث حالة التحويل بنجاح."))
    except (ValidationError, PermissionDenied) as exc:
        messages.error(request, str(exc))
    return redirect("referrals:referral_detail", pk=pk)


class ReferralSendView(ReferralAccessMixin, LoginRequiredMixin, DetailView):
    """DRAFT → SENT. عرض GET بسيط يعرض تأكيداً، وPOST ينفّذ الانتقال فعلياً."""

    model = Referral
    template_name = "referrals/referral_send_confirm.html"
    context_object_name = "referral"

    def post(self, request, *args, **kwargs):
        return _handle_transition(request, kwargs["pk"], ReferralStatus.SENT)


class ReferralAcceptView(ReferralAccessMixin, LoginRequiredMixin, DetailView):
    """SENT → ACCEPTED."""

    model = Referral

    def post(self, request, *args, **kwargs):
        return _handle_transition(request, kwargs["pk"], ReferralStatus.ACCEPTED)


class ReferralDeclineView(ReferralAccessMixin, LoginRequiredMixin, FormView):
    """SENT → DECLINED، يتطلب decline_reason فعلياً (الفورم المخصص، الدورة 54)."""

    form_class = ReferralDeclineForm
    template_name = "referrals/referral_decline_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.referral = get_object_or_404(referral_queryset_for_user(request.user), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            transition(referral=self.referral, to_status=ReferralStatus.DECLINED, user=self.request.user,
                       updates={"decline_reason": form.cleaned_data["decline_reason"]})
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, gettext("تم رفض التحويل وتسجيل السبب."))
        return redirect("referrals:referral_detail", pk=self.referral.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["referral"] = self.referral
        return context


class ReferralNeedsInfoView(ReferralAccessMixin, LoginRequiredMixin, FormView):
    """SENT → NEEDS_INFORMATION."""

    form_class = ReferralNeedsInfoForm
    template_name = "referrals/referral_needs_info_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.referral = get_object_or_404(referral_queryset_for_user(request.user), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            transition(
                referral=self.referral, to_status=ReferralStatus.NEEDS_INFORMATION, user=self.request.user,
                updates={"additional_info_request": form.cleaned_data["additional_info_request"]}
            )
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        return redirect("referrals:referral_detail", pk=self.referral.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["referral"] = self.referral
        return context


class ReferralResendView(ReferralAccessMixin, LoginRequiredMixin, DetailView):
    """NEEDS_INFORMATION → SENT (بعد استكمال الطبيب المحوِّل للمعلومات)."""

    model = Referral

    def post(self, request, *args, **kwargs):
        return _handle_transition(request, kwargs["pk"], ReferralStatus.SENT)


class ReferralScheduleView(ReferralAccessMixin, LoginRequiredMixin, FormView):
    """ينشئ موعداً فعلياً ثم ينقل التحويل إلى SCHEDULED ضمن معاملة واحدة."""

    form_class = ReferralAppointmentForm
    template_name = "referrals/referral_schedule_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.referral = get_object_or_404(referral_queryset_for_user(request.user), pk=kwargs["pk"])
        if self.referral.status != ReferralStatus.ACCEPTED:
            raise PermissionDenied(gettext("لا يمكن جدولة موعد إلا لتحويل مقبول."))
        if self.referral.target_doctor_id is None:
            raise PermissionDenied(gettext("يجب إسناد التحويل إلى طبيب قبل جدولة الموعد."))
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["doctor"] = self.referral.target_doctor
        return kwargs

    def get_initial(self):
        initial = super().get_initial()
        first_clinic = self.referral.target_doctor.clinics.filter(is_active=True).order_by("name").first()
        if first_clinic:
            initial["clinic"] = first_clinic.pk
        return initial

    @transaction.atomic
    def form_valid(self, form):
        role = getattr(self.request.user, "role", None)
        is_assigned_doctor = (
            role == UserRole.DOCTOR
            and getattr(getattr(self.request.user, "doctor_profile", None), "pk", None)
            == self.referral.target_doctor_id
        )
        if not (is_assigned_doctor or role in [UserRole.ADMIN, UserRole.RECEPTIONIST]):
            form.add_error(None, gettext("لا تملك صلاحية جدولة هذا التحويل."))
            return self.form_invalid(form)

        appointment = form.save(commit=False)
        appointment.patient = self.referral.patient
        appointment.doctor = self.referral.target_doctor
        appointment.specialty = self.referral.target_specialty
        appointment.created_by = self.request.user
        appointment.full_clean()
        try:
            # Savepoint داخلي: إذا فشل انتقال التحويل لأي سبب، يُلغى
            # إنشاء الموعد أيضاً ولا يبقى موعد يتيم غير مرتبط بتحويل.
            with transaction.atomic():
                appointment.save()
                transition(
                    referral=self.referral,
                    to_status=ReferralStatus.SCHEDULED,
                    user=self.request.user,
                    updates={"resulting_appointment": appointment},
                    note=gettext("تم إنشاء الموعد رقم %(appointment_id)s من التحويل.") % {"appointment_id": appointment.pk},
                )
                AuditLog.objects.create(
                    model_name="Appointment", object_id=str(appointment.pk),
                    action=AuditLog.Action.CREATE, performed_by=self.request.user,
                    details=gettext("تم إنشاء الموعد من التحويل رقم %(referral_id)s.") % {"referral_id": self.referral.pk},
                )
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, gettext("تم إنشاء الموعد وربطه بالتحويل بنجاح."))
        return redirect("referrals:referral_detail", pk=self.referral.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["referral"] = self.referral
        return context


class ReferralStartView(ReferralAccessMixin, LoginRequiredMixin, DetailView):
    """SCHEDULED → IN_PROGRESS."""

    model = Referral

    def post(self, request, *args, **kwargs):
        return _handle_transition(request, kwargs["pk"], ReferralStatus.IN_PROGRESS)


class ReferralCompleteView(ReferralAccessMixin, LoginRequiredMixin, FormView):
    """IN_PROGRESS → COMPLETED، مع تقرير العودة للطبيب المحوِّل."""

    form_class = ReferralReturnReportForm
    template_name = "referrals/referral_complete_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.referral = get_object_or_404(referral_queryset_for_user(request.user), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            transition(referral=self.referral, to_status=ReferralStatus.COMPLETED, user=self.request.user,
                       updates={"return_report": form.cleaned_data["return_report"]})
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        return redirect("referrals:referral_detail", pk=self.referral.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["referral"] = self.referral
        return context


class ReferralCloseView(ReferralAccessMixin, LoginRequiredMixin, DetailView):
    """COMPLETED → CLOSED."""

    model = Referral

    def post(self, request, *args, **kwargs):
        return _handle_transition(request, kwargs["pk"], ReferralStatus.CLOSED)


class ReferralCancelView(ReferralAccessMixin, LoginRequiredMixin, DetailView):
    """أي حالة مسموحة → CANCELLED (الطبيب المحوِّل أو ADMIN فقط، وفق TRANSITION_PERMISSIONS)."""

    model = Referral

    def post(self, request, *args, **kwargs):
        return _handle_transition(request, kwargs["pk"], ReferralStatus.CANCELLED)
