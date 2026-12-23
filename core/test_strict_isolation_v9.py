"""عزل صارم (MCMS_LEGACY_COMPAT=False) للمواعيد والزيارات وحركات المخزون والمتابعات والإشعارات وفواتير الموردين
وإحصائيات لوحة المالك: مستشفيان لكل منهما فرعان، ومحاولات IDOR مباشرة.
مكتوبة بلا تشغيل في بيئة التطوير (لا Django هنا): تُنفَّذ ضمن مجموعة strict عبر run_all.bat."""
import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings, tag
from django.urls import reverse
from django.utils import timezone

from accounting.models import SupplierBill
from accounts.models import UserRole
from core.models import Branch
from appointments.models import Appointment
from core.test_strict_isolation import make_staff
from core.test_utils import make_hospital
from departments.models import Clinic, Doctor, Specialty
from followups.models import FollowUp, FollowUpStatus
from medical_records.models import Visit
from notifications.models import Notification, NotificationType
from patients.models import Patient
from pharmacy.models import PurchaseOrder, StockBatch, Supplier

User = get_user_model()


def _patient(name, phone, hospital, branch):
    return Patient.objects.create(
        full_name=name, birth_date=datetime.date(1990, 1, 1), gender="MALE", phone=phone, hospital=hospital, branch=branch,
    )


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class ClinicalAndOperationalIsolationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ha, cls.ba = make_hospital(branches=2)
        cls.hb, cls.bb = make_hospital(branches=2)
        cls.admin_a = make_staff("v9_admin_a", UserRole.ADMIN, cls.ha, cls.ba, manager=True)
        cls.admin_b = make_staff("v9_admin_b", UserRole.ADMIN, cls.hb, cls.bb, manager=True)
        cls.rec_b = make_staff("v9_rec_b", UserRole.RECEPTIONIST, cls.hb, cls.bb)
        cls.fu_b = make_staff("v9_fu_b", UserRole.FOLLOWUP_STAFF, cls.hb, cls.bb)
        cls.acc_b = make_staff("v9_acc_b", UserRole.ACCOUNTANT, cls.hb, cls.bb)
        cls.pharm_b = make_staff("v9_pharm_b", UserRole.PHARMACIST, cls.hb, cls.bb)
        cls.doc_user_a = make_staff("v9_doc_a", UserRole.DOCTOR, cls.ha, cls.ba)
        cls.pa = _patient("v9-مريض-ألفا", "0933000001", cls.ha, cls.ba)
        cls.pb = _patient("v9-مريض-بيتا", "0933000002", cls.hb, cls.bb)
        cls.spec_a = Specialty.objects.create(name="v9-تخصص-أ", branch=cls.ba)
        cls.clinic_a = Clinic.objects.create(name="v9-عيادة-أ", branch=cls.ba)
        cls.doctor_a = Doctor.objects.create(user=cls.doc_user_a, license_number="V9-LIC-A")
        cls.doctor_a.clinics.add(cls.clinic_a)
        cls.doctor_a.specialties.add(cls.spec_a)
        cls.appt_a = Appointment.objects.create(
            patient=cls.pa, doctor=cls.doctor_a, clinic=cls.clinic_a, specialty=cls.spec_a, branch=cls.ba,
            date=datetime.date.today() + datetime.timedelta(days=3),
            start_time=datetime.time(10, 0), end_time=datetime.time(10, 30),
        )
        cls.visit_a = Visit.objects.create(
            patient=cls.pa, doctor=cls.doctor_a, branch=cls.ba, chief_complaint="سرّي-ألفا", diagnosis="سرّي-ألفا",
        )
        cls.followup_a = FollowUp.objects.create(
            patient=cls.pa, visit=cls.visit_a, branch=cls.ba, scheduled_date=datetime.date.today(),
        )
        cls.supplier_a = Supplier.objects.create(name="v9-مورد-أ", branch=cls.ba)
        cls.order_a = PurchaseOrder.objects.create(
            supplier=cls.supplier_a, branch=cls.ba, created_by=cls.admin_a, status=PurchaseOrder.Status.RECEIVED,
        )
        cls.bill_a = SupplierBill.objects.create(purchase_order=cls.order_a, total_amount=Decimal("100.00"))
        cls.note_a = Notification.objects.create(
            user=cls.admin_a, notification_type=NotificationType.GENERAL, message="إشعار-سرّي-ألفا",
        )

    def _denied(self, response):
        self.assertIn(response.status_code, (403, 404), response.status_code)

    # ---- المواعيد ----
    def test_appointment_edit_and_cancel_idor(self):
        self.client.force_login(self.rec_b)
        self._denied(self.client.get(reverse("appointments:appointment_edit", args=[self.appt_a.pk])))
        self._denied(self.client.post(reverse("appointments:appointment_cancel", args=[self.appt_a.pk]), {"cancel_reason": "x"}))
        self.appt_a.refresh_from_db()
        self.assertNotEqual(self.appt_a.status, "CANCELLED")

    def test_appointment_list_hides_other_hospital(self):
        self.client.force_login(self.rec_b)
        response = self.client.get(reverse("appointments:appointment_list"))
        if response.status_code == 200:
            self.assertNotIn(self.appt_a, list(response.context.get("object_list", [])))

    # ---- الزيارات ----
    def test_visit_detail_idor_for_other_hospital_manager(self):
        self.client.force_login(self.admin_b)
        response = self.client.get(reverse("medical_records:visit_detail", args=[self.visit_a.pk]))
        self._denied(response)
        self.assertNotIn("سرّي-ألفا", response.content.decode())

    def test_visit_detail_visible_to_own_hospital_manager(self):
        self.client.force_login(self.admin_a)
        self.assertEqual(self.client.get(reverse("medical_records:visit_detail", args=[self.visit_a.pk])).status_code, 200)

    # ---- المتابعات ----
    def test_followup_outcome_update_idor(self):
        self.client.force_login(self.fu_b)
        url = reverse("followups:followup_outcome", args=[self.followup_a.pk])
        self._denied(self.client.get(url))
        self._denied(self.client.post(url, {"status": "DONE", "outcome": "تلاعب", "adherence_note": "", "no_show_reason": ""}))
        self.followup_a.refresh_from_db()
        self.assertEqual(self.followup_a.status, FollowUpStatus.PENDING)
        self.assertEqual(self.followup_a.outcome, "")

    def test_followup_list_hides_other_hospital(self):
        self.client.force_login(self.fu_b)
        response = self.client.get(reverse("followups:followup_list"))
        if response.status_code == 200:
            self.assertNotIn(self.followup_a, list(response.context.get("object_list", [])))

    # ---- المخزون وطلبات الشراء ----
    def test_purchase_order_receive_and_cancel_idor_creates_no_stock(self):
        draft = PurchaseOrder.objects.create(supplier=self.supplier_a, branch=self.ba, created_by=self.admin_a)
        self.client.force_login(self.pharm_b)
        self._denied(self.client.post(reverse("pharmacy:purchase_order_receive", args=[draft.pk])))
        self._denied(self.client.post(reverse("pharmacy:purchase_order_cancel", args=[draft.pk]), {"reason": "x"}))
        draft.refresh_from_db()
        self.assertEqual(draft.status, PurchaseOrder.Status.DRAFT)
        self.assertFalse(StockBatch.objects.filter(branch=self.ba).exists())

    def test_purchase_order_list_hides_other_hospital(self):
        self.client.force_login(self.pharm_b)
        response = self.client.get(reverse("pharmacy:purchase_order_list"))
        if response.status_code == 200:
            self.assertNotIn(self.order_a, list(response.context.get("object_list", [])))

    # ---- ذمم الموردين ----
    def test_supplier_bill_detail_list_and_settlement_idor(self):
        self.client.force_login(self.acc_b)
        self._denied(self.client.get(reverse("accounting:supplier_bill_detail", args=[self.bill_a.pk])))
        self._denied(self.client.get(reverse("accounting:supplier_settlement_add", args=[self.bill_a.pk])))
        self._denied(self.client.post(reverse("accounting:supplier_settlement_add", args=[self.bill_a.pk]), {"amount": "10"}))
        listing = self.client.get(reverse("accounting:supplier_bill_list"))
        if listing.status_code == 200:
            self.assertNotIn(self.bill_a, list(listing.context.get("object_list", [])))
        self.assertFalse(self.bill_a.settlements.exists())

    def test_supplier_settlement_requires_role_before_lookup(self):
        self.client.force_login(self.rec_b)
        response = self.client.get(reverse("accounting:supplier_settlement_add", args=[self.bill_a.pk]))
        self.assertEqual(response.status_code, 403)

    # ---- الفوترة ----
    def test_invoice_create_for_other_hospital_patient_denied(self):
        self.client.force_login(self.rec_b)
        self._denied(self.client.get(reverse("billing:invoice_add", args=[self.pa.pk])))

    # ---- الإشعارات ----
    def test_notifications_are_personal(self):
        self.client.force_login(self.admin_b)
        response = self.client.get(reverse("notifications:notification_list"))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("إشعار-سرّي-ألفا", response.content.decode())
        self._denied(self.client.post(reverse("notifications:mark_as_read", args=[self.note_a.pk])))
        self.note_a.refresh_from_db()
        self.assertFalse(self.note_a.is_read)


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class OwnerDashboardScopeTests(TestCase):
    """لوحة المالك داخل مستشفى مختار لا تخلط أرقام مستشفى آخر."""

    @classmethod
    def setUpTestData(cls):
        cls.ha, cls.ba = make_hospital(branches=2)
        cls.hb, cls.bb = make_hospital(branches=2)
        cls.owner = User.objects.create_superuser("v9_owner", "v9owner@example.com", "Strong-Test-Password-123!")
        _patient("v9-د-1", "0944000001", cls.ha, cls.ba)
        _patient("v9-د-2", "0944000002", cls.hb, cls.bb)
        _patient("v9-د-3", "0944000003", cls.hb, cls.bb)

    def _home(self, hospital):
        self.client.force_login(self.owner)
        session = self.client.session
        session["mc_hospital"] = hospital.pk
        session.save()
        return self.client.get(reverse("dashboard:home"))

    def test_owner_totals_count_only_selected_hospital(self):
        response = self._home(self.ha)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_patients"], 1)
        self.assertEqual(response.context["sys_patient_count"], 1)
        response = self._home(self.hb)
        self.assertEqual(response.context["total_patients"], 2)
        self.assertEqual(response.context["sys_patient_count"], 2)

    def test_owner_branch_rows_only_selected_hospital(self):
        response = self._home(self.ha)
        shown = {row["branch"].hospital_id for row in response.context["sys_branch_rows"]}
        self.assertEqual(shown, {self.ha.pk})

    def test_platform_overview_kpis_use_grid_and_show_switch_button(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("platform_console:overview"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn("mc-role-kpi-grid", body)
        self.assertEqual(body.count('class="mc-admin-kpi"'), 12)
        self.assertIn(reverse("platform_console:switch", args=[self.ha.pk]), body)


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class StrictManagerCreatesStaffTests(TestCase):
    """وضع Fail Closed لا ينشئ العضوية تلقائياً: إنشاء مدير الفرع لطبيب يجب أن يُنشئ العضوية قبل الفروع (كان يعطي 500)."""

    @classmethod
    def setUpTestData(cls):
        cls.ha, cls.ba = make_hospital(branches=2)
        cls.hb, cls.bb = make_hospital(branches=1)
        cls.mgr = make_staff("v9_mgr_a", UserRole.ADMIN, cls.ha, cls.ba, manager=True)
        cls.mgr.branches.add(Branch.objects.filter(hospital=cls.ha).exclude(pk=cls.ba.pk).first())

    def _post(self, username, branches):
        self.client.force_login(self.mgr)
        data = {
            "username": username, "first_name": "طبيب", "last_name": "اختبار", "email": f"{username}@example.com",
            "phone_number": "0999111222", "role": UserRole.DOCTOR, "password1": "Strong-Test-Password-123!",
            "password2": "Strong-Test-Password-123!", "branches": [str(b.pk) for b in branches],
        }
        return self.client.post(reverse("accounts:staff_create"), data)

    def test_manager_creates_doctor_with_membership_and_branch(self):
        response = self._post("v9_doc_new", [self.ba])
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["form"].errors)
        doctor = User.objects.get(username="v9_doc_new")
        self.assertEqual(doctor.hospital_membership.hospital_id, self.ha.pk)
        self.assertEqual(list(doctor.branches.values_list("pk", flat=True)), [self.ba.pk])
        listing = self.client.get(reverse("accounts:staff_list"))
        self.assertIn("v9_doc_new", {u.username for u in listing.context["staff_members"]})

    def test_manager_cannot_assign_other_hospital_branch_and_no_partial_user(self):
        response = self._post("v9_doc_bad", [self.bb])
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="v9_doc_bad").exists())


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class StaffTrashTests(TestCase):
    """سلة محذوفات المستخدمين: حذف ناعم، استعادة، حذف نهائي للمالك فقط وبلا سجلات مرتبطة، وعزل بين المستشفيات."""

    PW = "Strong-Test-Password-123!"

    @classmethod
    def setUpTestData(cls):
        cls.ha, cls.ba = make_hospital(branches=2)
        cls.hb, cls.bb = make_hospital(branches=1)
        cls.mgr = make_staff("tr_mgr_a", UserRole.ADMIN, cls.ha, cls.ba, manager=True)
        cls.mgr_b = make_staff("tr_mgr_b", UserRole.ADMIN, cls.hb, cls.bb, manager=True)
        cls.nurse = make_staff("tr_nurse_a", UserRole.NURSE, cls.ha, cls.ba)
        cls.nurse_b = make_staff("tr_nurse_b", UserRole.NURSE, cls.hb, cls.bb)
        cls.owner = User.objects.create_superuser("tr_owner", "trowner@example.com", cls.PW)

    def _owner_login(self, hospital):
        self.client.force_login(self.owner)
        session = self.client.session
        session["mc_hospital"] = hospital.pk
        session.save()

    def test_manager_moves_to_trash_and_restores(self):
        self.client.force_login(self.mgr)
        r = self.client.post(reverse("accounts:staff_delete", args=[self.nurse.pk]))
        self.assertEqual(r.status_code, 302)
        self.nurse.refresh_from_db()
        self.assertFalse(self.nurse.is_active)
        self.assertIsNotNone(self.nurse.deleted_at)
        self.assertEqual(self.nurse.deleted_by_id, self.mgr.pk)
        listing = self.client.get(reverse("accounts:staff_list"))
        self.assertNotIn("tr_nurse_a", {u.username for u in listing.context["staff_members"]})
        trash = self.client.get(reverse("accounts:staff_trash"))
        self.assertIn("tr_nurse_a", {u.username for u in trash.context["trashed"]})
        self.client.post(reverse("accounts:staff_restore", args=[self.nurse.pk]))
        self.nurse.refresh_from_db()
        self.assertTrue(self.nurse.is_active)
        self.assertIsNone(self.nurse.deleted_at)

    def test_manager_cannot_delete_other_hospital_or_protected_accounts(self):
        self.client.force_login(self.mgr)
        self.assertEqual(self.client.post(reverse("accounts:staff_delete", args=[self.nurse_b.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("accounts:staff_delete", args=[self.mgr_b.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("accounts:staff_delete", args=[self.mgr.pk])).status_code, 404)
        for user in (self.nurse_b, self.mgr_b, self.mgr):
            user.refresh_from_db()
            self.assertIsNone(user.deleted_at)

    def test_manager_cannot_restore_or_see_other_hospital_trash(self):
        User.objects.filter(pk=self.nurse_b.pk).update(is_active=False, deleted_at=timezone.now())
        self.client.force_login(self.mgr)
        self.assertEqual(self.client.post(reverse("accounts:staff_restore", args=[self.nurse_b.pk])).status_code, 404)
        trash = self.client.get(reverse("accounts:staff_trash"))
        self.assertNotIn("tr_nurse_b", {u.username for u in trash.context["trashed"]})

    def test_manager_cannot_purge(self):
        User.objects.filter(pk=self.nurse.pk).update(is_active=False, deleted_at=timezone.now())
        self.client.force_login(self.mgr)
        self.client.post(reverse("accounts:staff_purge", args=[self.nurse.pk]))
        self.assertTrue(User.objects.filter(pk=self.nurse.pk).exists())

    def test_trashed_user_cannot_log_in(self):
        self.client.force_login(self.mgr)
        self.client.post(reverse("accounts:staff_delete", args=[self.nurse.pk]))
        self.client.logout()
        self.assertFalse(self.client.login(username="tr_nurse_a", password="Strong-Test-Password-123!"))
        self.assertFalse(self.client.login(username="tr_nurse_a", password=self.PW))

    def test_owner_sees_all_hospitals_trash_and_purges_unlinked_account(self):
        User.objects.filter(pk=self.nurse.pk).update(is_active=False, deleted_at=timezone.now())
        User.objects.filter(pk=self.nurse_b.pk).update(is_active=False, deleted_at=timezone.now())
        self._owner_login(self.ha)
        trash = self.client.get(reverse("accounts:staff_trash"))
        names = {u.username for u in trash.context["trashed"]}
        self.assertIn("tr_nurse_a", names)
        self.assertIn("tr_nurse_b", names)
        self.client.post(reverse("accounts:staff_purge", args=[self.nurse.pk]))
        self.assertFalse(User.objects.filter(pk=self.nurse.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.nurse_b.pk).exists())

    def test_owner_purge_blocked_when_audit_records_exist(self):
        from medical_records.models import AuditLog

        AuditLog.objects.create(model_name="X", object_id="1", action="VIEW", performed_by=self.nurse, hospital=self.ha)
        User.objects.filter(pk=self.nurse.pk).update(is_active=False, deleted_at=timezone.now())
        self._owner_login(self.ha)
        self.client.post(reverse("accounts:staff_purge", args=[self.nurse.pk]))
        self.assertTrue(User.objects.filter(pk=self.nurse.pk).exists())

    def test_trash_action_is_audited_and_get_not_allowed(self):
        from medical_records.models import AuditLog

        self.client.force_login(self.mgr)
        self.assertEqual(self.client.get(reverse("accounts:staff_delete", args=[self.nurse.pk])).status_code, 405)
        self.client.post(reverse("accounts:staff_delete", args=[self.nurse.pk]))
        self.assertTrue(AuditLog.objects.filter(model_name="User", object_id=str(self.nurse.pk), action="DELETE").exists())

    def test_owner_can_trash_orphan_account_without_membership(self):
        orphan = User.objects.create_user("tr_orphan", password=self.PW, role=UserRole.NURSE)
        self._owner_login(self.ha)
        self.assertEqual(self.client.post(reverse("accounts:staff_delete", args=[orphan.pk])).status_code, 302)
        orphan.refresh_from_db()
        self.assertIsNotNone(orphan.deleted_at)


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class SingleBranchManagerCatalogTests(TestCase):
    """مستشفى واحد بفرع واحد (الحالة الشائعة عند البداية): ما ينشئه مدير الفرع يجب أن يظهر له (كان يختفي لأن branch_ids=None)."""

    @classmethod
    def setUpTestData(cls):
        cls.h, cls.b = make_hospital(branches=1)
        cls.mgr = make_staff("v12_single_mgr", UserRole.ADMIN, cls.h, cls.b, manager=True)

    def test_manager_adds_clinic_and_specialty_and_sees_them(self):
        self.client.force_login(self.mgr)
        r = self.client.post(reverse("departments:clinic_add"), {"name": "عيادة جديدة", "location": "الطابق 1", "is_active": "on"})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        r = self.client.post(reverse("departments:specialty_add"), {"name": "تخصص جديد", "description": "", "is_active": "on"})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        clinics = self.client.get(reverse("departments:clinic_list")).context["clinics"]
        self.assertIn("عيادة جديدة", {c.name for c in clinics})
        specialties = self.client.get(reverse("departments:specialty_list")).context["specialties"]
        self.assertIn("تخصص جديد", {sp.name for sp in specialties})
        from departments.models import Clinic

        self.assertEqual(Clinic._base_manager.get(name="عيادة جديدة").branch_id, self.b.pk)

    def test_doctor_form_lists_branch_specialties_for_manager_and_owner(self):
        from departments.models import Specialty

        Specialty._base_manager.create(branch=self.b, name="تخصص ظاهر", is_active=True)
        other_h, other_b = make_hospital(branches=1)
        Specialty._base_manager.create(branch=other_b, name="تخصص مستشفى آخر", is_active=True)
        self.client.force_login(self.mgr)
        names = {sp.name for sp in self.client.get(reverse("departments:doctor_add")).context["form"].fields["specialties"].queryset}
        self.assertEqual(names, {"تخصص ظاهر"})
        owner = User.objects.create_superuser("v12_owner", "v12owner@example.com", "Strong-Test-Password-123!")
        self.client.force_login(owner)
        session = self.client.session
        session["mc_hospital"] = self.h.pk
        session.save()
        names = {sp.name for sp in self.client.get(reverse("departments:doctor_add")).context["form"].fields["specialties"].queryset}
        self.assertEqual(names, {"تخصص ظاهر"})

    def test_owner_single_branch_hospital_gets_full_admin_dashboard(self):
        owner = User.objects.create_superuser("v12_owner2", "v12owner2@example.com", "Strong-Test-Password-123!")
        self.client.force_login(owner)
        session = self.client.session
        session["mc_hospital"] = self.h.pk
        session.save()
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("dashboard/home.html", [t.name for t in response.templates])
        self.assertNotIn("dashboard/branch_home.html", [t.name for t in response.templates])
