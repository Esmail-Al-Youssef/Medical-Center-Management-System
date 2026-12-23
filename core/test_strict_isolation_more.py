"""عزل صارم لمسارات إضافية (مواعيد، تحويلات، صيدلية، محاسبة، بحث عام) بمستشفيين لكل منهما فرعان.
محاولات IDOR وطلبات مزوّرة مباشرة. لم تُشغَّل في بيئة التطوير (لا Django هنا)."""
import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings, tag
from django.urls import reverse

from accounting.models import CashSession
from accounts.models import UserRole
from core import branches as br
from core.test_strict_isolation import make_staff
from core.test_utils import make_hospital
from patients.models import Patient
from pharmacy.models import Medication, Prescription

User = get_user_model()


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class MoreIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ha, cls.ba = make_hospital(branches=2)
        cls.hb, cls.bb = make_hospital(branches=2)
        cls.admin_a = make_staff("mi_admin_a", UserRole.ADMIN, cls.ha, cls.ba, manager=True)
        cls.admin_b = make_staff("mi_admin_b", UserRole.ADMIN, cls.hb, cls.bb, manager=True)
        cls.acc_a = make_staff("mi_acc_a", UserRole.ACCOUNTANT, cls.ha, cls.ba)
        cls.acc_b = make_staff("mi_acc_b", UserRole.ACCOUNTANT, cls.hb, cls.bb)
        cls.pa = Patient.objects.create(full_name="بحث-مريض-ألفا", birth_date=datetime.date(1990, 1, 1), gender="MALE",
                                        phone="0922000001", hospital=cls.ha, branch=cls.ba)
        cls.pb = Patient.objects.create(full_name="بحث-مريض-بيتا", birth_date=datetime.date(1990, 1, 1), gender="MALE",
                                        phone="0922000002", hospital=cls.hb, branch=cls.bb)
        cls.med_a = Medication.objects.create(code="ISO-A", name="دواء-ألفا-فريد", branch=cls.ba)
        cls.session_a = CashSession.objects.create(opened_by=cls.acc_a, branch=cls.ba)
        cls.rx_a = Prescription.objects.create(patient=cls.pa, prescribed_by=cls.admin_a, branch=cls.ba)

    def _denied(self, response):
        self.assertIn(response.status_code, (403, 404), response.status_code)

    def test_cash_session_detail_and_close_idor(self):
        self.client.force_login(self.acc_b)
        self._denied(self.client.get(reverse("accounting:session_detail", args=[self.session_a.pk])))
        self._denied(self.client.post(reverse("accounting:session_close", args=[self.session_a.pk]), {"closing_balance": "0"}))
        self.session_a.refresh_from_db()
        self.assertEqual(self.session_a.status, CashSession.Status.OPEN)

    def test_cash_session_list_hides_other_hospital(self):
        self.client.force_login(self.acc_b)
        resp = self.client.get(reverse("accounting:session_list"))
        if resp.status_code == 200:
            self.assertNotIn(self.session_a, list(resp.context.get("object_list", [])))

    def test_prescription_list_hides_other_hospital(self):
        self.client.force_login(self.admin_b)
        resp = self.client.get(reverse("pharmacy:prescription_list"))
        if resp.status_code == 200:
            self.assertNotIn(self.rx_a, list(resp.context.get("object_list", [])))

    def test_medication_price_update_idor(self):
        self.client.force_login(self.admin_b)
        before = self.med_a.sale_price
        resp = self.client.post(reverse("pharmacy:medication_price_update", args=[self.med_a.pk]), {"sale_price": "1"})
        self._denied(resp)
        self.med_a.refresh_from_db()
        self.assertEqual(self.med_a.sale_price, before)

    def test_global_search_never_leaks_other_hospital(self):
        self.client.force_login(self.admin_b)
        resp = self.client.get(reverse("dashboard:search"), {"q": "ألفا"})
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertNotIn("بحث-مريض-ألفا", body)
        self.assertNotIn("دواء-ألفا-فريد", body)
        resp = self.client.get(reverse("dashboard:search"), {"q": "0922000001"})
        self.assertNotIn("بحث-مريض-ألفا", resp.content.decode())

    def test_global_search_finds_own_hospital(self):
        self.client.force_login(self.admin_a)
        resp = self.client.get(reverse("dashboard:search"), {"q": "ألفا"})
        self.assertIn("بحث-مريض-ألفا", resp.content.decode())

    def test_referral_create_for_other_hospital_patient_refused(self):
        self.client.force_login(self.admin_b)
        self._denied(self.client.get(reverse("referrals:referral_add", args=[self.pa.pk])))
        self._denied(self.client.post(reverse("referrals:referral_add", args=[self.pa.pk]), {"reason": "x"}))

    def test_referral_detail_unknown_or_foreign_pk_denied(self):
        self.client.force_login(self.admin_b)
        self._denied(self.client.get(reverse("referrals:referral_detail", args=[999999])))

    def test_main_branch_helper_does_not_cross_hospitals(self):
        self.assertEqual(br.main_branch(self.ha), self.ba)
        self.assertEqual(br.main_branch(self.hb), self.bb)
