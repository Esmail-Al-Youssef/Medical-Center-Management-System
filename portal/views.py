"""بوابة المريض: عرض فقط، ومقيَّد دائماً ببيانات المريض المرتبط بحساب المستخدم الحالي."""
import datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext
from django.views import View
from django.views.generic import TemplateView

from appointments.models import AppointmentStatus
from appointments.services import book_appointment
from departments.models import Doctor

from accounts.models import UserRole
from appointments.models import ACTIVE_APPOINTMENT_STATUSES, Appointment
from billing.models import Invoice, InvoiceStatus
from core.mixins import RoleRequiredMixin
from laboratory.models import LabOrder, LabOrderItem

from django.urls import reverse
from django.utils.translation import gettext as _gt

from accounts import login_throttle
from accounts.views import LoginView as StaffLoginView
from core import sms
from core.models import Branch

from . import activation
from .slots import BOOKING_HORIZON_DAYS, CANCEL_LEAD_HOURS, MAX_ACTIVE_UPCOMING, available_slots


class PortalMixin(RoleRequiredMixin, LoginRequiredMixin):
    login_url = "portal:login"
    allowed_roles = [UserRole.PATIENT]
    owner_bypass = False  # يتطلب كاتباً سريرياً حقيقياً: المالك لا يؤلّف نتائج سريرية باسم طبيب/ممرض
    nav_section = "portal"

    @property
    def patient(self):
        return getattr(self.request.user, "patient_profile", None)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["patient"] = self.patient
        context["portal_section"] = self.portal_section
        return context


class PortalHomeView(PortalMixin, TemplateView):
    template_name = "portal/home.html"
    portal_section = "home"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        patient = self.patient
        if patient:
            today = timezone.localdate()
            context["upcoming"] = list(
                Appointment.objects.filter(patient=patient, date__gte=today, status__in=ACTIVE_APPOINTMENT_STATUSES)
                .select_related("doctor__user", "clinic").order_by("date", "start_time")[:3]
            )
            invoices = Invoice.objects.filter(patient=patient).exclude(status=InvoiceStatus.CANCELLED)
            context["balance_due"] = sum((i.balance_due for i in invoices), 0)
            context["lab_ready"] = LabOrderItem.objects.filter(
                order__patient=patient, status=LabOrderItem.Status.VERIFIED
            ).count()
        return context


class PortalAppointmentsView(PortalMixin, TemplateView):
    template_name = "portal/appointments.html"
    portal_section = "appointments"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        patient = self.patient
        context["appointments"] = (
            Appointment.objects.filter(patient=patient).select_related("doctor__user", "clinic", "feedback").order_by("-date", "-start_time")[:100]
            if patient else []
        )
        context["today"] = timezone.localdate()
        return context


class PortalLabView(PortalMixin, TemplateView):
    template_name = "portal/lab.html"
    portal_section = "lab"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        patient = self.patient
        # النتائج المعتمدة فقط تظهر للمريض
        context["items"] = (
            LabOrderItem.objects.filter(order__patient=patient, status=LabOrderItem.Status.VERIFIED)
            .select_related("test", "order").order_by("-verified_at")[:200]
            if patient else []
        )
        ready = []
        if patient:
            for order in LabOrder.objects.filter(patient=patient).prefetch_related("items").order_by("-created_at")[:50]:
                rows = list(order.items.all())
                if rows and all(item.status == LabOrderItem.Status.VERIFIED for item in rows):
                    ready.append(order)
        context["ready_orders"] = ready
        return context


class PortalInvoicesView(PortalMixin, TemplateView):
    template_name = "portal/invoices.html"
    portal_section = "invoices"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        patient = self.patient
        rows = []
        if patient:
            for invoice in Invoice.objects.filter(patient=patient).exclude(status=InvoiceStatus.CANCELLED).order_by("-created_at")[:100]:
                rows.append({"invoice": invoice, "total": invoice.total_amount, "paid": invoice.total_paid, "due": invoice.balance_due})
        context["rows"] = rows
        return context


def _parse_date(value):
    try:
        return datetime.date.fromisoformat(value or "")
    except ValueError:
        return None


class PortalBookListView(PortalMixin, TemplateView):
    template_name = "portal/book_list.html"
    portal_section = "book"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        hospital = getattr(self.request, "hospital", None)
        branches = list(Branch.objects.filter(is_active=True, hospital=hospital)) if hospital else []
        chosen = None
        raw = self.request.GET.get("branch", "")
        if len(branches) > 1:
            chosen = next((b for b in branches if str(b.pk) == raw), None)
        doctors = Doctor.objects.filter(user__is_active=True, work_schedules__isnull=False, specialties__is_active=True)
        if chosen is not None:
            doctors = doctors.filter(user__branches=chosen)
        else:
            doctors = doctors.filter(user__branches__in=branches)  # أطباء مستشفى المريض فقط
        context["branches"] = branches if len(branches) > 1 else []
        context["chosen_branch"] = chosen
        context["need_branch"] = len(branches) > 1 and chosen is None
        context["doctors"] = (
            doctors.select_related("user").prefetch_related("specialties").distinct().order_by("user__first_name", "user__last_name")
            if not context["need_branch"] else Doctor.objects.none()
        )
        return context


class PortalBookDoctorView(PortalMixin, TemplateView):
    template_name = "portal/book_doctor.html"
    portal_section = "book"

    def _doctor(self):
        hospital = getattr(self.request, "hospital", None)
        return get_object_or_404(
            Doctor.objects.select_related("user").filter(user__branches__hospital=hospital).distinct(),
            pk=self.kwargs["pk"], user__is_active=True,
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        doctor = self._doctor()
        today = timezone.localdate()
        day = _parse_date(self.request.GET.get("date")) or today
        days = []
        for offset in range(BOOKING_HORIZON_DAYS + 1):
            candidate = today + datetime.timedelta(days=offset)
            days.append({"date": candidate, "has": bool(available_slots(doctor, candidate))})
        context.update({"doctor": doctor, "day": day, "days": days, "slots": available_slots(doctor, day)})
        return context

    def post(self, request, *args, **kwargs):
        doctor = self._doctor()
        patient = self.patient
        if patient is None:
            raise Http404
        day = _parse_date(request.POST.get("date"))
        clinic_id, _sep, start_raw = request.POST.get("slot", "").partition("|")
        try:
            start = datetime.time.fromisoformat(start_raw)
        except ValueError:
            start = None
        back = redirect("portal:book_doctor", pk=doctor.pk)
        if day is None or start is None or not str(clinic_id).isdigit():
            messages.error(request, gettext("بيانات الحجز غير صالحة."))
            return back
        upcoming = Appointment.objects.filter(patient=patient, date__gte=timezone.localdate(), status__in=ACTIVE_APPOINTMENT_STATUSES).count()
        if upcoming >= MAX_ACTIVE_UPCOMING:
            messages.error(request, gettext("لديك %(n)d مواعيد قادمة، وهو الحد الأقصى. ألغِ أحدها أو راجع الاستقبال.") % {"n": MAX_ACTIVE_UPCOMING})
            return back
        match = next((s for s in available_slots(doctor, day) if s[0].pk == int(clinic_id) and s[1] == start), None)
        if match is None:
            messages.error(request, gettext("هذا الموعد لم يعد متاحاً. اختر وقتاً آخر."))
            return back
        specialty = doctor.specialties.filter(is_active=True).first()
        if specialty is None:
            raise Http404
        from core import branches as branch_tools

        branch_tools.set_stamp_branch(match[0].branch or branch_tools.main_branch())  # الموعد يتبع فرع العيادة
        try:
            appointment = book_appointment(patient=patient, doctor=doctor, clinic=match[0], specialty=specialty,
                                           date=day, start_time=match[1], end_time=match[2], created_by=request.user)
        except (ValidationError, IntegrityError):
            messages.error(request, gettext("تعذّر الحجز، قد يكون الوقت حُجز للتو. اختر وقتاً آخر."))
            return back
        messages.success(request, gettext("تم حجز موعدك بتاريخ %(date)s الساعة %(time)s.") % {"date": appointment.date, "time": appointment.start_time.strftime("%H:%M")})
        return redirect("portal:appointments")


class PortalCancelView(PortalMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        patient = self.patient
        appointment = get_object_or_404(Appointment, pk=pk, patient=patient) if patient else None
        if appointment is None:
            raise Http404
        start = timezone.make_aware(datetime.datetime.combine(appointment.date, appointment.start_time))
        if appointment.status not in ACTIVE_APPOINTMENT_STATUSES:
            messages.error(request, gettext("لا يمكن إلغاء هذا الموعد."))
        elif start < timezone.now() + datetime.timedelta(hours=CANCEL_LEAD_HOURS):
            messages.error(request, gettext("لا يمكن الإلغاء قبل الموعد بأقل من %(h)d ساعة. يرجى الاتصال بالمركز.") % {"h": CANCEL_LEAD_HOURS})
        else:
            appointment.status = AppointmentStatus.CANCELLED
            appointment.cancel_reason = gettext("ألغاه المريض من البوابة")
            appointment.save(update_fields=["status", "cancel_reason", "updated_at"])
            messages.success(request, gettext("تم إلغاء الموعد."))
        return redirect("portal:appointments")


class PortalLabReportView(PortalMixin, View):
    """تقرير مخبري قابل للطباعة/الحفظ PDF للمريض: طلباته هو فقط وبعد اعتماد كل نتائجه."""

    def get(self, request, pk):
        patient = self.patient
        if patient is None:
            raise Http404
        order = get_object_or_404(LabOrder.objects.select_related("patient", "ordered_by__user"), pk=pk, patient=patient)
        items = list(order.items.select_related("test").all())
        if not items or any(item.status != LabOrderItem.Status.VERIFIED for item in items):
            raise Http404
        return render(request, "laboratory/print_report.html", {"order": order, "items": items, "is_final": True, "patient_view": True})



class PortalRateView(PortalMixin, View):
    """تقييم زيارة منتهية (مرة واحدة، لصاحب الموعد فقط)."""

    http_method_names = ["post"]

    def post(self, request, pk):
        from appointments.models import VisitFeedback
        patient = self.patient
        if patient is None:
            raise Http404
        appointment = get_object_or_404(Appointment, pk=pk, patient=patient, status=AppointmentStatus.COMPLETED)
        try:
            rating = int(request.POST.get("rating", ""))
        except ValueError:
            rating = 0
        if not 1 <= rating <= 5:
            messages.error(request, gettext("اختر تقييماً من 1 إلى 5."))
        elif VisitFeedback.objects.filter(appointment=appointment).exists():
            messages.error(request, gettext("سبق أن قيّمت هذه الزيارة."))
        else:
            VisitFeedback.objects.create(appointment=appointment, rating=rating, comment=(request.POST.get("comment") or "").strip()[:500])
            messages.success(request, gettext("شكراً لتقييمك."))
        return redirect("portal:appointments")


class PortalLoginView(StaffLoginView):
    """دخول المريض (رابط منفصل عن دخول الموظفين): برقمه الوطني أو رقمه الطبي أو اسم المستخدم، ولمرضى فقط."""

    template_name = "portal/login.html"

    def get_default_redirect_url(self):
        return reverse("portal:home")

    def post(self, request, *args, **kwargs):
        ident = request.POST.get("username", "").strip()
        patient = activation.find_patient(ident)
        data = request.POST.copy()
        if patient is not None and patient.user_id:
            data["username"] = patient.user.username
        request.POST = data
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        if form.get_user().role != UserRole.PATIENT:
            form.add_error(None, _gt("بيانات الدخول غير صحيحة."))
            return self.form_invalid(form)
        return super().form_valid(form)


def _sms_request_limited(request, ident):
    """حد منفصل عن حدود تسجيل الدخول: 5 طلبات/15 د لكل هوية و30 لكل عنوان IP. يُحتسب الطلب عند الفحص."""
    import hashlib

    from django.core.cache import cache

    from accounts.security import get_password_reset_client_ip

    keys = (
        ("sms-req:id:" + hashlib.sha256(ident.lower().encode("utf-8")).hexdigest()[:32], 5),
        ("sms-req:ip:" + (get_password_reset_client_ip(request) or "unknown"), 30),
    )
    limited = False
    for key, limit in keys:
        if cache.add(key, 1, 900):
            continue
        try:
            count = cache.incr(key)
        except ValueError:
            cache.add(key, 1, 900)
            count = 1
        limited = limited or count > limit
    return limited


class PortalSmsRequestView(View):
    """طلب رمز تفعيل ذاتي عبر SMS. الرد موحّد (لا يكشف وجود المريض ولا رقم هاتفه)."""

    template_name = "portal/activate_sms.html"

    def get(self, request):
        return render(request, self.template_name, {"enabled": sms.is_enabled()})

    def post(self, request):
        ident = request.POST.get("identifier", "").strip()
        if not sms.is_enabled():
            return render(request, self.template_name, {"enabled": False, "identifier": ident})
        if _sms_request_limited(request, ident):
            return render(request, self.template_name, {
                "enabled": True, "identifier": ident,
                "error": gettext("محاولات كثيرة. حاول مجدداً بعد 15 دقيقة.")}, status=429)
        activation.request_sms_code(ident)
        messages.info(request, gettext("إن كانت البيانات صحيحة ولديك رقم هاتف مسجّل فستصلك رسالة برمز التفعيل."))
        return redirect(reverse("portal:activate") + "?" + urlencode({"id": ident}))


class PortalActivateView(View):
    """تفعيل حساب بوابة المريض برمز من الاستقبال."""

    template_name = "portal/activate.html"

    def get(self, request):
        return render(request, self.template_name, {"identifier": request.GET.get("id", "")[:40], "sms_enabled": sms.is_enabled()})

    def post(self, request):
        ident = request.POST.get("identifier", "").strip()
        ctx = {"identifier": ident, "sms_enabled": sms.is_enabled()}
        if login_throttle.is_locked(request, "activate:" + ident):
            ctx["error"] = gettext("محاولات كثيرة. حاول مجدداً بعد 15 دقيقة.")
            return render(request, self.template_name, ctx, status=429)
        password, confirm = request.POST.get("password1", ""), request.POST.get("password2", "")
        if password != confirm:
            ctx["error"] = gettext("كلمتا المرور غير متطابقتين.")
            return render(request, self.template_name, ctx)
        try:
            activation.redeem(ident, request.POST.get("code", ""), password)
        except activation.ActivationError as exc:
            login_throttle.record_failure(request, "activate:" + ident)
            ctx["error"] = str(exc)
            return render(request, self.template_name, ctx)
        except ValidationError as exc:
            ctx["errors"] = list(exc.messages)
            return render(request, self.template_name, ctx)
        messages.success(request, gettext("تم تفعيل حسابك. سجّل الدخول الآن."))
        return redirect("portal:login")
