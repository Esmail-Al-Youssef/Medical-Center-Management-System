"""V5: صلاحية مالك المنصة الكاملة داخل المستشفى المختار مع بقاء عزل المستشفيات. مجموعة strict.
مكتوبة وغير مُشغَّلة في بيئة التطوير؛ يتحقق منها المستخدم عبر run_all.bat."""
import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings, tag
from django.urls import reverse

from accounts.models import UserRole
from billing.models import Invoice
from core.models import Branch
from core.test_utils import make_hospital
from medical_records.models import AuditLog
from patients.models import Patient
from tenancy.models import HospitalMembership, MembershipRole

User = get_user_model()
PW = "Strong-Test-Password-123!"

CLINICAL_PAGES = (
    "patients:patient_list", "appointments:appointment_list", "billing:invoice_list", "laboratory:order_list",
    "radiology:order_list", "departments:specialty_list", "departments:doctor_list", "pharmacy:medication_list",
)


def _staff(username, role, hospital, branch, manager=False, membership_role=None):
    u = User.objects.create_user(username=username, password=PW, role=role, is_branch_manager=manager)
    HospitalMembership.objects.create(
        user=u, hospital=hospital, role=membership_role or (MembershipRole.PRIMARY if manager else MembershipRole.STAFF))
    u.branches.add(branch)
    return u


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class PlatformOwnerFullAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ha, cls.ba = make_hospital(branches=2)
        cls.hb, cls.bb = make_hospital(branches=1)
        cls.ba2 = Branch.objects.filter(hospital=cls.ha, is_main=False).first()
        cls.owner = User.objects.create_superuser("v5_owner", password=PW)
        cls.sys_admin = User.objects.create_user("v5_sysadmin", password=PW, role=UserRole.ADMIN)  # ADMIN غير مدير مستشفى = مالك
        cls.mgr_a = _staff("v5_mgr_a", UserRole.ADMIN, cls.ha, cls.ba, manager=True)
        cls.rec_a = _staff("v5_rec_a", UserRole.RECEPTIONIST, cls.ha, cls.ba)
        cls.doc_a = _staff("v5_doc_a", UserRole.DOCTOR, cls.ha, cls.ba)
        cls.rec_b = _staff("v5_rec_b", UserRole.RECEPTIONIST, cls.hb, cls.bb)
        cls.pa = Patient.objects.create(full_name="مريض-أ-v5", birth_date=datetime.date(1990, 1, 1), gender="MALE",
                                        phone="0911000011", hospital=cls.ha, branch=cls.ba)
        cls.pb = Patient.objects.create(full_name="مريض-ب-v5", birth_date=datetime.date(1991, 1, 1), gender="MALE",
                                        phone="0911000012", hospital=cls.hb, branch=cls.bb)
        cls.inv_b = Invoice.objects.create(patient=cls.pb, branch=cls.bb, created_by=cls.rec_b)

    def _enter(self, hospital, user=None):
        self.client.force_login(user or self.owner)
        return self.client.post(reverse("platform_console:switch", args=[hospital.pk]))

    # --- الدخول واللوحة ---
    def test_owner_sees_platform_dashboard_with_stats(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("platform_console:overview"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("totals", response.context)
        from core.models import Hospital

        self.assertEqual(response.context["totals"]["hospitals"], Hospital.objects.count())  # يشمل مستشفى الاختبار الأساسي

    def test_owner_home_goes_to_platform_dashboard_without_context(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse("platform_console:overview"), fetch_redirect_response=False)

    def test_system_admin_role_admin_is_also_owner(self):
        self.assertRedirects(self._enter(self.ha, self.sys_admin), reverse("dashboard:home"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 200)

    # --- الوصول بعد اختيار مستشفى ---
    def test_owner_opens_all_modules_inside_chosen_hospital(self):
        self._enter(self.ha)
        for name in CLINICAL_PAGES:
            try:
                url = reverse(name)
            except Exception:  # noqa: BLE001 - اسم غير موجود في هذا المشروع
                continue
            self.assertEqual(self.client.get(url).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)

    def test_owner_sees_only_chosen_hospital_data(self):
        self._enter(self.ha)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": "all"})
        response = self.client.get(reverse("patients:patient_list"))
        self.assertContains(response, "مريض-أ-v5")
        self.assertNotContains(response, "مريض-ب-v5")

    def test_owner_cannot_open_other_hospital_patient_by_id(self):
        self._enter(self.ha)
        self.assertEqual(self.client.get(reverse("patients:patient_detail", args=[self.pb.pk])).status_code, 404)

    def test_switching_hospitals_changes_data_and_clears_branch(self):
        self._enter(self.ha)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": str(self.ba2.pk)})
        self.assertEqual(self.client.session.get("mc_branch"), self.ba2.pk)
        self.client.post(reverse("platform_console:switch", args=[self.hb.pk]))
        self.assertEqual(self.client.session.get("mc_hospital"), self.hb.pk)
        self.assertIsNone(self.client.session.get("mc_branch"))
        response = self.client.get(reverse("patients:patient_list"))
        self.assertContains(response, "مريض-ب-v5")
        self.assertNotContains(response, "مريض-أ-v5")

    def test_branch_from_another_hospital_is_ignored(self):
        self._enter(self.hb)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": str(self.ba.pk)})
        self.assertNotEqual(self.client.session.get("mc_branch"), self.ba.pk)
        self.assertNotContains(self.client.get(reverse("patients:patient_list")), "مريض-أ-v5")

    def test_inactive_or_missing_hospital_is_refused(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("platform_console:switch", args=[999999]))
        self.assertIsNone(self.client.session.get("mc_hospital"))
        self.ha.is_active = False
        self.ha.save(update_fields=["is_active"])
        self.client.post(reverse("platform_console:switch", args=[self.ha.pk]))
        self.assertIsNone(self.client.session.get("mc_hospital"))

    def test_leave_returns_to_platform_and_clears_context(self):
        self._enter(self.ha)
        response = self.client.post(reverse("platform_console:leave"))
        self.assertRedirects(response, reverse("platform_console:overview"), fetch_redirect_response=False)
        self.assertIsNone(self.client.session.get("mc_hospital"))
        self.assertRedirects(self.client.get(reverse("patients:patient_list")), reverse("platform_console:overview"), fetch_redirect_response=False)

    def test_switch_and_leave_are_post_only(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("platform_console:switch", args=[self.ha.pk])).status_code, 405)
        self.assertEqual(self.client.get(reverse("platform_console:leave")).status_code, 405)

    def test_context_bar_shown_inside_hospital(self):
        self._enter(self.ha)
        response = self.client.get(reverse("dashboard:home"))
        self.assertContains(response, "mc-owner-bar")
        self.assertContains(response, self.ha.name)

    # --- الفرع والكتابة ---
    def test_write_requires_explicit_branch_when_hospital_has_many_branches(self):
        self._enter(self.ha)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": "all"})
        before = Patient.objects.count()
        response = self.client.post(reverse("patients:patient_add"), {})
        self.assertRedirects(response, reverse("dashboard:home"), fetch_redirect_response=False)
        self.assertEqual(Patient.objects.count(), before)

    def test_owner_write_is_audited_with_hospital_and_branch(self):
        self._enter(self.ha)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": str(self.ba.pk)})
        self.client.post(reverse("patients:patient_add"), {})
        log = AuditLog.objects.filter(model_name="PlatformOwnerAction", performed_by=self.owner).order_by("-pk").first()
        self.assertIsNotNone(log)
        self.assertEqual(log.hospital_id, self.ha.pk)
        self.assertEqual(log.branch_id, self.ba.pk)

    def test_entering_and_leaving_are_audited(self):
        self._enter(self.ha)
        self.client.post(reverse("platform_console:leave"))
        details = set(AuditLog.objects.filter(model_name="PlatformOwnerContext").values_list("details", flat=True))
        self.assertEqual(details, {"enter hospital", "leave hospital"})

    # --- الأدوار الأخرى لا تتغير ---
    def test_hospital_manager_cannot_use_platform_console_or_switch(self):
        self.client.force_login(self.mgr_a)
        self.assertEqual(self.client.get(reverse("platform_console:overview")).status_code, 403)
        self.assertEqual(self.client.post(reverse("platform_console:switch", args=[self.hb.pk])).status_code, 403)
        self.assertNotEqual(self.client.session.get("mc_hospital"), self.hb.pk)

    def test_forged_session_hospital_does_not_help_non_owner(self):
        self.client.force_login(self.rec_a)
        session = self.client.session
        session["mc_hospital"] = self.hb.pk
        session.save()
        response = self.client.get(reverse("patients:patient_list"))
        self.assertNotContains(response, "مريض-ب-v5")

    def test_staff_roles_keep_their_limits(self):
        self.client.force_login(self.rec_b)
        self.assertEqual(self.client.get(reverse("patients:patient_detail", args=[self.pa.pk])).status_code, 404)

    def test_owner_does_not_author_clinical_results(self):
        """صفحات التأليف السريري (طبيب/ممرض) تبقى لأصحابها ولا يتجاوزها المالك."""
        self._enter(self.ha)
        for name in ("medical_records:visit_add",):
            if _has(name, self.pa.pk):
                self.assertEqual(self.client.get(reverse(name, args=[self.pa.pk])).status_code, 403, name)

    def test_portal_is_not_open_to_owner(self):
        self._enter(self.ha)
        if _has("portal:home"):
            self.assertEqual(self.client.get(reverse("portal:home")).status_code, 403)

    # --- السجل الموحّد ---
    def test_owner_reviews_unified_record_inside_hospital_only(self):
        self._enter(self.ha)
        if _has("unified_record:record", self.pa.pk):
            self.assertEqual(self.client.get(reverse("unified_record:record", args=[self.pa.pk])).status_code, 200)
            self.assertEqual(self.client.get(reverse("unified_record:record", args=[self.pb.pk])).status_code, 404)
        from unified_record.models import AccessLog

        self.assertTrue(AccessLog.objects.filter(actor=self.owner, hospital=self.ha).exists() or not _has("unified_record:record", self.pa.pk))

    def test_owner_cannot_use_services_for_other_hospital(self):
        from django.core.exceptions import PermissionDenied

        from core import branches
        from unified_record import services

        branches.set_hospital(self.ha)
        try:
            self.assertTrue(services._same_hospital(self.owner, self.ha))
            self.assertFalse(services._same_hospital(self.owner, self.hb))
        finally:
            branches.set_hospital(None)
        self.assertFalse(services._same_hospital(self.owner, self.ha))  # بلا سياق: لا شيء
        with self.assertRaises(PermissionDenied):
            services.visible_entries(patient=self.pa, user=self.owner)


def _has(name, *args):
    try:
        reverse(name, args=args)
        return True
    except Exception:  # noqa: BLE001
        return False
