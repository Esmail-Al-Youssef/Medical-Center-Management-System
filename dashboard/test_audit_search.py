"""اختبارات سجل النشاط والبحث العام وتصدير CSV (بيانات قليلة: مستخدمون فقط)."""
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from accounts.models import User, UserRole
from core.exports import safe_cell
from medical_records.models import AuditLog


class SafeCellTests(SimpleTestCase):
    def test_formula_injection_is_neutralised(self):
        for dangerous in ("=1+1", "+cmd", "-2", "@SUM(A1)"):
            self.assertTrue(safe_cell(dangerous).startswith("'"))
        self.assertEqual(safe_cell("عادي"), "عادي")
        self.assertEqual(safe_cell(None), "")
        self.assertEqual(safe_cell(5), "5")


class AuditSearchExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("aud_admin", password="Str0ng-Pass-9x!", role=UserRole.ADMIN)
        cls.doctor = User.objects.create_user("aud_doc", password="Str0ng-Pass-9x!", role=UserRole.DOCTOR)
        cls.reception = User.objects.create_user("aud_rec", password="Str0ng-Pass-9x!", role=UserRole.RECEPTIONIST)

    def test_audit_log_admin_only(self):
        url = reverse("dashboard:audit_log")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.doctor)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_audit_log_export_csv_and_is_itself_audited(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:audit_log"), {"export": "csv"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/csv"))
        self.assertTrue(response.content.startswith("﻿".encode("utf-8")))
        self.assertTrue(AuditLog.objects.filter(object_id="export", performed_by=self.admin).exists())

    def test_xlsx_export_is_a_valid_zip(self):
        import io
        import zipfile

        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:audit_log"), {"export": "xlsx"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertIn("xl/worksheets/sheet1.xml", archive.namelist())

    def test_patient_export_respects_roles(self):
        url = reverse("patients:patient_list")
        self.client.force_login(self.doctor)
        self.assertEqual(self.client.get(url, {"export": "csv"}).status_code, 403)
        self.client.force_login(self.reception)
        response = self.client.get(url, {"export": "csv"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])

    def test_global_search_requires_login_and_handles_short_query(self):
        url = reverse("dashboard:search")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.reception)
        self.assertEqual(self.client.get(url, {"q": "a"}).status_code, 200)
        self.assertEqual(self.client.get(url, {"q": "محمد"}).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_search_sections_follow_role(self):
        self.client.force_login(self.doctor)
        context = self.client.get(reverse("dashboard:search"), {"q": "test"}).context
        self.assertFalse(any(context["results"].values()))


class ReportsTests(TestCase):
    def setUp(self):
        from accounts.models import User, UserRole
        self.admin = User.objects.create_user("rep_admin", password="Str0ng-Pass-9x!", role=UserRole.ADMIN)
        self.rcp = User.objects.create_user("rep_rcp", password="Str0ng-Pass-9x!", role=UserRole.RECEPTIONIST)

    def test_reports_admin_ok(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("dashboard:reports")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:report_print")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:report_print") + "?month=2026-11").status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard:report_print") + "?date=garbage").status_code, 200)

    def test_reports_forbidden_for_reception(self):
        self.client.force_login(self.rcp)
        self.assertEqual(self.client.get(reverse("dashboard:reports")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:report_print")).status_code, 403)
