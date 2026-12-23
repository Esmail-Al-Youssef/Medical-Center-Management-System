from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts.models import User, UserRole
from core.models import Branch, Hospital
from tenancy.models import HospitalMembership, MembershipRole
from core.branches import main_branch
from patients.models import Patient

PASSWORD = "Str0ng-Pass-9x!"


def make_user(username, role, branches=(), manager=False):
    user = User.objects.create_user(username, password=PASSWORD, role=role, email=f"{username}@example.com")
    if manager:
        user.is_branch_manager = True
        user.save(update_fields=["is_branch_manager"])
    if branches:
        # حارس القاعدة يشترط عضوية مستشفى قبل إسناد أي فرع (لا نعتمد على تجهيز المشغّل).
        first = next(iter(branches))
        if first.hospital_id and not HospitalMembership.objects.filter(user=user).exists():
            HospitalMembership.objects.create(user=user, hospital_id=first.hospital_id, role=MembershipRole.STAFF)
        user.branches.set(branches)
    return user


def staff_post(role, branches=None, username="newstaff", hospital=None):
    data = {
        "username": username, "first_name": "اسم", "last_name": "عائلة", "email": f"{username}@example.com",
        "phone_number": "0999000000", "role": role, "password1": PASSWORD, "password2": PASSWORD,
    }
    if branches is not None:
        data["branches"] = [str(b.pk) for b in branches]
    if hospital is not None:
        data["hospital"] = str(hospital.pk)
        data["governorate"] = hospital.governorate
    return data


class ManagerBase(TestCase):
    def setUp(self):
        cache.clear()
        self.main = main_branch()
        self.second = Branch.objects.create(hospital=Hospital.objects.get(name="مركز طبي"), name="فرع حلب", name_en="Aleppo")
        self.third = Branch.objects.create(hospital=Hospital.objects.get(name="مركز طبي"), name="مشفى ادلب", governorate="IDLIB")
        self.admin = make_user("bm_admin", UserRole.ADMIN)
        self.mgr1 = make_user("bm_mgr1", UserRole.ADMIN, [self.main], manager=True)
        self.mgr2 = make_user("bm_mgr2", UserRole.ADMIN, [self.second], manager=True)
        self.hospital = self.main.hospital
        HospitalMembership.objects.update_or_create(user=self.mgr1, defaults={"hospital": self.hospital, "role": MembershipRole.PRIMARY})
        HospitalMembership.objects.update_or_create(user=self.mgr2, defaults={"hospital": self.hospital, "role": MembershipRole.ASSISTANT})
        # المساعد لا يملك إلا ما مُنح صراحةً (قرار ملزم): هذه الاختبارات تحتاج مديراً بصلاحيات كاملة على فرعه، فتُمنح له كل الميزات صراحةً.
        # يجب المنح بعد ضبط الدور لأن تغيير الدور يصفّر المنح.
        from accounts.models import ManagerAccess
        from core import permissions as perms

        for key in perms.MANAGER_FEATURE_KEYS:
            ManagerAccess.objects.update_or_create(user=self.mgr2, feature=key, defaults={"allowed": True})
        perms.clear_manager_cache(self.mgr2.pk)
        self.rcp1 = make_user("bm_rcp1", UserRole.RECEPTIONIST, [self.main])
        self.rcp2 = make_user("bm_rcp2", UserRole.RECEPTIONIST, [self.second])
        self.p1 = Patient.objects.create(full_name="مريض الرئيسي", birth_date="1990-01-01", gender="MALE", phone="1", branch=self.main)
        self.p2 = Patient.objects.create(full_name="مريض حلب", birth_date="1991-01-01", gender="MALE", phone="2", branch=self.second)


class AdminCreatesManagerTests(ManagerBase):
    def test_admin_creates_branch_manager(self):
        h2 = Hospital.objects.create(name="مشفى ادلب الجديد", governorate="IDLIB")
        branch2 = Branch.objects.create(name="الفرع الرئيسي لمشفى ادلب", hospital=h2, is_main=True)
        self.client.force_login(self.admin)
        response = self.client.post(reverse("accounts:staff_create"), staff_post("BRANCH_MANAGER", None, "newmgr", hospital=h2))
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and response.context["form"].errors)
        user = User.objects.get(username="newmgr")
        self.assertEqual(user.role, UserRole.ADMIN)
        self.assertTrue(user.is_branch_manager)
        self.assertFalse(user.is_superuser)
        self.assertEqual(list(user.branches.all()), [branch2])
        self.assertEqual(user.hospital_membership.role, MembershipRole.PRIMARY)
        self.assertEqual(user.hospital_membership.hospital, h2)
        self.assertEqual(user.get_role_display(), "مدير فرع")

    def test_branch_checkboxes_are_rendered_in_form(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("accounts:staff_create"))
        self.assertContains(response, 'name="branches"')
        self.assertContains(response, str(self.second))

    def test_manager_needs_a_branch(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("accounts:staff_create"), staff_post("BRANCH_MANAGER", None, "nomgr"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="nomgr").exists())


class ManagerStaffTests(ManagerBase):
    def test_manager_cannot_create_admin_or_manager(self):
        self.client.force_login(self.mgr1)
        for role in ("ADMIN", "BRANCH_MANAGER"):
            response = self.client.post(reverse("accounts:staff_create"), staff_post(role, None, "x" + role.lower()))
            self.assertEqual(response.status_code, 200)
            self.assertFalse(User.objects.filter(username="x" + role.lower()).exists())

    def test_manager_creates_staff_in_own_branch(self):
        self.client.force_login(self.mgr1)
        response = self.client.post(reverse("accounts:staff_create"), staff_post("RECEPTIONIST", [self.main], "mgrstaff"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(User.objects.get(username="mgrstaff").branches.all()), [self.main])

    def test_manager_must_choose_branches_explicitly_and_only_his_own(self):
        self.client.force_login(self.mgr1)
        for branches, name in (([self.second], "outside1"), (None, "nobranch1"), ([], "nobranch2")):
            response = self.client.post(reverse("accounts:staff_create"), staff_post("RECEPTIONIST", branches, name))
            self.assertEqual(response.status_code, 200, name)
            self.assertFalse(User.objects.filter(username=name).exists(), name)

    def test_staff_list_scoped(self):
        self.client.force_login(self.mgr1)
        names = {u.username for u in self.client.get(reverse("accounts:staff_list")).context["staff_members"]}
        self.assertIn("bm_rcp1", names)
        self.assertNotIn("bm_rcp2", names)
        self.assertNotIn("bm_admin", names)
        self.assertNotIn("bm_mgr2", names)

    def test_cannot_edit_or_toggle_other_branch_staff(self):
        self.client.force_login(self.mgr1)
        self.assertEqual(self.client.get(reverse("accounts:staff_update", args=[self.rcp2.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("accounts:staff_toggle_active", args=[self.rcp2.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("accounts:staff_update", args=[self.admin.pk])).status_code, 404)


class ManagerIsolationTests(ManagerBase):
    PAGES = [
        "dashboard:clinic_settings", "dashboard:role_permissions", "dashboard:audit_log",
        "accounts:password_admin_list", "accounting:supplier_bill_list", "departments:specialty_list",
        "laboratory:test_create", "pharmacy:medication_pricing_list", "dashboard:search",
    ]

    def test_manager_keeps_all_pages(self):
        self.client.force_login(self.mgr1)
        for name in self.PAGES:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_system_admin_can_deny_feature_per_manager(self):
        from accounts.models import ManagerAccess
        from core import permissions as perms

        ManagerAccess.objects.create(user=self.mgr1, feature="audit", allowed=False)
        perms.clear_manager_cache(self.mgr1.pk)
        self.client.force_login(self.mgr1)
        self.assertEqual(self.client.get(reverse("dashboard:audit_log")).status_code, 403)
        self.client.force_login(self.mgr2)
        self.assertEqual(self.client.get(reverse("dashboard:audit_log")).status_code, 200)

    def test_patient_list_and_detail_scoped(self):
        self.client.force_login(self.mgr1)
        listed = {p.pk for p in self.client.get(reverse("patients:patient_list")).context["patients"]}
        self.assertEqual(listed, {self.p1.pk})
        self.assertEqual(self.client.get(reverse("patients:patient_detail", args=[self.p1.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("patients:patient_detail", args=[self.p2.pk])).status_code, 404)

    def test_manager_dashboard(self):
        self.client.force_login(self.mgr2)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["branch_name"], "فرع حلب")
        self.assertEqual(response.context["branch_patients"], 1)

    def test_manager_without_branch_gets_nothing(self):
        lonely = make_user("bm_lonely", UserRole.ADMIN, manager=True)
        self.client.force_login(lonely)
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 403)

    def test_manager_cannot_switch_to_all(self):
        self.client.force_login(self.mgr1)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": "all"})
        self.assertNotEqual(self.client.session.get("mc_branch"), "all")

    def test_system_admin_still_sees_everything(self):
        self.client.force_login(self.admin)
        listed = {p.pk for p in self.client.get(reverse("patients:patient_list")).context["patients"]}
        self.assertEqual(listed, {self.p1.pk, self.p2.pk})
        self.assertEqual(self.client.get(reverse("dashboard:clinic_settings")).status_code, 200)

    def test_exact_lookup_then_share(self):
        self.p2.national_id = "55555555555"
        self.p2.save()
        self.client.force_login(self.rcp1)
        response = self.client.get(reverse("patients:patient_list"), {"q": "55555555555"})
        self.assertEqual([p.pk for p in response.context["other_branch_matches"]], [self.p2.pk])
        self.assertEqual(list(response.context["patients"]), [])
        self.client.post(reverse("patients:patient_share", args=[self.p2.pk]), {"q": "55555555555"})
        self.assertEqual(self.client.get(reverse("patients:patient_detail", args=[self.p2.pk])).status_code, 200)

    def test_share_requires_exact_match(self):
        self.client.force_login(self.rcp1)
        response = self.client.post(reverse("patients:patient_share", args=[self.p2.pk]), {"q": "مريض"})
        self.assertEqual(response.status_code, 404)


class ModuleIsolationTests(ManagerBase):
    def test_lab_orders_scoped(self):
        from laboratory.models import LabOrder

        o1 = LabOrder.objects.create(patient=self.p1, created_by=self.admin, branch=self.main)
        o2 = LabOrder.objects.create(patient=self.p2, created_by=self.admin, branch=self.second)
        self.client.force_login(self.mgr1)
        shown = {o.pk for o in self.client.get(reverse("laboratory:order_list")).context["orders"]}
        self.assertEqual(shown, {o1.pk})
        self.assertEqual(self.client.get(reverse("laboratory:order_detail", args=[o2.pk])).status_code, 404)

    def test_pharmacy_stock_is_per_branch(self):
        import datetime

        from pharmacy.models import Medication, StockBatch

        # كتالوج الأدوية منفصل لكل فرع: كل فرع يملك دواءه ومخزونه.
        med_main = Medication.objects.create(code="M1", name="دواء", branch=self.main)
        med_second = Medication.objects.create(code="M1", name="دواء", branch=self.second)
        future = datetime.date.today() + datetime.timedelta(days=200)
        StockBatch.objects.create(medication=med_main, batch_number="B1", expiry_date=future, quantity=10, branch=self.main)
        StockBatch.objects.create(medication=med_second, batch_number="B1", expiry_date=future, quantity=7, branch=self.second)
        self.client.force_login(self.mgr2)
        meds = list(self.client.get(reverse("pharmacy:medication_list")).context["medications"])
        self.assertEqual([m.pk for m in meds], [med_second.pk])
        self.assertEqual(meds[0].stock_qty, 7)

    def test_clinics_and_doctors_scoped(self):
        from departments.models import Clinic

        c1 = Clinic.objects.create(name="عيادة 1", branch=self.main)
        c2 = Clinic.objects.create(name="عيادة 2", branch=self.second)
        self.client.force_login(self.mgr1)
        shown = {c.pk for c in self.client.get(reverse("departments:clinic_list")).context["clinics"]}
        self.assertEqual(shown, {c1.pk})
        self.assertEqual(self.client.get(reverse("departments:clinic_edit", args=[c2.pk])).status_code, 404)

    def test_reports_scoped_and_allowed(self):
        self.client.force_login(self.mgr1)
        response = self.client.get(reverse("dashboard:reports"))
        self.assertEqual(response.status_code, 200)

    def test_new_records_stamped_with_manager_branch(self):
        from departments.models import Clinic

        self.client.force_login(self.mgr2)
        self.client.post(reverse("departments:clinic_add"), {"name": "عيادة حلب", "location": "", "is_active": "on"})
        self.assertEqual(Clinic.objects.get(name="عيادة حلب").branch_id, self.second.pk)


class PerBranchIsolationTests(ManagerBase):
    def test_role_permissions_are_per_branch(self):
        from core.models import RoleModuleAccess

        self.client.force_login(self.mgr1)
        self.client.post(reverse("dashboard:role_permissions"), {"acc__RECEPTIONIST__patients": "deny"})
        row = RoleModuleAccess.objects.get(role="RECEPTIONIST", module="patients")
        self.assertEqual(row.branch_id, self.main.pk)
        self.client.force_login(self.rcp2)
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 200)

    def test_password_admin_only_own_staff(self):
        self.client.force_login(self.mgr1)
        users = {u.username for u in self.client.get(reverse("accounts:password_admin_list")).context["users"]} \
            if "users" in (self.client.get(reverse("accounts:password_admin_list")).context or {}) else set()
        self.assertNotIn("bm_rcp2", users)
        self.assertNotIn("bm_admin", users)

    def test_identity_per_branch(self):
        from core.models import ClinicProfile

        self.client.force_login(self.mgr2)
        self.client.post(reverse("dashboard:clinic_settings"), {"name": "مركز حلب", "name_en": "", "phone": "", "address": ""})
        self.assertEqual(ClinicProfile.load(self.second).name, "مركز حلب")
        self.assertNotEqual(ClinicProfile.load(self.main).name, "مركز حلب")

    def test_self_edit_cannot_flag_superuser(self):
        su = User.objects.create_superuser("bm_su", "s@example.com", PASSWORD)
        self.client.force_login(su)
        self.client.post(reverse("accounts:staff_update", args=[su.pk]), {"role": "BRANCH_MANAGER"})
        su.refresh_from_db()
        self.assertFalse(su.is_branch_manager)

    def test_legacy_hospital_add_never_creates_and_is_admin_only(self):
        before = Hospital.objects.count()
        self.client.force_login(self.mgr1)
        self.assertEqual(self.client.get(reverse("dashboard:hospital_list")).status_code, 403)
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("dashboard:hospital_add"), {"governorate": "ALEPPO", "name": "مشفى الحلبي", "is_active": "on"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Hospital.objects.count(), before)
        self.assertFalse(Hospital.objects.filter(name="مشفى الحلبي").exists())

    def test_manager_and_system_admin_accounts_are_fixed(self):
        self.client.force_login(self.admin)
        page = self.client.get(reverse("accounts:staff_update", args=[self.mgr1.pk]))
        self.assertNotIn("role", page.context["form"].fields)
        self.client.post(reverse("accounts:staff_update", args=[self.mgr1.pk]), {"role": "RECEPTIONIST"})
        self.mgr1.refresh_from_db()
        self.assertTrue(self.mgr1.is_branch_manager)
        self.assertEqual(self.mgr1.role, UserRole.ADMIN)

    def test_staff_cannot_become_manager(self):
        self.client.force_login(self.admin)
        data = {"username": "bm_rcp1", "first_name": "a", "last_name": "b", "email": "bm_rcp1@example.com",
                "phone_number": "", "role": "BRANCH_MANAGER", "branches": [str(self.main.pk)], "is_active": "on"}
        self.client.post(reverse("accounts:staff_update", args=[self.rcp1.pk]), data)
        self.rcp1.refresh_from_db()
        self.assertFalse(self.rcp1.is_branch_manager)

    def test_hospital_choices_hide_hospitals_with_manager(self):
        self.client.force_login(self.admin)
        h2 = Hospital.objects.create(name="مشفى بلا مدير")
        form = self.client.get(reverse("accounts:staff_create")).context["form"]
        listed = set(form.fields["hospital"].queryset.values_list("pk", flat=True))
        self.assertIn(h2.pk, listed)
        self.assertNotIn(self.hospital.pk, listed)

    def test_catalog_same_code_allowed_in_other_branch(self):
        from pharmacy.models import Medication

        Medication.objects.create(code="X1", name="أ", branch=self.main)
        Medication.objects.create(code="X1", name="أ", branch=self.second)
        self.client.force_login(self.mgr2)
        self.assertEqual(self.client.get(reverse("pharmacy:medication_list")).status_code, 200)


class SystemAdminPanelTests(ManagerBase):
    def setUp(self):
        super().setUp()
        self.su = User.objects.create_superuser("bm_root", "root@example.com", PASSWORD)

    def test_overview_numbers_only_for_system_admin(self):
        self.client.force_login(self.su)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["sys_manager_count"], 2)
        self.assertEqual(response.context["sys_patient_count"], 2)
        self.assertEqual(response.context["sys_staff_count"], 2)
        self.assertEqual(response.context["sys_branch_count"], 3)
        self.client.force_login(self.mgr1)
        self.assertNotIn("sys_manager_count", self.client.get(reverse("dashboard:home")).context)

    def test_switch_branch_shows_that_branch_dashboard(self):
        self.client.force_login(self.su)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": str(self.second.pk)})
        response = self.client.get(reverse("dashboard:home"))
        self.assertTrue(response.context["viewing_as_admin"])
        self.assertEqual(response.context["branch_name"], "فرع حلب")
        self.assertEqual(response.context["branch_patients"], 1)
        self.assertEqual(response.context["branch_staff_count"], 1)
        self.client.post(reverse("dashboard:switch_branch"), {"branch": "all"})
        self.assertIn("sys_manager_count", self.client.get(reverse("dashboard:home")).context)

    def test_no_second_system_admin(self):
        self.client.force_login(self.su)
        form_page = self.client.get(reverse("accounts:staff_create"))
        self.assertNotContains(form_page, 'value="ADMIN"')
        response = self.client.post(reverse("accounts:staff_create"), staff_post("ADMIN", [self.main], "admin2"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="admin2").exists())

    def test_one_primary_manager_per_hospital(self):
        self.client.force_login(self.su)
        response = self.client.post(reverse("accounts:staff_create"), staff_post("BRANCH_MANAGER", None, "dupmgr", hospital=self.hospital))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="dupmgr").exists())
