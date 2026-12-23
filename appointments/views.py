"""
عروض تطبيق appointments.

وفق مصفوفة الصلاحيات (docs/ARCHITECTURE.md): ADMIN وRECEPTIONIST
لديهما وصول كامل للمواعيد، الطبيب يرى مواعيده هو فقط، الممرض عرض فقط.
نستخدم core.mixins.OwnedRecordMixin (الدورة 13) هنا لأول مرة فعلياً
في المشروع لتقييد queryset حسب دور المستخدم — وليس مجرد فكرة نظرية
كما كانت عند تعريفها.
"""
from django.utils.translation import gettext_lazy as _, gettext
from core.branches import scope
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.urls import reverse_lazy
from django.utils import timezone
from datetime import timedelta
from django.views.generic import CreateView, ListView, UpdateView

from accounts.models import UserRole
from core.mixins import OwnedRecordMixin, RoleRequiredMixin
from core.exports import CsvExportMixin
from notifications.services import notify_appointment_booked

from .forms import AppointmentForm
from .models import Appointment, AppointmentStatus


class AppointmentListView(CsvExportMixin, OwnedRecordMixin, LoginRequiredMixin, ListView):
    """
    أول استخدام فعلي لـOwnedRecordMixin في المشروع: ينفّذ
    _filter_queryset_for_user() فعلياً حسب دور المستخدم، تطبيقاً
    مباشراً لقاعدة "عدم اعتبار رقم السجل أو الرابط وسيلة حماية" —
    حتى لو وصل طبيب لهذه الصفحة، فهو يرى مواعيده فقط على مستوى
    الاستعلام نفسه، وليس عبر فلترة في القالب.
    """

    export_filename = "appointments"
    export_model_name = "Appointment"
    export_select_related = ("patient", "doctor__user", "clinic")
    export_columns = (
        (_("المريض"), lambda a: a.patient.full_name),
        (_("الطبيب"), lambda a: a.doctor),
        (_("العيادة"), lambda a: a.clinic),
        (_("التاريخ"), lambda a: a.date),
        (_("الوقت"), lambda a: a.start_time),
        (_("الحالة"), lambda a: a.get_status_display()),
    )
    model = Appointment
    template_name = "appointments/appointment_list.html"
    context_object_name = "appointments"
    paginate_by = 25

    def _filter_queryset_for_user(self, queryset, user):
        queryset = scope(queryset, self.request)
        role = getattr(user, "role", None)
        if role in [UserRole.ADMIN, UserRole.RECEPTIONIST]:
            result = queryset
        elif role == UserRole.NURSE:
            nurse = getattr(user, "nurse_profile", None)
            result = queryset.filter(clinic__in=nurse.clinics.all()) if nurse else queryset.none()
        elif role == UserRole.DOCTOR:
            doctor = getattr(user, "doctor_profile", None)
            result = queryset.filter(doctor=doctor) if doctor else queryset.none()
        else:
            result = queryset.none()

        selected_filter = self.request.GET.get("filter", "all")
        today = timezone.localdate()
        if selected_filter == "today":
            result = result.filter(date=today)
        elif selected_filter == "week":
            week_start = today - timedelta(days=today.weekday())
            result = result.filter(date__gte=week_start, date__lt=week_start + timedelta(days=7))
        elif selected_filter == "cancelled":
            result = result.filter(status=AppointmentStatus.CANCELLED)
        return result

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["active_filter"] = self.request.GET.get("filter", "all")
        return context


class StaffOnlyBookingMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN, UserRole.RECEPTIONIST]


class AppointmentCreateView(StaffOnlyBookingMixin, SuccessMessageMixin, CreateView):
    """
    ملاحظة تصميم: هذا الـView يستخدم AppointmentForm.is_valid() القياسي
    (الذي يستدعي services.py فعلياً عبر clean()، الدورة 39) — لا نستدعي
    services.book_appointment() مباشرة هنا لتفادي ازدواجية منطق
    التحقق بين الفورم وview. الفورم وحده هو نقطة التحقق قبل الحفظ.
    """

    model = Appointment
    form_class = AppointmentForm
    template_name = "appointments/appointment_form.html"
    success_message = _("تم حجز الموعد بنجاح.")

    def get_success_url(self):
        return reverse_lazy("appointments:appointment_list")

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        try:
            # savepoint داخلي يسمح بالتقاط تعارض قاعدة البيانات دون ترك
            # المعاملة الخارجية في حالة broken transaction.
            with transaction.atomic():
                response = super().form_valid(form)
                notify_appointment_booked(self.object)
                return response
        except IntegrityError:
            form.add_error(None, gettext("تعذر حجز الموعد لأن الفترة حُجزت للتو أو يوجد تعارض. حدّث الصفحة واختر وقتاً آخر."))
            return self.form_invalid(form)


class AppointmentUpdateView(StaffOnlyBookingMixin, SuccessMessageMixin, UpdateView):
    model = Appointment
    form_class = AppointmentForm
    template_name = "appointments/appointment_form.html"
    success_message = _("تم تحديث الموعد بنجاح.")

    def get_queryset(self):
        return scope(super().get_queryset(), self.request)

    success_url = reverse_lazy("appointments:appointment_list")

    def form_valid(self, form):
        try:
            with transaction.atomic():
                return super().form_valid(form)
        except IntegrityError:
            form.add_error(None, gettext("تعذر تحديث الموعد بسبب حجز متزامن أو تعارض زمني. حدّث الصفحة وحاول مجدداً."))
            return self.form_invalid(form)


class AppointmentCancelView(StaffOnlyBookingMixin, UpdateView):
    """
    عرض مخصص للإلغاء فقط (وليس UpdateView عام)، يطلب سبب الإلغاء
    صراحة — تطبيق مباشر لمتطلب "تسجيل سبب الإلغاء عند الحاجة"
    (docs/ARCHITECTURE.md).
    """

    model = Appointment
    fields = ["cancel_reason"]
    template_name = "appointments/appointment_cancel.html"

    def get_queryset(self):
        return scope(super().get_queryset(), self.request)

    success_url = reverse_lazy("appointments:appointment_list")

    def form_valid(self, form):
        form.instance.status = AppointmentStatus.CANCELLED
        if not form.instance.cancel_reason:
            form.add_error("cancel_reason", gettext("يجب ذكر سبب الإلغاء."))
            return self.form_invalid(form)
        try:
            form.instance.full_clean()
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        return super().form_valid(form)
