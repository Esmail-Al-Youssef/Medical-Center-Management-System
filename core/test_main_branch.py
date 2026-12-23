from django.test import TestCase, override_settings, tag

from core import branches as br
from core.models import Branch, Hospital


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class MainBranchNoSilentCreationTests(TestCase):
    def test_hospital_without_main_branch_raises_and_creates_nothing(self):
        h = Hospital.objects.create(name="مستشفى بلا فرع رئيسي")
        with self.assertLogs("mcms.security", level="ERROR"):
            with self.assertRaises(br.NoMainBranch):
                br.main_branch(h)
        self.assertFalse(Branch.objects.filter(hospital=h).exists())

    def test_no_silent_promotion_of_existing_branch(self):
        h = Hospital.objects.create(name="مستشفى فرعه غير رئيسي")
        b = Branch.objects.create(name="فرع", hospital=h, is_main=False)
        with self.assertLogs("mcms.security", level="ERROR"):
            with self.assertRaises(br.NoMainBranch):
                br.main_branch(h)
        b.refresh_from_db()
        self.assertFalse(b.is_main)

    def test_no_main_branch_is_a_hospital_context_error(self):
        self.assertTrue(issubclass(br.NoMainBranch, br.NoHospitalContext))
