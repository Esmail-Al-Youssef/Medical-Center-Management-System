"""
عروض تطبيق medical_records.

أول استخدام فعلي لـAuditLog (الدورة 44) هنا: كل إنشاء زيارة يُسجَّل
تلقائياً كسجل تدقيق، تطبيقاً فعلياً للمتطلب — وليس فقط تعريف نموذج
لا يُستخدَم من أي مكان.
"""
from django.utils.translation import gettext_lazy as _, gettext
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, ListView

from accounts.models import UserRole
from core.mixins import OwnedRecordMixin, RoleRequiredMixin
from patients.models import Patient
from appointments.models import Appointment

from .forms import VisitForm
from .models import AuditLog, Visit, VitalSigns
from .vital_forms import VitalSignsForm


class DoctorOnlyMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.DOCTOR, UserRole.ADMIN]


class PatientVisitListView(OwnedRecordMixin, LoginRequiredMixin, ListView):
    """
    يعرض زيارات مريض محدَّد (عبر patient_pk في الرابط). الطبيب يرى
    فقط الزيارات التي سجَّلها هو بنفسه لهذا المريض (نطاق ضيق ومتعمد:
    "تحديد نطاق السجلات التي يمكن للطبيب الاطلاع عليها" من
    docs/ARCHITECTURE.md)، بينما ADMIN يرى كل الزيارات.
    """

    model = Visit
    template_name = "medical_records/visit_list.html"
    context_object_name = "visits"

    def _filter_queryset_for_user(self, queryset, user):
        queryset = queryset.filter(patient_id=self.kwargs["patient_pk"])
        role = getattr(user, "role", None)
        if role == UserRole.ADMIN:
            from core.branches import scope_patients_current

            return queryset.filter(patient__in=scope_patients_current(Patient.objects.all()))
        if role == UserRole.DOCTOR:
            return queryset.filter(doctor__user=user)
        return queryset.none()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from core.branches import scope_patients_current

        patient_queryset = scope_patients_current(Patient.objects.all())
        if getattr(self.request.user, "role", None) == UserRole.DOCTOR:
            doctor = getattr(self.request.user, "doctor_profile", None)
            if doctor is None:
                patient_queryset = patient_queryset.none()
            else:
                from django.db.models import Q
                patient_queryset = patient_queryset.filter(
                    Q(appointments__doctor=doctor) | Q(visits__doctor=doctor)
                ).distinct()
        context["patient"] = get_object_or_404(patient_queryset, pk=self.kwargs["patient_pk"])
        return context


class VisitDetailView(LoginRequiredMixin, DetailView):
    """
    عرض تفاصيل زيارة واحدة. يسجِّل عملية VIEW في AuditLog فعلياً عند
    كل وصول — قد يبدو هذا مكلفاً (سجل لكل عرض)، لكنه قرار متعمد وفق
    حساسية السجلات الطبية؛ يمكن تقليله لاحقاً (مثلاً تسجيل أول عرض
    فقط في الجلسة) إذا أثبتت التجربة العملية أنه مفرط، لكن هذا قرار
    أداء يُتَّخذ لاحقاً بقرار موثَّق، وليس افتراضاً مبدئياً.
    """

    model = Visit
    template_name = "medical_records/visit_detail.html"
    context_object_name = "visit"

    def get_queryset(self):
        queryset = super().get_queryset().select_related("patient", "doctor__user")
        role = getattr(self.request.user, "role", None)
        if role == UserRole.ADMIN:
            from core.branches import scope_patients_current

            return queryset.filter(patient__in=scope_patients_current(Patient.objects.all()))
        if role == UserRole.DOCTOR:
            doctor = getattr(self.request.user, "doctor_profile", None)
            return queryset.filter(doctor=doctor) if doctor else queryset.none()
        return queryset.none()

    def get(self, request, *args, **kwargs):
        response = super().get(request, *args, **kwargs)
        AuditLog.objects.create(
            model_name="Visit",
            object_id=str(self.object.pk),
            action=AuditLog.Action.VIEW,
            performed_by=request.user,
        )
        return response


class VisitCreateView(DoctorOnlyMixin, SuccessMessageMixin, CreateView):
    """
    ملاحظة تصحيح: DoctorOnlyMixin يسمح بدور ADMIN أيضاً (مفيد في
    Views أخرى)، لكن form_valid() هنا يفترض وجود
    request.user.doctor_profile فعلياً — وADMIN عادة لا يملك هذا
    الملف (لأنه ليس طبيباً). لذلك نضيّق allowed_roles هنا تحديداً
    إلى DOCTOR فقط (تجاوزاً للقيمة الموروثة من DoctorOnlyMixin)، لأن
    تسجيل نتائج سريرية فعلية يجب أن يقوم به طبيب حقيقي، وليس مديراً
    إدارياً حتى لو كانت صلاحياته عامة.
    """

    allowed_roles = [UserRole.DOCTOR]
    owner_bypass = False  # يتطلب كاتباً سريرياً حقيقياً: المالك لا يؤلّف نتائج سريرية باسم طبيب/ممرض

    model = Visit
    form_class = VisitForm
    template_name = "medical_records/visit_form.html"
    success_message = _("تم تسجيل الزيارة بنجاح.")

    def dispatch(self, request, *args, **kwargs):
        # نفّذ فحص الدور أولاً حتى يحصل غير الطبيب على 403، وغير المسجل
        # على تحويل تسجيل الدخول، قبل أي استعلام عن سجل المريض.
        if not request.user.is_authenticated or getattr(request.user, "role", None) != UserRole.DOCTOR:
            return super().dispatch(request, *args, **kwargs)
        doctor = getattr(request.user, "doctor_profile", None)
        if doctor is None:
            self.patient = get_object_or_404(Patient.objects.none(), pk=kwargs["patient_pk"])
        else:
            from django.db.models import Q
            accessible_patients = Patient.objects.filter(
                Q(appointments__doctor=doctor) | Q(visits__doctor=doctor)
            ).distinct()
            self.patient = get_object_or_404(accessible_patients, pk=kwargs["patient_pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        form.instance.patient = self.patient
        # الطبيب المسجِّل هو doctor_profile الخاص بالمستخدم الحالي —
        # وليس حقلاً يُختار من الفورم، تطبيقاً للقرار الأمني الموثَّق
        # في medical_records/forms.py (الدورة 46).
        form.instance.doctor = self.request.user.doctor_profile
        appointment_id = self.request.GET.get("appointment") or self.request.POST.get("appointment")
        if appointment_id:
            appointment = get_object_or_404(
                Appointment.objects.filter(doctor=form.instance.doctor, patient=self.patient, status__in=["SCHEDULED", "CONFIRMED"]),
                pk=appointment_id,
            )
            if hasattr(appointment, "visit"):
                form.add_error(None, gettext("تم إنشاء زيارة لهذا الموعد مسبقاً."))
                return self.form_invalid(form)
            form.instance.appointment = appointment
        # إنشاء الزيارة وربطها بالتحويل وسجل التدقيق عملية واحدة؛ لا نترك
        # زيارة محفوظة دون تحديث resulting_visit إذا فشل الربط.
        with transaction.atomic():
            response = super().form_valid(form)
            AuditLog.objects.create(
                model_name="Visit",
                object_id=str(self.object.pk),
                action=AuditLog.Action.CREATE,
                performed_by=self.request.user,
                details=gettext("تسجيل زيارة طبية جديدة."),
            )
            if self.object.appointment_id:
                from referrals.models import Referral
                referral = Referral.objects.select_for_update().filter(
                    resulting_appointment_id=self.object.appointment_id,
                    patient_id=self.object.patient_id,
                    target_doctor_id=self.object.doctor_id,
                ).first()
                if referral and referral.resulting_visit_id is None:
                    referral.resulting_visit = self.object
                    referral.save(update_fields=["resulting_visit", "updated_at"])
                    AuditLog.objects.create(
                        model_name="Referral", object_id=str(referral.pk),
                        action=AuditLog.Action.UPDATE, performed_by=self.request.user,
                        details=gettext("ربط الزيارة الناتجة #%(visit_id)s بالتحويل.") % {"visit_id": self.object.pk},
                    )
        return response

    def get_success_url(self):
        return reverse_lazy("medical_records:visit_detail", kwargs={"pk": self.object.pk})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["patient"] = self.patient
        return context


class NurseVitalSignsCreateView(RoleRequiredMixin, LoginRequiredMixin, SuccessMessageMixin, CreateView):
    """يسمح للممرض بتسجيل قياسات زيارة ضمن عياداته فقط."""
    model = VitalSigns
    form_class = VitalSignsForm
    template_name = "medical_records/vital_signs_form.html"
    allowed_roles = [UserRole.NURSE]
    owner_bypass = False  # يتطلب كاتباً سريرياً حقيقياً: المالك لا يؤلّف نتائج سريرية باسم طبيب/ممرض
    success_message = _("تم حفظ العلامات الحيوية وتوثيق اسم الممرض ووقت التسجيل.")

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated or getattr(request.user, "role", None) != UserRole.NURSE:
            return super().dispatch(request, *args, **kwargs)
        nurse = getattr(request.user, "nurse_profile", None)
        visits = Visit.objects.select_related("patient", "appointment__clinic")
        if nurse is None:
            visits = visits.none()
        else:
            visits = visits.filter(appointment__clinic__in=nurse.clinics.all())
        self.visit = get_object_or_404(visits, pk=kwargs["visit_pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        form.instance.visit = self.visit
        form.instance.recorded_by = self.request.user
        response = super().form_valid(form)
        AuditLog.objects.create(
            model_name="VitalSigns", object_id=str(self.object.pk),
            action=AuditLog.Action.CREATE, performed_by=self.request.user,
            details=gettext("تسجيل قياسات العلامات الحيوية للزيارة."),
        )
        return response

    def get_success_url(self):
        return reverse_lazy("dashboard:home")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["visit"] = self.visit
        return context
