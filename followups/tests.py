"""
اختبارات تطبيق followups. تحذير معتاد: مكتوبة، غير مُشغَّلة فعلياً.
تُشغَّل عبر: python manage.py test followups
"""
import datetime

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User, UserRole
from patients.models import Patient

from .forms import FollowUpOutcomeForm
from .models import FollowUp, FollowUpStatus


class FollowUpModelTests(TestCase):
    def setUp(self):
        self.patient = Patient.objects.create(
            full_name="مريض متابعة", birth_date=datetime.date(1980, 1, 1), gender="MALE", phone="0511"
        )

    def test_is_overdue_true_for_past_pending_followup(self):
        followup = FollowUp.objects.create(
            patient=self.patient,
            scheduled_date=timezone.now().date() - datetime.timedelta(days=5),
            status=FollowUpStatus.PENDING,
        )
        self.assertTrue(followup.is_overdue)

    def test_is_overdue_false_for_future_pending_followup(self):
        followup = FollowUp.objects.create(
            patient=self.patient,
            scheduled_date=timezone.now().date() + datetime.timedelta(days=5),
            status=FollowUpStatus.PENDING,
        )
        self.assertFalse(followup.is_overdue)

    def test_is_overdue_false_for_past_done_followup(self):
        """متابعة ماضية لكن DONE بالفعل ليست متأخرة — فات أوانها لكنها أُنجزت."""
        followup = FollowUp.objects.create(
            patient=self.patient,
            scheduled_date=timezone.now().date() - datetime.timedelta(days=5),
            status=FollowUpStatus.DONE,
        )
        self.assertFalse(followup.is_overdue)


class FollowUpOutcomeFormTests(TestCase):
    def test_missed_status_requires_no_show_reason(self):
        form = FollowUpOutcomeForm(data={"status": FollowUpStatus.MISSED, "outcome": "", "adherence_note": "", "no_show_reason": ""})
        self.assertFalse(form.is_valid())

    def test_missed_status_with_reason_is_valid(self):
        form = FollowUpOutcomeForm(
            data={"status": FollowUpStatus.MISSED, "outcome": "", "adherence_note": "", "no_show_reason": "لم يتمكن من الحضور"}
        )
        self.assertTrue(form.is_valid())

    def test_done_status_does_not_require_no_show_reason(self):
        form = FollowUpOutcomeForm(
            data={"status": FollowUpStatus.DONE, "outcome": "تحسُّن ملحوظ", "adherence_note": "", "no_show_reason": ""}
        )
        self.assertTrue(form.is_valid())


class FollowUpViewsPermissionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.receptionist = User.objects.create_user(
            username="rec_fu", password="Pass123!", role=UserRole.RECEPTIONIST
        )
        self.followup_staff = User.objects.create_user(
            username="fu_staff", password="Pass123!", role=UserRole.FOLLOWUP_STAFF
        )
        self.patient = Patient.objects.create(
            full_name="مريض صلاحيات", birth_date=datetime.date(1975, 1, 1), gender="FEMALE", phone="0522"
        )
        self.followup = FollowUp.objects.create(
            patient=self.patient, scheduled_date=timezone.now().date()
        )

    def test_receptionist_can_schedule_followup(self):
        self.client.login(username="rec_fu", password="Pass123!")
        response = self.client.get(
            reverse("followups:followup_add", kwargs={"patient_pk": self.patient.pk})
        )
        self.assertEqual(response.status_code, 200)

    def test_receptionist_cannot_record_outcome(self):
        """
        جوهر الاختبار: يتحقق من التمييز الدقيق الذي وثّقته في
        views.py (الدورة 63) — RECEPTIONIST يُجدوِل لكن لا يُسجِّل نتيجة.
        """
        self.client.login(username="rec_fu", password="Pass123!")
        response = self.client.get(reverse("followups:followup_outcome", kwargs={"pk": self.followup.pk}))
        self.assertEqual(response.status_code, 403)

    def test_followup_staff_can_record_outcome(self):
        self.client.login(username="fu_staff", password="Pass123!")
        response = self.client.get(reverse("followups:followup_outcome", kwargs={"pk": self.followup.pk}))
        self.assertEqual(response.status_code, 200)


class FollowUpSchedulingAuditTests(TestCase):
    def test_scheduling_view_creates_audit_log(self):
        from medical_records.models import AuditLog
        staff = User.objects.create_user(username="fu_audit_staff", password="Pass123!", role=UserRole.FOLLOWUP_STAFF)
        patient = Patient.objects.create(full_name="مريض تدقيق متابعة", birth_date=datetime.date(1988, 1, 1), gender="MALE", phone="0533")
        self.client.force_login(staff)
        response = self.client.post(
            reverse("followups:followup_add", kwargs={"patient_pk": patient.pk}),
            {"visit": "", "scheduled_date": (timezone.now().date() + datetime.timedelta(days=7)).isoformat(), "treatment_plan_reference": "مراجعة بعد أسبوع"},
        )
        self.assertEqual(response.status_code, 302)
        followup = FollowUp.objects.get(patient=patient)
        self.assertTrue(AuditLog.objects.filter(model_name="FollowUp", object_id=str(followup.pk), action=AuditLog.Action.CREATE, performed_by=staff).exists())
