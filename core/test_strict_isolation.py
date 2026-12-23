"""عزل مستشفى عن آخر في الوضع الآمن الحقيقي (MCMS_LEGACY_COMPAT=False): مستشفيان، مستخدمون بعضوية، تلاعب بالمعرّفات.
مكتوبة وغير مُشغَّلة في بيئة التطوير؛ تُنفَّذ ضمن مجموعة strict."""
from core.test_utils import make_hospital
import datetime

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings, tag
from django.urls import reverse

from accounts.models import UserRole
from billing.models import Invoice
from core.models import Branch
from integrations.models import ApiKey, WebhookDelivery, WebhookEndpoint
from laboratory.models import LabOrder
from patients.models import Patient
from radiology.models import RadiologyOrder
from subscriptions.models import Subscription
from tenancy.models import HospitalMembership, MembershipRole

User = get_user_model()
PW = "Strong-Test-Password-123!"


def make_staff(username, role, hospital, branch, manager=False, membership_role=None, **extra):
    """manager=True يعني is_branch_manager؛ صفة العضوية الافتراضية PRIMARY (واحد فقط لكل مستشفى) إلا إذا حُدّدت."""
    u = User.objects.create_user(username=username, password=PW, role=role, is_branch_manager=manager, **extra)
    HospitalMembership.objects.create(
        user=u, hospital=hospital,
        role=membership_role or (MembershipRole.PRIMARY if manager else MembershipRole.STAFF))
    u.branches.add(branch)
    return u


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class TwoHospitalIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ha, cls.ba = make_hospital(branches=2)
        cls.hb, cls.bb = make_hospital(branches=2)
        cls.ba2 = Branch.objects.filter(hospital=cls.ha, is_main=False).first()
        cls.bb2 = Branch.objects.filter(hospital=cls.hb, is_main=False).first()
        cls.rec_a = make_staff("iso_rec_a", UserRole.RECEPTIONIST, cls.ha, cls.ba)
        cls.rec_b = make_staff("iso_rec_b", UserRole.RECEPTIONIST, cls.hb, cls.bb)
        cls.acc_a = make_staff("iso_acc_a", UserRole.ACCOUNTANT, cls.ha, cls.ba)
        cls.acc_b = make_staff("iso_acc_b", UserRole.ACCOUNTANT, cls.hb, cls.bb)
        cls.tech_a = make_staff("iso_rad_a", UserRole.RADIOLOGY_TECHNICIAN, cls.ha, cls.ba)
        cls.tech_b = make_staff("iso_rad_b", UserRole.RADIOLOGY_TECHNICIAN, cls.hb, cls.bb)
        cls.pa = Patient.objects.create(full_name="مريض-أ-فريد", birth_date=datetime.date(1990, 1, 1), gender="MALE",
                                        phone="0911000001", hospital=cls.ha, branch=cls.ba)
        cls.pb = Patient.objects.create(full_name="مريض-ب-فريد", birth_date=datetime.date(1991, 1, 1), gender="MALE",
                                        phone="0911000002", hospital=cls.hb, branch=cls.bb)
        cls.inv_a = Invoice.objects.create(patient=cls.pa, branch=cls.ba, created_by=cls.acc_a)
        cls.inv_b = Invoice.objects.create(patient=cls.pb, branch=cls.bb, created_by=cls.acc_b)
        cls.lab_a = LabOrder.objects.create(patient=cls.pa, branch=cls.ba, created_by=cls.rec_a)
        cls.rad_a = RadiologyOrder.objects.create(patient=cls.pa, branch=cls.ba, modality="XRAY", body_site="صدر",
                                                  clinical_indication="س", requested_by=cls.rec_a, assigned_to=cls.tech_a)

    def _denied(self, response):
        self.assertIn(response.status_code, (403, 404), response.status_code)

    # --- الدخول والمستشفى من العضوية ---
    def test_hospital_comes_from_membership_only(self):
        from core.branches import user_hospital

        self.assertEqual(user_hospital(self.rec_a), self.ha)
        self.assertEqual(user_hospital(self.rec_b), self.hb)
        loner = User.objects.create_user("iso_loner", password=PW, role=UserRole.RECEPTIONIST)
        self.assertIsNone(user_hospital(loner))
        self.client.force_login(loner)
        resp = self.client.get(reverse("patients:patient_list"))
        # الرفض الصريح أو صفحة فارغة (Fail Closed): المهم ألا يظهر أي مريض من أي مستشفى.
        self.assertIn(resp.status_code, (200, 302, 403, 404))
        if resp.status_code == 200:
            body = resp.content.decode()
            for p in Patient.objects.all():
                self.assertNotIn(p.full_name, body)

    # --- المرضى ---
    def test_patient_not_visible_to_other_hospital(self):
        self.client.force_login(self.rec_a)
        self.assertEqual(self.client.get(reverse("patients:patient_detail", args=[self.pa.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse("patients:patient_list")), "مريض-أ-فريد")
        self.client.force_login(self.rec_b)
        self.assertEqual(self.client.get(reverse("patients:patient_detail", args=[self.pa.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("patients:patient_list")), "مريض-أ-فريد")
        for name in ("patient_timeline", "patient_edit"):  # تلاعب بالمعرّف
            self._denied(self.client.get(reverse(f"patients:{name}", args=[self.pa.pk])))

    def test_exact_lookup_does_not_cross_hospitals(self):
        self.client.force_login(self.rec_b)
        response = self.client.get(reverse("patients:patient_lookup"), {"q": self.pa.medical_number})
        self.assertNotContains(response, "مريض-أ-فريد")

    # --- الفواتير والتصدير ---
    def test_invoice_isolation_and_export_scope(self):
        self.client.force_login(self.acc_a)
        self.assertEqual(self.client.get(reverse("billing:invoice_detail", args=[self.inv_a.pk])).status_code, 200)
        self.client.force_login(self.acc_b)
        self.assertEqual(self.client.get(reverse("billing:invoice_detail", args=[self.inv_a.pk])).status_code, 404)
        self._denied(self.client.get(reverse("billing:invoice_print", args=[self.inv_a.pk])))
        listing = self.client.get(reverse("billing:invoice_list"))
        self.assertNotContains(listing, "مريض-أ-فريد")
        export = self.client.get(reverse("billing:invoice_list"), {"export": "csv"})
        self.assertNotContains(export, "مريض-أ-فريد")
        # لا دفعة ولا بند على فاتورة مستشفى آخر
        self._denied(self.client.post(reverse("billing:invoice_payment_add", args=[self.inv_a.pk]), {"amount": "1", "method": "CASH"}))
        self._denied(self.client.post(reverse("billing:invoice_item_add", args=[self.inv_a.pk]), {"description": "x", "unit_price": "1", "quantity": "1"}))
        self.assertEqual(self.inv_a.payments.count(), 0)

    # --- المختبر والأشعة ---
    def test_lab_and_radiology_isolation(self):
        self.client.force_login(self.rec_b)
        self._denied(self.client.get(reverse("laboratory:order_detail", args=[self.lab_a.pk])))
        self.client.force_login(self.tech_b)
        self._denied(self.client.get(reverse("radiology:file_download", args=[self.rad_a.pk])))
        self._denied(self.client.post(reverse("radiology:order_action", args=[self.rad_a.pk, "start"])))
        self.rad_a.refresh_from_db()
        self.assertEqual(self.rad_a.status, "REQUESTED")

    # --- تعيين الموظفين ---
    def test_staff_cannot_be_assigned_to_other_hospital_branch(self):
        from django.core.exceptions import ValidationError

        from django.db import transaction

        # كل محاولة في savepoint مستقل: add() يعمل داخل atomic بلا savepoint فيُعلّم المعاملة الخارجية بالفشل.
        with self.assertRaises(ValidationError), transaction.atomic():
            self.rec_a.branches.add(self.bb)
        with self.assertRaises(ValidationError), transaction.atomic():
            self.bb.staff.add(self.rec_a)

    # --- API / Webhooks ---
    def test_api_key_and_webhooks_scoped_to_their_hospital(self):
        _k, raw = ApiKey.issue(name="kb", scopes="patients:read", hospital=self.hb)
        r = self.client.get("/api/v1/patients/", {"medical_number": self.pa.medical_number}, HTTP_AUTHORIZATION=f"Bearer {raw}")
        self.assertEqual(r.status_code, 404)
        from integrations.webhooks import enqueue

        WebhookEndpoint.objects.create(name="wa", url="https://example.com/a", secret="s", hospital=self.ha)
        eb = WebhookEndpoint.objects.create(name="wb", url="https://example.com/b", secret="s", hospital=self.hb)
        with self.captureOnCommitCallbacks(execute=True):
            enqueue("patient.created", {"id": 1}, hospital_id=self.ha.pk)
        self.assertFalse(WebhookDelivery.objects.filter(endpoint=eb).exists())

    # --- المهام الخلفية ---
    def test_background_webhook_job_skips_read_only_hospital(self):
        ep = WebhookEndpoint.objects.create(name="wro", url="https://example.com/ro", secret="s", hospital=self.ha)
        delivery = WebhookDelivery.objects.create(endpoint=ep, event="x", payload={})
        sub = Subscription.objects.get(hospital=self.ha)
        sub.suspended = True
        sub.save(update_fields=["suspended", "updated_at"])
        call_command("send_webhooks")
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, WebhookDelivery.Status.PENDING)

    # --- Django Admin ---
    def test_admin_denies_clinical_models_even_for_superuser_and_staff(self):
        owner = User.objects.create_superuser("iso_owner", password=PW)
        self.client.force_login(owner)
        for url in ("/admin/patients/patient/", "/admin/billing/invoice/", "/admin/medical_records/auditlog/"):
            self._denied(self.client.get(url))
        self.client.force_login(self.rec_a)
        self.assertNotEqual(self.client.get("/admin/").status_code, 200)

    # --- مالك المنصة ---
    def test_platform_owner_without_hospital_context_sees_no_hospital_data(self):
        """V5: بلا مستشفى مختار لا يرى المالك أي بيانات مستشفى (تحويل للوحة المنصة، لا عرض)."""
        owner = User.objects.create_superuser("iso_owner2", password=PW)
        self.client.force_login(owner)
        for name in ("patients:patient_list", "billing:invoice_list", "radiology:order_list", "laboratory:order_list"):
            response = self.client.get(reverse(name))
            self.assertRedirects(response, reverse("platform_console:overview"), fetch_redirect_response=False)
