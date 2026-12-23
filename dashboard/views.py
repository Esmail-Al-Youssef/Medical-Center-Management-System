"""
عروض تطبيق dashboard.

هذا التطبيق يقرأ فقط من كل التطبيقات الأخرى (appointments، patients،
referrals، followups) ولا يُستورد من أي تطبيق آخر — وفق موقعه في
أعلى سلسلة الاعتماديات (docs/ARCHITECTURE.md: "dashboard يقرأ
من الجميع، لا يُستورد من أحد"). هذا أول وآخر ملف في المشروع يستورد
من appointments وpatients وreferrals وfollowups معاً في نفس الوقت.
"""

from core.branches import scope_by, scope_current, scope_patients_current
from datetime import timedelta

from django.shortcuts import redirect
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy as _

from django.contrib.auth.mixins import LoginRequiredMixin
from django.urls import reverse
from django.views.generic import ListView, TemplateView, View

from accounts.models import UserRole
from core.exports import CsvExportMixin
from core.mixins import RoleRequiredMixin
from core.choice_labels import choice_label
from appointments.models import ACTIVE_APPOINTMENT_STATUSES, Appointment, AppointmentStatus
from departments.models import Doctor, Specialty
from followups.models import FollowUp, FollowUpStatus
from patients.models import Patient
from medical_records.models import Visit
from referrals.models import Referral, ReferralStatus
from laboratory.models import LabOrder
from decimal import Decimal
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncDate
from billing.models import Invoice, InvoiceItem, InvoiceStatus, Payment

from . import chart_helpers as ch


class DashboardHomeView(LoginRequiredMixin, TemplateView):
    """
    لوحة تحكم واحدة تُظهر إحصاءات مختلفة حسب دور المستخدم — وليس
    قالباً واحداً ثابتاً للجميع. منطق اختيار الإحصاءات موجود هنا في
    get_context_data() (وليس متفرعاً في القالب بشكل معقَّد)، لأن
    حساب كل إحصاء يختلف فعلياً حسب الدور (ADMIN يرى كل شيء، الطبيب
    يرى فقط إحصاءاته الشخصية).
    """

    template_name = "dashboard/home.html"

    def get(self, request, *args, **kwargs):
        if getattr(request.user, "role", None) == UserRole.PATIENT:
            return redirect("portal:home")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        role = getattr(user, "role", None)
        role_titles = {
            UserRole.ADMIN: _("لوحة مدير النظام"),
            UserRole.DOCTOR: _("لوحة الطبيب"),
            UserRole.NURSE: _("لوحة التمريض"),
            UserRole.ACCOUNTANT: _("لوحة المحاسبة"),
            UserRole.RECEPTIONIST: _("لوحة الاستقبال"),
            UserRole.FOLLOWUP_STAFF: _("لوحة المتابعة"),
            UserRole.PATIENT: _("الملف الشخصي"),
            UserRole.LAB_TECHNICIAN: _("لوحة المختبر"),
        }
        context["dashboard_title"] = role_titles.get(role, _("لوحة التحكم"))
        context["dashboard_user_name"] = user.get_full_name() or user.get_username()
        if role == UserRole.DOCTOR:
            self.template_name = "dashboard/doctor_home.html"
        elif role == UserRole.NURSE:
            self.template_name = "dashboard/nurse_home.html"
        context["current_role_label"] = choice_label(user.get_role_display()) if hasattr(user, "get_role_display") else ""
        today = timezone.localdate()

        from core.branches import user_is_branch_manager

        if user_is_branch_manager(user):
            self.template_name = "dashboard/branch_home.html"
            context["dashboard_title"] = _("لوحة مدير الفرع")
            context.update(self._branch_stats(today))
        elif (role == UserRole.ADMIN and getattr(self.request, "branch", None) is not None
              and len(getattr(self.request, "allowed_branches", None) or []) > 1):
            # مدير النظام بعد اختيار فرع محدد (من عدة فروع): يرى لوحة ذلك الفرع. بفرع واحد يبقى على لوحته الشاملة.
            self.template_name = "dashboard/branch_home.html"
            context["dashboard_title"] = _("لوحة مدير الفرع")
            context["viewing_as_admin"] = True
            context.update(self._branch_stats(today))
            context["branch_managers"] = self._branch_managers(self.request.branch)
        elif role == UserRole.ADMIN:
            context.update(self._admin_stats(today))
            context.update(self._system_overview())
        elif role == UserRole.DOCTOR:
            doctor = getattr(user, "doctor_profile", None)
            context.update(self._doctor_stats(doctor, today))
        elif role == UserRole.RECEPTIONIST:
            context.update(self._front_desk_stats(today))
        elif role == UserRole.NURSE:
            context.update(self._nurse_stats(user, today))
        elif role == UserRole.ACCOUNTANT:
            context.update(self._accountant_stats(today))
        elif role == UserRole.FOLLOWUP_STAFF:
            context.update(self._followup_staff_stats(today))
        elif role == UserRole.LAB_TECHNICIAN:
            context.update(self._laboratory_stats(today))
        # دور PATIENT أو أي دور غير متوقَّع: لا إحصاءات إدارية تُعرض
        # (context يبقى بلا مفاتيح إحصائية)، والقالب يتعامل مع ذلك
        # بعرض رسالة ترحيب عامة بدلاً من لوحة فارغة مكسورة.

        return context

    def _hospital_branch_ids(self):
        """فروع مستشفى سياق الطلب (None = لا قيد، مسموح فقط في وضع التوافق القديم)."""
        from core.branches import legacy_compat
        from core.models import Branch

        hospital = getattr(self.request, "hospital", None)
        if hospital is None:
            return None if legacy_compat() else []
        return list(Branch.objects.filter(hospital=hospital).values_list("pk", flat=True))

    def _hs(self, queryset, field="branch"):
        """يحصر الاستعلام بفروع مستشفى السياق (Fail Closed بلا سياق)."""
        ids = self._hospital_branch_ids()
        if ids is None:
            return queryset
        return queryset.filter(**{f"{field}__in": ids})

    def _hs_patients(self, queryset):
        from django.db.models import Q

        ids = self._hospital_branch_ids()
        if ids is None:
            return queryset
        hospital = getattr(self.request, "hospital", None)
        condition = Q(branch_id__in=ids)
        if hospital is not None:
            condition |= Q(hospital=hospital)
        return queryset.filter(condition)

    @staticmethod
    def _branch_managers(branch):
        from accounts.models import User

        return list(User.objects.filter(is_branch_manager=True, role=UserRole.ADMIN, branches=branch).order_by("username"))

    def _system_overview(self):
        """أرقام مدير النظام عبر كل الفروع (لا تظهر إلا له)."""
        from accounts.models import User
        from core.models import Branch

        hospital_branches = self._hospital_branch_ids()
        people = User.objects.exclude(role=UserRole.PATIENT).filter(is_superuser=False)
        if hospital_branches is not None:
            people = people.filter(branches__in=hospital_branches).distinct()
        managers = people.filter(is_branch_manager=True, role=UserRole.ADMIN)
        staff = people.exclude(pk__in=managers.values("pk")).exclude(role=UserRole.ADMIN)
        rows = []
        for branch in self._hs(Branch.objects.filter(is_active=True), "pk").order_by("-is_main", "name"):
            rows.append({
                "branch": branch,
                "managers": list(managers.filter(branches=branch).order_by("username")),
                "staff_count": staff.filter(branches=branch).distinct().count(),
                "patients_count": Patient.objects.filter(branch=branch).count(),
            })
        return {
            "is_system_overview": True,
            "sys_staff_count": staff.count(),
            "sys_active_staff_count": staff.filter(is_active=True).count(),
            "sys_manager_count": managers.count(),
            "sys_patient_count": self._hs_patients(Patient.objects.all()).count(),
            "sys_branch_count": len(rows),
            "sys_branch_rows": rows,
        }

    def _branch_stats(self, today):
        """مؤشرات فرع المدير فقط (مقيَّدة بنطاق الفرع النشط)."""
        from accounting.models import CashSession
        from accounts.models import User
        from core.branches import scope, scope_patients, user_is_branch_admin, write_branch
        from reception.models import CheckIn

        request = self.request
        branch = write_branch(request)
        invoices = scope(Invoice.objects.all(), request)
        payments = scope(Payment.objects.filter(is_voided=False), request, "invoice__branch")
        staff = User.objects.exclude(role=UserRole.PATIENT).exclude(role=UserRole.ADMIN).filter(is_active=True)
        ids = getattr(request, "branch_ids", None) or [b.pk for b in getattr(request, "allowed_branches", [])]
        staff = staff.filter(branches__in=ids).distinct() if ids else staff
        if user_is_branch_admin(request.user):
            staff = staff.filter(is_branch_manager=False)
        return {
            "branch_name": branch.name,
            "branch_patients": scope_patients(Patient.objects.all(), request).count(),
            "branch_today_appointments": scope(Appointment.objects.filter(date=today), request).count(),
            "branch_waiting": scope(CheckIn.objects.filter(status__in=[CheckIn.Status.WAITING, CheckIn.Status.TRIAGED, CheckIn.Status.IN_CONSULTATION]), request).count(),
            "branch_unpaid": invoices.filter(status__in=[InvoiceStatus.UNPAID, InvoiceStatus.PARTIALLY_PAID]).count(),
            "branch_collected_today": payments.filter(paid_at__date=today).aggregate(total=Sum("amount"))["total"] or Decimal("0.00"),
            "branch_open_session": CashSession.objects.filter(status=CashSession.Status.OPEN, branch=branch).exists(),
            "branch_staff_count": staff.count(),
        }

    def _admin_stats(self, today):
        active_invoices = self._hs(Invoice.objects.exclude(status=InvoiceStatus.CANCELLED))
        amount_expression = ExpressionWrapper(
            F("quantity") * F("unit_price"),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )
        billed_total = InvoiceItem.objects.filter(invoice__in=active_invoices).aggregate(
            total=Sum(amount_expression)
        )["total"] or Decimal("0.00")
        collected_total = Payment.objects.filter(
            is_voided=False, invoice__in=active_invoices
        ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        today_appointments = self._hs(Appointment.objects.filter(date=today)).exclude(
            status__in=[AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW]
        )
        today_appointments_total = today_appointments.count()
        today_appointments_completed = today_appointments.filter(
            status=AppointmentStatus.COMPLETED
        ).count()
        collection_pct = ch.completion_rate(collected_total, billed_total)
        stats = {
            "total_patients": self._hs_patients(Patient.objects.all()).count(),
            "total_visits": self._hs(Visit.objects.all()).count(),
            "todays_appointments": self._hs(Appointment.objects.filter(
                date=today, status__in=ACTIVE_APPOINTMENT_STATUSES
            )).count(),
            "today_appointments_total": today_appointments_total,
            "today_appointments_completed": today_appointments_completed,
            "today_appointments_completion": ch.completion_rate(
                today_appointments_completed, today_appointments_total
            ),
            "collection_pct": collection_pct,
            "collection_ring_pct": min(collection_pct, 100),
            "open_referrals": self._hs(Referral.objects.all()).exclude(
                status__in=[ReferralStatus.CLOSED, ReferralStatus.DECLINED, ReferralStatus.CANCELLED]
            ).count(),
            "overdue_followups": self._hs(FollowUp.objects.filter(
                status=FollowUpStatus.PENDING, scheduled_date__lt=today
            )).count(),
            "lab_pending_orders": self._hs(LabOrder.objects.all()).exclude(
                status__in=[LabOrder.Status.COMPLETED, LabOrder.Status.CANCELLED]
            ).count(),
            "billed_total": billed_total,
            "collected_total": collected_total,
            "outstanding_balance": billed_total - collected_total,
        }
        stats.update(self._admin_insights(today))
        return stats

    # ---- مؤشرات إضافية للمدير: كلها استعلامات حقيقية للقراءة فقط ----
    @staticmethod
    def _daily_series(queryset, today, days=7, date_field="date", datetime_field=False):
        """Count actual rows per day; datetime sources are grouped with TruncDate."""
        start = today - timedelta(days=days - 1)
        if datetime_field:
            rows = (
                queryset.filter(**{f"{date_field}__date__range": (start, today)})
                .annotate(chart_day=TruncDate(date_field))
                .order_by().values("chart_day").annotate(n=Count("pk"))
            )
            counts = {row["chart_day"]: row["n"] for row in rows}
        else:
            rows = queryset.filter(**{f"{date_field}__range": (start, today)}).order_by().values(date_field).annotate(n=Count("pk"))
            counts = {row[date_field]: row["n"] for row in rows}
        weekday_labels = (
            gettext("الإثنين"), gettext("الثلاثاء"), gettext("الأربعاء"),
            gettext("الخميس"), gettext("الجمعة"), gettext("السبت"), gettext("الأحد"),
        )
        return ch.build_line_series([
            (weekday_labels[day.weekday()], counts.get(day, 0))
            for day in (start + timedelta(days=offset) for offset in range(days))
        ])

    @staticmethod
    def _status_segments(queryset, model):
        """Read-only status grouping, returning an empty list for empty querysets."""
        choices = dict(model._meta.get_field("status").choices)
        rows = queryset.order_by().values("status").annotate(n=Count("pk")).order_by("-n", "status")
        return ch.build_donut_segments([
            (gettext(str(choices.get(row["status"], row["status"]))), row["n"])
            for row in rows
        ])

    @staticmethod
    def _activity(items, limit=6):
        items.sort(key=lambda item: item["when"], reverse=True)
        return items[:limit]

    def _recent_activities(self, limit=8):
        """أحدث ما أُنشئ فعلاً في النظام (مرضى، مواعيد، زيارات، تحويلات، متابعات) مرتباً بالأحدث."""
        items = []
        for row in self._hs_patients(Patient.objects.all()).order_by("-created_at")[:limit]:
            items.append({"kind": "patient", "text": gettext("تم تسجيل مريض جديد: %(name)s") % {"name": row.full_name}, "when": row.created_at})
        for row in self._hs(Appointment.objects.select_related("patient", "clinic")).order_by("-created_at")[:limit]:
            items.append({"kind": "appointment", "text": gettext("تم حجز موعد للمريض %(name)s في %(clinic)s") % {"name": row.patient.full_name, "clinic": row.clinic.name}, "when": row.created_at})
        for row in self._hs(Visit.objects.select_related("patient")).order_by("-created_at")[:limit]:
            items.append({"kind": "visit", "text": gettext("تم تسجيل زيارة طبية للمريض %(name)s") % {"name": row.patient.full_name}, "when": row.created_at})
        for row in self._hs(Referral.objects.select_related("patient")).order_by("-created_at")[:limit]:
            items.append({"kind": "referral", "text": gettext("تم إنشاء تحويل طبي للمريض %(name)s") % {"name": row.patient.full_name}, "when": row.created_at})
        for row in self._hs(FollowUp.objects.select_related("patient")).order_by("-created_at")[:limit]:
            items.append({"kind": "followup", "text": gettext("تمت جدولة متابعة للمريض %(name)s") % {"name": row.patient.full_name}, "when": row.created_at})
        items.sort(key=lambda item: item["when"], reverse=True)
        return items[:limit]

    def _admin_insights(self, today):
        month = timedelta(days=30)
        recent_start, previous_start = today - month, today - 2 * month
        patients = self._hs_patients(Patient.objects.all())
        visits = self._hs(Visit.objects.all())
        new_patients = patients.filter(created_at__date__gt=recent_start).count()
        prev_patients = patients.filter(
            created_at__date__gt=previous_start, created_at__date__lte=recent_start
        ).count()
        recent_visits = visits.filter(created_at__date__gt=recent_start).count()
        prev_visits = visits.filter(
            created_at__date__gt=previous_start, created_at__date__lte=recent_start
        ).count()

        week_start = today - timedelta(days=6)
        prev_week_start = today - timedelta(days=13)
        live = self._hs(Appointment.objects.exclude(status=AppointmentStatus.CANCELLED))
        week_appointments = live.filter(date__range=(week_start, today)).count()
        prev_week_appointments = live.filter(
            date__range=(prev_week_start, week_start - timedelta(days=1))
        ).count()

        specialty_rows = (
            live.order_by().values("specialty__name").annotate(n=Count("id")).order_by("-n", "specialty__name")
        )
        specialty_segments = ch.build_donut_segments([(row["specialty__name"], row["n"]) for row in specialty_rows], other_label=_("أخرى"))

        gender_counts = {
            row["gender"]: row["n"] for row in patients.order_by().values("gender").annotate(n=Count("id"))
        }
        clinic_rows = (
            live.order_by()
            .values("clinic__name")
            .annotate(total=Count("id"), completed=Count("id", filter=Q(status=AppointmentStatus.COMPLETED)))
            .order_by("-total", "clinic__name")[:5]
        )
        return {
            "total_doctors": self._hs(Doctor.objects.all(), "user__branches").distinct().count(),
            "total_specialties": self._hs(Specialty._base_manager.all()).count(),
            "new_patients_30d": new_patients,
            "patients_change": ch.pct_change(new_patients, prev_patients),
            "visits_change": ch.pct_change(recent_visits, prev_visits),
            "appointments_week": week_appointments,
            "appointments_change": ch.pct_change(week_appointments, prev_week_appointments),
            "specialty_segments": specialty_segments,
            "specialty_total": sum(segment["count"] for segment in specialty_segments),
            "gender_split": ch.gender_split(
                gender_counts.get(Patient.Gender.MALE.value, 0), gender_counts.get(Patient.Gender.FEMALE.value, 0)
            ),
            "daily_appointments": self._daily_series(live, today),
            "clinic_performance": [
                {
                    "name": row["clinic__name"],
                    "total": row["total"],
                    "completed": row["completed"],
                    "rate": ch.completion_rate(row["completed"], row["total"]),
                }
                for row in clinic_rows
            ],
            "recent_activities": self._recent_activities(),
        }

    def _doctor_stats(self, doctor, today):
        # Every medical-data query below is restricted to the signed-in doctor's profile.
        if doctor is None:
            return {
                "doctor_profile_missing": True, "todays_appointments": 0,
                "upcoming_appointments": [], "recent_visits": [], "open_referrals": 0,
                "doctor_total_patients": 0, "doctor_pending_followups": 0,
                "doctor_daily_appointments": ch.build_line_series([]),
                "role_daily_series": ch.build_line_series([]), "role_status_segments": [],
                "role_status_total": 0, "role_activity_items": [], "doctor_completion_rate": 0,
            }
        doctor_appointments = Appointment.objects.filter(doctor=doctor).select_related("patient", "clinic")
        recent_start = today - timedelta(days=29)
        recent_appointment_scope = doctor_appointments.filter(date__range=(recent_start, today)).exclude(
            status__in=[AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW]
        )
        completed_recent = recent_appointment_scope.filter(status=AppointmentStatus.COMPLETED).count()
        recent_visits = Visit.objects.filter(doctor=doctor).select_related("patient").order_by("-created_at")[:6]
        items = []
        for visit in recent_visits:
            items.append({"text": gettext("زيارة طبية للمريض %(name)s") % {"name": visit.patient.full_name}, "when": visit.created_at})
        for appointment in doctor_appointments.order_by("-created_at")[:6]:
            items.append({"text": gettext("موعد للمريض %(name)s") % {"name": appointment.patient.full_name}, "when": appointment.created_at})
        status_segments = self._status_segments(doctor_appointments, Appointment)
        return {
            "doctor_profile_missing": False,
            "doctor_total_patients": doctor_appointments.order_by().values("patient_id").distinct().count(),
            "doctor_pending_followups": FollowUp.objects.filter(visit__doctor=doctor, status=FollowUpStatus.PENDING).count(),
            "doctor_daily_appointments": self._daily_series(
                doctor_appointments.exclude(status=AppointmentStatus.CANCELLED), today
            ),
            "todays_appointments": doctor_appointments.filter(date=today, status__in=ACTIVE_APPOINTMENT_STATUSES).count(),
            "upcoming_appointments": doctor_appointments.filter(date__gte=today, status__in=ACTIVE_APPOINTMENT_STATUSES).order_by("date", "start_time")[:8],
            "recent_visits": recent_visits,
            "open_referrals": Referral.objects.filter(target_doctor=doctor).exclude(status__in=[ReferralStatus.CLOSED, ReferralStatus.DECLINED, ReferralStatus.CANCELLED]).count(),
            "doctor_completion_rate": ch.completion_rate(completed_recent, recent_appointment_scope.count()),
            "role_daily_series": self._daily_series(doctor_appointments.exclude(status=AppointmentStatus.CANCELLED), today),
            "role_trend_title": gettext("مواعيدي خلال آخر 7 أيام"),
            "role_status_segments": status_segments,
            "role_status_total": sum(segment["count"] for segment in status_segments),
            "role_status_title": gettext("توزيع حالات المواعيد"),
            "role_donut_unit": gettext("موعد"),
            "role_activity_items": self._activity(items),
        }

    def _front_desk_stats(self, today):

        appointments = scope_current(Appointment.objects.select_related("patient", "clinic", "doctor__user"))
        recent_start = today - timedelta(days=29)
        period = appointments.filter(date__range=(recent_start, today)).exclude(status__in=[AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW])
        completed = period.filter(status=AppointmentStatus.COMPLETED).count()
        items = []
        for row in scope_patients_current(Patient.objects.all()).order_by("-created_at")[:5]:
            items.append({"text": gettext("تسجيل مريض: %(name)s") % {"name": row.full_name}, "when": row.created_at})
        for row in appointments.order_by("-created_at")[:8]:
            items.append({"text": gettext("حجز موعد للمريض %(name)s") % {"name": row.patient.full_name}, "when": row.created_at})
        segments = self._status_segments(appointments, Appointment)
        return {
            "todays_appointments": appointments.filter(date=today, status__in=ACTIVE_APPOINTMENT_STATUSES).count(),
            "total_patients": Patient.objects.count(),
            "reception_completion_rate": ch.completion_rate(completed, period.count()),
            "reception_week_appointments": appointments.filter(date__range=(today - timedelta(days=6), today)).count(),
            "role_daily_series": self._daily_series(appointments, today),
            "role_trend_title": gettext("المواعيد خلال آخر 7 أيام"),
            "role_status_segments": segments,
            "role_status_total": sum(segment["count"] for segment in segments),
            "role_status_title": gettext("توزيع حالات المواعيد"),
            "role_donut_unit": gettext("موعد"),
            "role_activity_items": self._activity(items),
        }

    def _nurse_stats(self, user, today):
        """Only appointments in clinics assigned to this nurse are queried."""
        nurse = getattr(user, "nurse_profile", None)
        if nurse is None:
            return {
                "nurse_profile_missing": True, "todays_appointments": 0,
                "upcoming_appointments": [], "clinic_count": 0, "patients_today": 0,
                "nurse_completion_rate": 0, "role_daily_series": ch.build_line_series([]),
                "role_status_segments": [], "role_status_total": 0, "role_activity_items": [],
            }
        clinic_ids = nurse.clinics.values_list("id", flat=True)
        appointments = Appointment.objects.filter(clinic_id__in=clinic_ids).select_related("patient", "doctor__user", "clinic")
        recent_start = today - timedelta(days=29)
        period = appointments.filter(date__range=(recent_start, today)).exclude(status__in=[AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW])
        completed = period.filter(status=AppointmentStatus.COMPLETED).count()
        items = [
            {"text": gettext("موعد في %(clinic)s للمريض %(name)s") % {"clinic": row.clinic.name, "name": row.patient.full_name}, "when": row.created_at}
            for row in appointments.order_by("-created_at")[:8]
        ]
        segments = self._status_segments(appointments, Appointment)
        return {
            "nurse_profile_missing": False,
            "clinic_count": nurse.clinics.count(),
            "todays_appointments": appointments.filter(date=today, status__in=ACTIVE_APPOINTMENT_STATUSES).count(),
            "upcoming_appointments": appointments.filter(date__gte=today, status__in=ACTIVE_APPOINTMENT_STATUSES).order_by("date", "start_time")[:10],
            "patients_today": appointments.filter(date=today, status__in=ACTIVE_APPOINTMENT_STATUSES).values("patient_id").distinct().count(),
            "nurse_completion_rate": ch.completion_rate(completed, period.count()),
            "role_daily_series": self._daily_series(appointments, today),
            "role_trend_title": gettext("مواعيد العيادات خلال آخر 7 أيام"),
            "role_status_segments": segments,
            "role_status_total": sum(segment["count"] for segment in segments),
            "role_status_title": gettext("توزيع حالات المواعيد في عياداتك"),
            "role_donut_unit": gettext("موعد"),
            "role_activity_items": self._activity(items),
        }

    def _accountant_stats(self, today=None):
        """Read-only financial indicators for ACCOUNTANT, whose billing views are global by design."""
        today = today or timezone.localdate()

        active_invoices = scope_current(Invoice.objects.exclude(status=InvoiceStatus.CANCELLED))
        valid_payments = Payment.objects.filter(is_voided=False, invoice__in=active_invoices)
        expression = ExpressionWrapper(F("quantity") * F("unit_price"), output_field=DecimalField(max_digits=14, decimal_places=2))
        billed = InvoiceItem.objects.filter(invoice__in=active_invoices).aggregate(total=Sum(expression))["total"] or Decimal("0.00")
        collected = valid_payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        segments = self._status_segments(active_invoices, Invoice)
        items = []
        for payment in valid_payments.select_related("invoice__patient").order_by("-paid_at")[:8]:
            items.append({"text": gettext("تحصيل %(amount)s من فاتورة المريض %(name)s") % {"amount": payment.amount, "name": payment.invoice.patient.full_name}, "when": payment.paid_at})
        for invoice in active_invoices.select_related("patient").order_by("-created_at")[:8]:
            items.append({"text": gettext("إصدار فاتورة للمريض %(name)s") % {"name": invoice.patient.full_name}, "when": invoice.created_at})
        return {
            "unpaid_invoices_count": scope_current(Invoice.objects.exclude(status=InvoiceStatus.PAID)).count(),
            "accountant_paid_invoices_count": active_invoices.filter(status=InvoiceStatus.PAID).count(),
            "accountant_collection_rate": ch.completion_rate(collected, billed),
            "accountant_collected_total": collected,
            "accountant_billed_total": billed,
            "accountant_outstanding_balance": billed - collected,
            "role_daily_series": self._daily_series(valid_payments, today, date_field="paid_at", datetime_field=True),
            "role_trend_title": gettext("التحصيل خلال آخر 7 أيام"),
            "role_status_segments": segments,
            "role_status_total": sum(segment["count"] for segment in segments),
            "role_status_title": gettext("توزيع حالات الفواتير"),
            "role_donut_unit": gettext("فاتورة"),
            "role_activity_items": self._activity(items),
        }

    def _laboratory_stats(self, today=None):
        today = today or timezone.localdate()

        orders = scope_current(LabOrder.objects.exclude(status=LabOrder.Status.CANCELLED)).select_related("patient")
        recent_start = today - timedelta(days=29)
        period = orders.filter(created_at__date__range=(recent_start, today))
        completed = period.filter(status=LabOrder.Status.COMPLETED).count()
        segments = self._status_segments(orders, LabOrder)
        items = [
            {"text": gettext("طلب مختبر للمريض %(name)s") % {"name": row.patient.full_name}, "when": row.created_at}
            for row in orders.order_by("-created_at")[:8]
        ]
        return {
            "lab_pending_orders": orders.exclude(status=LabOrder.Status.COMPLETED).count(),
            "lab_unverified_results": scope_current(LabOrder.objects.filter(items__status="RESULTED")).distinct().count(),
            "lab_completion_rate": ch.completion_rate(completed, period.count()),
            "role_daily_series": self._daily_series(orders, today, date_field="created_at", datetime_field=True),
            "role_trend_title": gettext("طلبات المختبر خلال آخر 7 أيام"),
            "role_status_segments": segments,
            "role_status_total": sum(segment["count"] for segment in segments),
            "role_status_title": gettext("توزيع حالات طلبات المختبر"),
            "role_donut_unit": gettext("طلب"),
            "role_activity_items": self._activity(items),
        }

    def _followup_staff_stats(self, today):

        followups = scope_current(FollowUp.objects.select_related("patient"))
        overdue = followups.filter(status=FollowUpStatus.PENDING, scheduled_date__lt=today).count()
        due_today = followups.filter(status=FollowUpStatus.PENDING, scheduled_date=today).count()
        recent_start = today - timedelta(days=29)
        period = followups.filter(scheduled_date__range=(recent_start, today))
        done = period.filter(status=FollowUpStatus.DONE).count()
        segments = self._status_segments(followups, FollowUp)
        items = [
            {"text": gettext("متابعة للمريض %(name)s بتاريخ %(date)s") % {"name": row.patient.full_name, "date": row.scheduled_date}, "when": row.created_at}
            for row in followups.order_by("-created_at")[:10]
        ]
        return {
            "overdue_followups": overdue,
            "todays_followups": due_today,
            "followup_completion_rate": ch.completion_rate(done, period.count()),
            "role_daily_series": self._daily_series(followups, today, date_field="scheduled_date"),
            "role_trend_title": gettext("المتابعات المجدولة خلال آخر 7 أيام"),
            "role_status_segments": segments,
            "role_status_total": sum(segment["count"] for segment in segments),
            "role_status_title": gettext("توزيع حالات المتابعة"),
            "role_donut_unit": gettext("متابعة"),
            "role_activity_items": self._activity(items),
        }


class AuditLogView(CsvExportMixin, RoleRequiredMixin, LoginRequiredMixin, ListView):
    """سجل النشاط (AuditLog) للمدير فقط: فلترة بالإجراء/النموذج/المستخدم/التاريخ/نص، وتصدير CSV."""

    allowed_roles = [UserRole.ADMIN]
    template_name = "dashboard/audit_log.html"
    context_object_name = "entries"
    paginate_by = 50
    export_filename = "audit-log"
    export_model_name = "AuditLog"
    export_select_related = ("performed_by",)
    export_columns = (
        (_("التاريخ"), lambda e: e.created_at.strftime("%Y-%m-%d %H:%M")),
        (_("المستخدم"), lambda e: e.performed_by.username if e.performed_by else ""),
        (_("الإجراء"), lambda e: e.get_action_display()),
        (_("النموذج"), lambda e: e.model_name),
        (_("المعرّف"), lambda e: e.object_id),
        (_("عنوان IP"), lambda e: e.ip_address or ""),
        (_("التفاصيل"), lambda e: e.details),
    )

    def get_queryset(self):
        from medical_records.models import AuditLog

        qs = AuditLog.objects.select_related("performed_by").order_by("-created_at")
        from core.branches import allowed_branches, user_is_branch_manager

        if user_is_branch_manager(self.request.user):
            # مدير الفرع: أحداث موظفي فرعه فقط (لا أحداث مدير النظام ولا الفروع الأخرى)
            ids = [b.pk for b in allowed_branches(self.request.user)]
            qs = qs.filter(
                Q(performed_by__branches__in=ids) & ~Q(performed_by__role=UserRole.ADMIN) | Q(performed_by=self.request.user)
            ).distinct()
        params = self.request.GET
        if params.get("action") in AuditLog.Action.values:
            qs = qs.filter(action=params["action"])
        if params.get("model"):
            qs = qs.filter(model_name=params["model"])
        if params.get("user", "").strip():
            qs = qs.filter(performed_by__username__icontains=params["user"].strip())
        if params.get("date_from"):
            qs = qs.filter(created_at__date__gte=params["date_from"]) if _valid_date(params["date_from"]) else qs
        if params.get("date_to"):
            qs = qs.filter(created_at__date__lte=params["date_to"]) if _valid_date(params["date_to"]) else qs
        query = params.get("q", "").strip()
        if query:
            qs = qs.filter(Q(details__icontains=query) | Q(object_id__icontains=query) | Q(model_name__icontains=query))
        return qs

    def get_context_data(self, **kwargs):
        from medical_records.models import AuditLog

        context = super().get_context_data(**kwargs)
        context["actions"] = AuditLog.Action.choices
        context["model_names"] = list(AuditLog.objects.order_by().values_list("model_name", flat=True).distinct()[:100])
        return context


def _valid_date(value):
    from datetime import date

    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


class GlobalSearchView(LoginRequiredMixin, TemplateView):
    """بحث عام من مربع واحد؛ كل قسم يظهر فقط للأدوار المسموح لها بالوصول لبياناته (نفس صلاحيات صفحاته)."""

    template_name = "dashboard/search.html"
    LIMIT = 8

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = self.request.GET.get("q", "").strip()
        role = getattr(self.request.user, "role", None)
        context["query"] = query
        context["too_short"] = bool(query) and len(query) < 2
        results = {"patients": [], "invoices": [], "medications": []}
        if len(query) >= 2:
            if role in (UserRole.ADMIN, UserRole.RECEPTIONIST):
                from core.branches import scope_patients

                results["patients"] = list(
                    scope_patients(Patient.objects.filter(
                        Q(full_name__icontains=query) | Q(medical_number__icontains=query) | Q(phone__icontains=query)
                    ), self.request).order_by("full_name")[: self.LIMIT]
                )
            if role in (UserRole.ADMIN, UserRole.ACCOUNTANT):
                from billing.models import Invoice

                invoice_filter = Q(patient__full_name__icontains=query)
                if query.isdigit():
                    invoice_filter |= Q(pk=int(query))
                from core.branches import scope

                results["invoices"] = list(
                    scope(Invoice.objects.filter(invoice_filter), self.request).select_related("patient").order_by("-created_at")[: self.LIMIT]
                )
            if role in (UserRole.ADMIN, UserRole.PHARMACIST):
                from pharmacy.models import Medication

                results["medications"] = list(
                    Medication.objects.filter(is_active=True).filter(Q(name__icontains=query) | Q(code__icontains=query) | Q(generic_name__icontains=query))[: self.LIMIT]
                )
        context["results"] = results
        context["has_results"] = any(results.values())
        return context



def _month_bounds(day):
    """(أول الشهر، أول الشهر التالي) للتاريخ المعطى."""
    start = day.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start, nxt


def build_period_report(start, end):
    """إحصاءات فترة [start, end) — تُستخدم في المقارنة الشهرية وفي التقرير المطبوع."""

    appts = scope_current(Appointment.objects.filter(date__gte=start, date__lt=end))
    collected = scope_by(Payment.objects.all(), "invoice__branch").filter(
        is_voided=False, paid_at__date__gte=start, paid_at__date__lt=end
    ).exclude(invoice__status=InvoiceStatus.CANCELLED).aggregate(t=Sum("amount"))["t"] or Decimal("0.00")
    return {
        "new_patients": scope_patients_current(Patient.objects.filter(created_at__date__gte=start, created_at__date__lt=end)).count(),
        "appointments": appts.exclude(status__in=[AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW]).count(),
        "completed": appts.filter(status=AppointmentStatus.COMPLETED).count(),
        "cancelled": appts.filter(status=AppointmentStatus.CANCELLED).count(),
        "no_show": appts.filter(status=AppointmentStatus.NO_SHOW).count(),
        "visits": scope_current(Visit.objects.filter(created_at__date__gte=start, created_at__date__lt=end)).count(),
        "lab_orders": scope_current(LabOrder.objects.filter(created_at__date__gte=start, created_at__date__lt=end)).count(),
        "invoices": scope_current(Invoice.objects.filter(created_at__date__gte=start, created_at__date__lt=end)).exclude(status=InvoiceStatus.CANCELLED).count(),
        "collected": collected,
    }


def _change_pct(current, previous):
    if not previous:
        return None
    return round((current - previous) * 100 / previous)


class ReportsView(RoleRequiredMixin, LoginRequiredMixin, TemplateView):
    """مقارنة الشهر الحالي بالسابق + الأطباء الأكثر ازدحاماً + ساعات الذروة (آخر 30 يوماً)."""

    allowed_roles = [UserRole.ADMIN, UserRole.ACCOUNTANT]
    template_name = "dashboard/reports.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        cur_start, cur_end = _month_bounds(today)
        prev_start, _prev_end = _month_bounds(cur_start - timedelta(days=1))
        cur, prev = build_period_report(cur_start, cur_end), build_period_report(prev_start, cur_start)
        labels = [
            ("new_patients", _("مرضى جدد")), ("appointments", _("مواعيد")), ("completed", _("مواعيد مكتملة")),
            ("visits", _("زيارات")), ("lab_orders", _("طلبات مخبرية")), ("invoices", _("فواتير")), ("collected", _("المحصّل")),
        ]
        context["comparison"] = [
            {"label": label, "current": cur[key], "previous": prev[key], "change": _change_pct(cur[key], prev[key])}
            for key, label in labels
        ]
        since = today - timedelta(days=30)
        context["busiest"] = list(
            scope_current(Appointment.objects.filter(date__gte=since, status=AppointmentStatus.COMPLETED))
            .values("doctor", "doctor__user__first_name", "doctor__user__last_name", "doctor__user__username")
            .annotate(total=Count("id")).order_by("-total")[:5]
        )
        hours = {}
        for start_time in scope_current(Appointment.objects.filter(date__gte=since)).exclude(
            status__in=[AppointmentStatus.CANCELLED, AppointmentStatus.NO_SHOW]
        ).values_list("start_time", flat=True):
            hours[start_time.hour] = hours.get(start_time.hour, 0) + 1
        peak = sorted(hours.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        top = peak[0][1] if peak else 1
        context["peak_hours"] = [{"hour": f"{h:02d}:00", "count": c, "pct": round(c * 100 / top)} for h, c in peak]
        from appointments.models import VisitFeedback
        from django.db.models import Avg
        fb = scope_by(VisitFeedback.objects.filter(appointment__date__gte=today - timedelta(days=90)), "appointment__branch").aggregate(avg=Avg("rating"), n=Count("id"))
        context["satisfaction"] = {"avg": round(fb["avg"], 1) if fb["avg"] else None, "count": fb["n"]}
        context["today"] = today
        context["month_value"] = today.strftime("%Y-%m")
        return context


def _valid_month(value):
    from datetime import datetime
    try:
        return datetime.strptime(value or "", "%Y-%m").date()
    except ValueError:
        return None


class PrintReportView(RoleRequiredMixin, LoginRequiredMixin, TemplateView):
    """تقرير يومي (?date=YYYY-MM-DD) أو شهري (?month=YYYY-MM) قابل للطباعة."""

    allowed_roles = [UserRole.ADMIN, UserRole.ACCOUNTANT]
    template_name = "dashboard/report_print.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        month = _valid_month(self.request.GET.get("month"))
        if month:
            start, end = _month_bounds(month)
            context["period_label"] = month.strftime("%Y-%m")
            context["kind"] = "month"
        else:
            day = _valid_date(self.request.GET.get("date")) or timezone.localdate()
            start, end = day, day + timedelta(days=1)
            context["period_label"] = day.isoformat()
            context["kind"] = "day"
        report = build_period_report(start, end)
        context["rows"] = [
            (_("مرضى جدد"), report["new_patients"]), (_("مواعيد (غير ملغاة)"), report["appointments"]),
            (_("مواعيد مكتملة"), report["completed"]), (_("مواعيد ملغاة"), report["cancelled"]),
            (_("لم يحضر"), report["no_show"]), (_("زيارات"), report["visits"]),
            (_("طلبات مخبرية"), report["lab_orders"]), (_("فواتير"), report["invoices"]),
            (_("المبلغ المحصّل"), report["collected"]),
        ]
        return context



class ClinicSettingsView(RoleRequiredMixin, LoginRequiredMixin, TemplateView):
    """هوية الفرع الحالي: الاسم والشعار والتواصل. لكل فرع هويته المستقلة (يعدّلها مدير الفرع أو مدير النظام)."""

    allowed_roles = [UserRole.ADMIN]
    template_name = "dashboard/clinic_settings.html"

    def get_context_data(self, **kwargs):
        from .forms import ClinicProfileForm
        from core.models import ClinicProfile
        context = super().get_context_data(**kwargs)
        from core.branches import write_branch

        branch = write_branch(self.request)
        context["form"] = kwargs.get("form") or ClinicProfileForm(instance=ClinicProfile.load(branch))
        context["identity_branch"] = branch
        return context

    def post(self, request, *args, **kwargs):
        from django.contrib import messages
        from django.shortcuts import redirect
        from .forms import ClinicProfileForm
        from core.models import ClinicProfile
        from medical_records.models import AuditLog
        from core.branches import write_branch

        profile = ClinicProfile.load(write_branch(request))
        form = ClinicProfileForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            form.save()
            AuditLog.objects.create(model_name="ClinicProfile", object_id=str(profile.pk), action=AuditLog.Action.UPDATE,
                                    performed_by=request.user, details=gettext("تعديل هوية المركز"))
            messages.success(request, gettext("تم حفظ هوية المركز."))
            return redirect("dashboard:clinic_settings")
        return self.render_to_response(self.get_context_data(form=form))


class RolePermissionsView(RoleRequiredMixin, LoginRequiredMixin, TemplateView):
    """مدير الفرع: صلاحيات أدوار موظفي فرعه فقط (لا تؤثر على فرع آخر).
    مدير النظام: ما يراه ويفعله كل مدير فرع (صلاحيات مدراء الفروع فقط)."""

    allowed_roles = [UserRole.ADMIN]

    def _is_manager(self):
        from core.branches import user_is_branch_manager

        return user_is_branch_manager(self.request.user)

    def get_template_names(self):
        return ["dashboard/role_permissions.html" if self._is_manager() else "dashboard/manager_permissions.html"]

    def _branch(self):
        from core.branches import write_branch

        return write_branch(self.request)

    def get_context_data(self, **kwargs):
        from core import permissions as perms

        context = super().get_context_data(**kwargs)
        if not self._is_manager():
            from accounts.models import User

            managers = list(User.objects.filter(role=UserRole.ADMIN, is_branch_manager=True, is_superuser=False)
                            .prefetch_related("branches").order_by("username"))
            denied = {m.pk: set(perms._manager_denials(m.pk)) for m in managers}
            rows = []
            for key, label in perms.MANAGER_FEATURES:
                rows.append({"label": label, "cells": [
                    {"name": f"mgr__{m.pk}__{key}", "checked": key not in denied[m.pk], "manager": m} for m in managers
                ]})
            context.update(rows=rows, managers=managers)
            return context
        branch = self._branch()
        overrides = perms.get_overrides(branch.pk)
        rows = []
        for module, module_label in perms.MODULES:
            cells = []
            for role, role_label in perms.CUSTOMIZABLE_ROLES:
                current = overrides.get((role, module))
                cells.append({
                    "name": f"acc__{role}__{module}",
                    "role_label": role_label,
                    "default": perms.default_level(role, module) or "none",
                    "value": "" if current is None else ("allow" if current else "deny"),
                })
            rows.append({"label": module_label, "cells": cells})
        context.update(rows=rows, roles=perms.CUSTOMIZABLE_ROLES, identity_branch=branch)
        return context

    def post(self, request, *args, **kwargs):
        if not self._is_manager():
            return self._post_managers(request)
        from django.contrib import messages
        from django.db import transaction
        from django.db.models import Q
        from core import permissions as perms
        from core.models import RoleModuleAccess
        from medical_records.models import AuditLog

        branch = self._branch()
        scope_q = Q(branch=branch) | (Q(branch__isnull=True) if branch.is_main else Q(pk__in=[]))
        existing = {(r.role, r.module): r for r in RoleModuleAccess.objects.filter(scope_q).order_by("-branch_id")}
        changes = []
        with transaction.atomic():
            for role in perms.ROLE_KEYS:
                for module in perms.MODULE_KEYS:
                    value = request.POST.get(f"acc__{role}__{module}", "")
                    if value not in ("", "allow", "deny"):
                        value = ""
                    row = existing.get((role, module))
                    before = "" if row is None else ("allow" if row.allowed else "deny")
                    if value == before:
                        continue
                    if value == "":
                        row.delete()
                    elif row is None:
                        RoleModuleAccess.objects.create(role=role, module=module, allowed=value == "allow", branch=branch)
                    else:
                        row.allowed = value == "allow"
                        row.branch = branch
                        row.save(update_fields=["allowed", "branch", "updated_at"])
                    changes.append(f"{role}/{module}: {before or 'default'} -> {value or 'default'}")
            if changes:
                AuditLog.objects.create(
                    model_name="RoleModuleAccess", object_id=str(branch.pk), action=AuditLog.Action.UPDATE,
                    performed_by=request.user, details=(gettext("تعديل صلاحيات الوحدات") + ": " + "; ".join(changes))[:2000],
                )
        perms.clear_cache(branch.pk)
        messages.success(request, gettext("تم حفظ الصلاحيات (%(n)s تعديل).") % {"n": len(changes)} if changes else gettext("لا توجد تعديلات."))
        return redirect("dashboard:role_permissions")

    def _post_managers(self, request):
        from django.contrib import messages
        from django.db import transaction
        from accounts.models import ManagerAccess, User
        from core import permissions as perms
        from medical_records.models import AuditLog

        managers = list(User.objects.filter(role=UserRole.ADMIN, is_branch_manager=True, is_superuser=False))
        changes = []
        with transaction.atomic():
            for manager in managers:
                before = set(ManagerAccess.objects.filter(user=manager, allowed=False).values_list("feature", flat=True))
                after = {key for key in perms.MANAGER_FEATURE_KEYS if request.POST.get(f"mgr__{manager.pk}__{key}") != "on"}
                if before == after:
                    continue
                ManagerAccess.objects.filter(user=manager).delete()
                ManagerAccess.objects.bulk_create([ManagerAccess(user=manager, feature=key, allowed=False) for key in sorted(after)])
                perms.clear_manager_cache(manager.pk)
                changes.append(f"{manager.username}: -{','.join(sorted(after - before)) or '0'} +{','.join(sorted(before - after)) or '0'}")
            if changes:
                AuditLog.objects.create(
                    model_name="ManagerAccess", object_id="0", action=AuditLog.Action.UPDATE, performed_by=request.user,
                    details=(gettext("تعديل صلاحيات مدراء الفروع") + ": " + "; ".join(changes))[:2000],
                )
        messages.success(request, gettext("تم حفظ صلاحيات مدراء الفروع (%(n)s مدير).") % {"n": len(changes)} if changes else gettext("لا توجد تعديلات."))
        return redirect("dashboard:role_permissions")


class SwitchBranchView(LoginRequiredMixin, View):
    """تبديل الفرع النشط (POST). يُقبل فقط ما هو ضمن الفروع المسموحة للمستخدم."""

    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        from django.shortcuts import redirect
        from django.utils.http import url_has_allowed_host_and_scheme
        from core.branches import SESSION_KEY, allowed_branches, user_is_branch_admin

        value = request.POST.get("branch", "")
        allowed = allowed_branches(request.user, getattr(request, "hospital", None))
        if value == "all" and user_is_branch_admin(request.user):
            request.session[SESSION_KEY] = "all"
        elif value.isdigit() and int(value) in {b.pk for b in allowed}:
            request.session[SESSION_KEY] = int(value)
        nxt = request.POST.get("next", "")
        if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            nxt = reverse("dashboard:home")
        return redirect(nxt)


class _SystemAdminOnly(LoginRequiredMixin):
    """صفحات مدير النظام وحده (ليست لمدراء الفروع)."""

    def dispatch(self, request, *args, **kwargs):
        from django.core.exceptions import PermissionDenied
        from core.branches import user_is_branch_admin

        if request.user.is_authenticated and not user_is_branch_admin(request.user):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class HospitalListView(_SystemAdminOnly, TemplateView):
    """المستشفيات مجمّعة بالمحافظات مع المدير الأساسي لكل مستشفى (مالك المنصة فقط)."""

    template_name = "dashboard/hospital_list.html"

    def get_context_data(self, **kwargs):
        from core.models import SYRIA_GOVERNORATES, Hospital
        from tenancy.models import HospitalMembership, MembershipRole

        context = super().get_context_data(**kwargs)
        managers = {}
        for m in HospitalMembership.objects.filter(role=MembershipRole.PRIMARY).select_related("user"):
            managers.setdefault(m.hospital_id, []).append(m.user)
        groups = []
        known = dict(SYRIA_GOVERNORATES)
        hospitals = list(Hospital.objects.order_by("name"))
        for key, label in list(SYRIA_GOVERNORATES) + [("", "")]:
            rows = [
                {"hospital": h, "managers": managers.get(h.pk, [])}
                for h in hospitals if h.governorate == key or (key == "" and h.governorate not in known)
            ]
            if rows or key:
                groups.append({"key": key, "label": label, "rows": rows, "count": len(rows)})
        context["groups"] = [g for g in groups if g["rows"]]
        context["empty_governorates"] = [g["label"] for g in groups if not g["rows"] and g["key"]]
        context["hospital_total"] = len(hospitals)
        return context


class HospitalSaveView(_SystemAdminOnly, View):
    """تعديل بيانات مستشفى قائم فقط. الإنشاء حصراً عبر معالج لوحة المنصة (5 خطوات) كي لا يوجد مستشفى بلا مدير أساسي وفرع رئيسي واشتراك."""

    template_name = "dashboard/hospital_form.html"

    def _object(self, pk):
        from django.shortcuts import get_object_or_404
        from core.models import Hospital

        return get_object_or_404(Hospital, pk=pk)

    def _render(self, request, form, obj):
        from django.shortcuts import render

        return render(request, self.template_name, {"form": form, "object": obj})

    def get(self, request, pk=None):
        from .forms import HospitalForm

        if pk is None:
            return redirect("platform_console:wizard", step=1)
        obj = self._object(pk)
        return self._render(request, HospitalForm(instance=obj), obj)

    def post(self, request, pk=None):
        from django.contrib import messages
        from .forms import HospitalForm

        if pk is None:  # لا إنشاء من هذا المسار أبداً
            messages.error(request, gettext("إنشاء المستشفى يتم من معالج لوحة المنصة فقط."))
            return redirect("platform_console:wizard", step=1)
        obj = self._object(pk)
        form = HospitalForm(request.POST, instance=obj)
        if not form.is_valid():
            return self._render(request, form, obj)
        form.save()
        messages.success(request, gettext("تم حفظ المشفى."))
        return redirect("dashboard:hospital_list")
