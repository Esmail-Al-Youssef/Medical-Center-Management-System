"""سجل التدقيق: النطاق، عدم القابلية للتعديل/الحذف، وتسجيل المحاولات المرفوضة. (مكتوب؛ يُشغَّل عبر manage.py test)."""
from core.test_utils import make_hospital
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings, tag
from django.urls import reverse

from accounts.models import User, UserRole
from core.models import Branch
from medical_records.models import AuditLog
from tenancy.models import HospitalMembership


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class AuditScopeTests(TestCase):
    def setUp(self):
        self.h = make_hospital()[0]
        self.branch = Branch.objects.filter(hospital=self.h, is_main=True).first()
        self.user = User.objects.create_user(username="aud_u", password="Aa123456!x", role=UserRole.DOCTOR)
        HospitalMembership.objects.create(user=self.user, hospital=self.h, role="STAFF")
        self.user.branches.add(self.branch)

    def test_hospital_derived_and_log_is_immutable(self):
        log = AuditLog.objects.create(model_name="X", object_id="1", action="VIEW", performed_by=self.user)
        self.assertEqual(log.hospital_id, self.h.pk)
        log.details = "تعديل"
        with self.assertRaises(ValidationError):
            log.save()
        with self.assertRaises(ValidationError):
            log.delete()
        with self.assertRaises(ValidationError):
            AuditLog.objects.all().update(details="x")
        with self.assertRaises(ValidationError):
            AuditLog.objects.all().delete()

    def test_denied_attempt_is_logged_for_platform_owner(self):
        owner = User.objects.create_superuser(username="aud_owner", password="Aa123456!x")
        self.client.force_login(owner)
        response = self.client.get(reverse("portal:home"))  # V5: بوابة المريض لحساب المريض فقط حتى للمالك
        self.assertEqual(response.status_code, 403)
        self.assertTrue(AuditLog.objects.filter(outcome="DENIED", performed_by=owner).exists())
