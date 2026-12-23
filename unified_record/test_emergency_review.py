import datetime

from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings, tag
from django.urls import reverse

from accounts.models import UserRole
from core.test_strict_isolation import make_staff
from core.test_utils import make_hospital
from patients.models import Patient
from unified_record import services
from unified_record.models import BreakGlassLog


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False, MCMS_UNIFIED_RECORD_SHARING_ENABLED=True)
class EmergencyReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ha, cls.ba = make_hospital()
        cls.hb, cls.bb = make_hospital()
        cls.mgr_a = make_staff("er_mgr_a", UserRole.ADMIN, cls.ha, cls.ba, manager=True)
        cls.mgr_b = make_staff("er_mgr_b", UserRole.ADMIN, cls.hb, cls.bb, manager=True)
        cls.doc_a = make_staff("er_doc_a", UserRole.DOCTOR, cls.ha, cls.ba)
        cls.p = Patient.objects.create(full_name="مريض طوارئ", birth_date=datetime.date(1990, 1, 1), gender="MALE",
                                       phone="0933000001", hospital=cls.ha, branch=cls.ba)

    def _open(self):
        return services.open_break_glass(patient=self.p, reason="حالة طارئة تستوجب الاطلاع على السجل الكامل", actor=self.doc_a)

    def test_review_is_logged_with_reviewer(self):
        event = self._open()
        services.review_break_glass(event, self.mgr_a)
        event.refresh_from_db()
        self.assertEqual(event.reviewed_by, self.mgr_a)
        self.assertTrue(BreakGlassLog.objects.filter(event=event, action="REVIEWED", actor=self.mgr_a).exists())

    def test_doctor_and_foreign_manager_cannot_review(self):
        event = self._open()
        with self.assertRaises(PermissionDenied):
            services.review_break_glass(event, self.doc_a)
        with self.assertRaises(PermissionDenied):
            services.review_break_glass(event, self.mgr_b)
        event.refresh_from_db()
        self.assertIsNone(event.reviewed_at)

    def test_review_is_idempotent_single_log(self):
        event = self._open()
        services.review_break_glass(event, self.mgr_a)
        services.review_break_glass(event, self.mgr_a)
        self.assertEqual(BreakGlassLog.objects.filter(event=event, action="REVIEWED").count(), 1)

    def test_view_other_hospital_event_is_404_and_unchanged(self):
        event = self._open()
        self.client.force_login(self.mgr_b)
        resp = self.client.post(reverse("unified_record:emergency_review", args=[event.pk]))
        self.assertEqual(resp.status_code, 404)
        event.refresh_from_db()
        self.assertIsNone(event.reviewed_at)

    def test_list_shows_only_own_hospital(self):
        self._open()
        self.client.force_login(self.mgr_b)
        resp = self.client.get(reverse("unified_record:emergency_reviews"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context["events"]), 0)
        self.client.force_login(self.mgr_a)
        resp = self.client.get(reverse("unified_record:emergency_reviews"))
        self.assertEqual(len(resp.context["events"]), 1)

    def test_doctor_cannot_open_review_list(self):
        self.client.force_login(self.doc_a)
        self.assertIn(self.client.get(reverse("unified_record:emergency_reviews")).status_code, (302, 403, 404))
