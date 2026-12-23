import json
import os
import tempfile
from io import StringIO

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase

from accounts.models import User, UserRole
from core.branches import main_branch
from core.models import Branch, Hospital
from patients.models import Patient


def _mk(username, role, **extra):
    user = User(username=username, role=role, is_active=True, **extra)
    user.set_unusable_password()
    user.save()
    return user


class HospitalPreflightReportTests(TestCase):
    """أمر تقرير ما قبل الترحيل: قراءة فقط، ويكشف الحالات التي تحتاج قراراً."""

    def setUp(self):
        cache.clear()
        self.main = main_branch()
        self.second = Branch.objects.create(hospital=Hospital.objects.get(name="مركز طبي"), name="فرع اختبار التقرير")
        self.sys_admin = _mk("pf_sys", UserRole.ADMIN)
        self.manager = _mk("pf_mgr", UserRole.ADMIN, is_branch_manager=True)
        self.manager.branches.add(self.second)
        self.unassigned = _mk("pf_unassigned", UserRole.RECEPTIONIST)
        self.multi = _mk("pf_multi", UserRole.NURSE)
        self.multi.branches.add(self.main, self.second)

    def _run(self, *args):
        out = StringIO()
        call_command("hospital_preflight_report", *args, stdout=out)
        return out.getvalue()

    def test_report_flags_staff_without_assignment_and_managers(self):
        text = self._run()
        self.assertIn("pf_unassigned", text)
        self.assertIn("pf_mgr", text)
        self.assertIn("بلا تعيين فروع", text)
        self.assertIn("بلا مدير أساسي", text)
        self.assertIn("هيكل المستشفيات", text)

    def test_report_is_read_only(self):
        before_users = User.objects.count()
        before_branches = Branch.objects.count()
        before_patients = Patient.objects.count()
        self._run()
        self.assertEqual(User.objects.count(), before_users)
        self.assertEqual(Branch.objects.count(), before_branches)
        self.assertEqual(Patient.objects.count(), before_patients)

    def test_json_output_has_reference_counts(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            self._run("--output", path)
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        finally:
            os.remove(path)
        self.assertIn("pf_unassigned", data["staff_without_branches"])
        self.assertIn("pf_multi", data["staff_with_multiple_branches"])
        self.assertEqual(data["row_counts"]["accounts.User"], User.objects.count())
        self.assertEqual(data["system_admins"].count("pf_sys"), 1)


class PreflightHospitalStructureTests(TestCase):
    def test_detects_branch_without_primary_and_hospital_counts(self):
        out = StringIO()
        call_command("hospital_preflight_report", stdout=out)
        text = out.getvalue()
        self.assertIn("عدد المستشفيات:", text)
        self.assertIn("فروع بلا مستشفى: 0", text)

    def test_two_managers_on_one_branch_is_not_an_error_and_report_is_read_only(self):
        from accounts.models import User, UserRole
        from core.models import Branch, Hospital

        hospital = Hospital.objects.get(name="مركز طبي")
        branch = Branch.objects.filter(hospital=hospital, is_main=True).first()
        for name in ("pf_m1", "pf_m2"):
            u = User.objects.create_user(username=name, password="Aa123456!x", role=UserRole.ADMIN, is_branch_manager=True)
            u.branches.add(branch)
        users_before = User.objects.count()
        out = StringIO()
        call_command("hospital_preflight_report", stdout=out)
        text = out.getvalue()
        self.assertNotIn("مدير فرع (راجع", text)
        self.assertNotIn("عدد الفروع الرئيسية", text)
        self.assertEqual(User.objects.count(), users_before)
        self.assertIn("المديرون المساعدون", text)
        self.assertIn("سجل التدقيق", text)
