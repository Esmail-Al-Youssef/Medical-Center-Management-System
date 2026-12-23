from core.test_utils import make_hospital
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings, tag

from accounts.models import UserRole
from core.branches import main_branch
from core.models import Branch, Hospital
from core import branches as br
from tenancy.models import HospitalMembership, MembershipRole

User = get_user_model()


def make_user(username, role=UserRole.RECEPTIONIST):
    user = User(username=username, role=role, is_active=True)
    user.set_unusable_password()
    user.save()
    return user


class HospitalBackfillTests(TestCase):
    """الهجرة تنشئ المستشفى الحالي وتربط به كل الفروع الموجودة."""

    def test_migration_created_the_current_hospital(self):
        hospital = Hospital.objects.get(name="مركز طبي")
        self.assertEqual(hospital.governorate, "IDLIB")
        self.assertTrue(hospital.is_active)

    def test_every_existing_branch_belongs_to_a_hospital(self):
        main = main_branch()
        self.assertIsNotNone(main.hospital_id)
        self.assertFalse(Branch.objects.filter(hospital__isnull=True).exists())

    def test_branch_without_hospital_is_refused_never_guessed(self):
        with self.assertRaises(ValueError):
            Branch.objects.create(name="فرع بلا مستشفى")
        self.assertFalse(Branch.objects.filter(name="فرع بلا مستشفى").exists())

    def test_branch_belongs_to_exactly_one_hospital(self):
        field = Branch._meta.get_field("hospital")
        self.assertTrue(field.many_to_one)
        self.assertFalse(field.many_to_many)


class MembershipTests(TestCase):
    def setUp(self):
        self.h1 = Hospital.objects.get(name="مركز طبي")
        self.h2 = Hospital.objects.create(name="مستشفى آخر")
        self.b1 = Branch.objects.create(name="فرع أ", hospital=self.h1)
        self.b2 = Branch.objects.create(name="فرع ب", hospital=self.h2)

    def test_user_has_a_single_membership(self):
        user = make_user("tn_single")
        HospitalMembership.objects.create(user=user, hospital=self.h1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            HospitalMembership.objects.create(user=user, hospital=self.h2)

    def test_only_one_primary_manager_per_hospital(self):
        HospitalMembership.objects.create(user=make_user("tn_p1"), hospital=self.h1, role=MembershipRole.PRIMARY)
        HospitalMembership.objects.create(user=make_user("tn_a1"), hospital=self.h1, role=MembershipRole.ASSISTANT)
        HospitalMembership.objects.create(user=make_user("tn_a2"), hospital=self.h1, role=MembershipRole.ASSISTANT)
        with self.assertRaises(IntegrityError), transaction.atomic():
            HospitalMembership.objects.create(user=make_user("tn_p2"), hospital=self.h1, role=MembershipRole.PRIMARY)
        # مستشفى آخر له مديره الأساسي الخاص
        HospitalMembership.objects.create(user=make_user("tn_p3"), hospital=self.h2, role=MembershipRole.PRIMARY)

    def test_assignment_inside_own_hospital_is_allowed(self):
        user = make_user("tn_ok")
        HospitalMembership.objects.create(user=user, hospital=self.h1)
        user.branches.add(self.b1)
        self.assertEqual(user.branches.count(), 1)

    def test_assignment_to_another_hospitals_branch_is_rejected(self):
        user = make_user("tn_bad")
        HospitalMembership.objects.create(user=user, hospital=self.h1)
        # add() يعمل داخل atomic(savepoint=False): أي استثناء فيه يُعلّم معاملة الاختبار الخارجية بالفشل؛ نعزله بنقطة حفظ.
        with self.assertRaises(ValidationError), transaction.atomic():
            user.branches.add(self.b2)
        self.assertEqual(user.branches.count(), 0)

    def test_new_branch_goes_to_the_primary_manager(self):
        primary = make_user("tn_prim", UserRole.ADMIN)
        HospitalMembership.objects.create(user=primary, hospital=self.h1, role=MembershipRole.PRIMARY)
        branch = Branch.objects.create(name="فرع إضافي", hospital=self.h1)
        self.assertIn(branch, primary.branches.all())


class FailClosedTests(TestCase):
    def setUp(self):
        self.h1 = Hospital.objects.get(name="مركز طبي")
        self.h2 = Hospital.objects.create(name="مستشفى آخر")
        self.b1 = br.main_branch(self.h1)
        self.b2 = Branch.objects.create(name="فرع المستشفى الآخر", hospital=self.h2, is_main=True)

    def test_main_branch_is_per_hospital(self):
        self.assertEqual(br.main_branch(self.h1), self.b1)
        self.assertEqual(br.main_branch(self.h2), self.b2)

    def test_main_branch_without_context_is_refused_when_many_hospitals(self):
        with self.assertRaises(br.NoHospitalContext):
            br.main_branch()

    def test_no_context_scope_returns_nothing(self):
        self.assertEqual(br.scope_current(Branch.objects.all()).count(), 0)

    def test_unscoped_context_is_explicit(self):
        with br.unscoped():
            self.assertGreaterEqual(br.scope_current(Branch.objects.all()).count(), 2)

    def test_staff_sees_only_own_hospital_branches(self):
        user = make_user("tn_staff")
        HospitalMembership.objects.create(user=user, hospital=self.h1)
        user.branches.add(self.b1)
        self.assertEqual(br.allowed_branches(user), [self.b1])

    def test_staff_without_membership_sees_nothing(self):
        self.assertEqual(br.allowed_branches(make_user("tn_nomem")), [])

    def test_unassigned_staff_with_several_branches_sees_nothing(self):
        Branch.objects.create(name="فرع ثانٍ", hospital=self.h1)
        user = make_user("tn_unassigned")
        HospitalMembership.objects.create(user=user, hospital=self.h1)
        self.assertEqual(br.allowed_branches(user), [])


class ApiIsolationTests(TestCase):
    def setUp(self):
        import datetime

        from django.urls import reverse
        from integrations.models import ApiKey
        from patients.models import Patient

        self.reverse = reverse
        self.h1 = Hospital.objects.get(name="مركز طبي")
        self.h2 = Hospital.objects.create(name="مستشفى API")
        self.b2 = Branch.objects.create(name="فرع API", hospital=self.h2, is_main=True)
        self.patient2 = Patient.objects.create(
            full_name="مريض آخر", birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0999", branch=self.b2
        )
        _key, self.raw1 = ApiKey.issue(name="k1", scopes="patients:read", hospital=self.h1)

    def test_key_cannot_read_other_hospitals_patient(self):
        response = self.client.get(
            self.reverse("api_patients"), {"medical_number": self.patient2.medical_number},
            HTTP_AUTHORIZATION=f"Bearer {self.raw1}",
        )
        self.assertEqual(response.status_code, 404)

    def test_key_without_hospital_cannot_be_issued_when_many_hospitals(self):
        from django.core.exceptions import ValidationError
        from integrations.models import ApiKey

        with self.assertRaises(ValidationError):
            ApiKey.issue(name="k0", scopes="patients:read", hospital=None)
        self.assertFalse(ApiKey.objects.filter(name="k0").exists())


from django.test import override_settings  # noqa: E402


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class StrictFailClosedTests(TestCase):
    """الوضع الآمن: لا تخمين لمستشفى/فرع/عضوية، حتى مع مستشفى واحد وفرع واحد."""

    def setUp(self):
        self.hospital = make_hospital()[0]
        self.branch = Branch.objects.filter(hospital=self.hospital, is_main=True).first()

    def test_new_user_gets_no_membership_and_no_branches(self):
        user = get_user_model().objects.create_user("strict_staff", password="Strong-Test-Password-123!", role=UserRole.RECEPTIONIST)
        self.assertFalse(HospitalMembership.objects.filter(user=user).exists())
        self.assertIsNone(br.user_hospital(user))
        self.assertEqual(br.allowed_branches(user, self.hospital), [])

    def test_main_branch_without_context_is_refused(self):
        with self.assertRaises(br.NoHospitalContext):
            main_branch()

    def test_scoped_queries_return_nothing_without_context(self):
        from patients.models import Patient

        self.assertEqual(Patient.objects.count(), 0)
        with br.unscoped():
            self.assertEqual(Patient.objects.count(), Patient._base_manager.count())

    def test_explicit_assignment_is_the_only_way_to_see_a_branch(self):
        user = get_user_model().objects.create_user("strict_nurse", password="Strong-Test-Password-123!", role=UserRole.NURSE)
        HospitalMembership.objects.create(user=user, hospital=self.hospital, role=MembershipRole.STAFF)
        user.branches.add(self.branch)
        self.assertEqual([b.pk for b in br.allowed_branches(user, self.hospital)], [self.branch.pk])


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class AssistantManagerUiTests(TestCase):
    PW = "Strong-Test-Password-123!"

    def setUp(self):
        from django.urls import reverse

        self.reverse = reverse
        self.h1 = make_hospital()[0]
        self.b1 = Branch.objects.filter(hospital=self.h1, is_main=True).first()
        self.b1b = Branch.objects.create(name="فرع ثانٍ", hospital=self.h1)
        self.h2 = Hospital.objects.create(name="مستشفى آخر")
        self.b2 = Branch.objects.create(name="فرع المستشفى الآخر", hospital=self.h2, is_main=True)
        U = get_user_model()
        self.primary = U.objects.create_user("pm1", password=self.PW, role=UserRole.ADMIN, is_branch_manager=True)
        HospitalMembership.objects.create(user=self.primary, hospital=self.h1, role="PRIMARY")
        self.primary.branches.add(self.b1, self.b1b)
        self.primary2 = U.objects.create_user("pm2", password=self.PW, role=UserRole.ADMIN, is_branch_manager=True)
        HospitalMembership.objects.create(user=self.primary2, hospital=self.h2, role="PRIMARY")
        self.primary2.branches.add(self.b2)
        self.client.force_login(self.primary)

    def _data(self, **kw):
        data = {"username": "asst1", "first_name": "أ", "last_name": "ب", "email": "", "password1": self.PW, "password2": self.PW,
                "branches": [self.b1.pk], "features": []}
        data.update(kw)
        return data

    def test_primary_creates_assistant_with_selected_branch_and_no_features_by_default(self):
        from accounts.models import ManagerAccess
        from medical_records.models import AuditLog

        r = self.client.post(self.reverse("tenancy:assistant_add"), self._data())
        self.assertEqual(r.status_code, 302)
        a = get_user_model().objects.get(username="asst1")
        self.assertEqual(a.hospital_membership.role, "ASSISTANT")
        self.assertEqual(list(a.branches.values_list("pk", flat=True)), [self.b1.pk])
        self.assertFalse(ManagerAccess.objects.filter(user=a).exists())
        self.assertTrue(AuditLog.objects.filter(model_name="AssistantManager", object_id=str(a.pk)).exists())

    def test_branch_of_other_hospital_is_rejected(self):
        r = self.client.post(self.reverse("tenancy:assistant_add"), self._data(branches=[self.b2.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username="asst1").exists())

    def test_assistant_and_other_hospital_primary_cannot_manage(self):
        self.client.post(self.reverse("tenancy:assistant_add"), self._data())
        a = get_user_model().objects.get(username="asst1")
        self.client.force_login(a)  # المساعد: ممنوع (رفض أو تحويل) ولا يرى القائمة
        resp = self.client.get(self.reverse("tenancy:assistant_list"))
        self.assertIn(resp.status_code, (302, 403))
        self.client.force_login(self.primary2)  # أساسي مستشفى آخر: قائمته الخاصة فقط، لا مساعدو هذا المستشفى
        resp = self.client.get(self.reverse("tenancy:assistant_list"))
        if resp.status_code == 200:
            self.assertNotIn("asst1", resp.content.decode())
        else:
            self.assertIn(resp.status_code, (302, 403))
        self.client.force_login(self.primary2)
        self.assertEqual(self.client.post(self.reverse("tenancy:assistant_toggle", args=[a.pk])).status_code, 404)
        self.assertEqual(self.client.get(self.reverse("tenancy:assistant_edit", args=[a.pk])).status_code, 404)

    def test_primary_cannot_be_edited_as_assistant(self):
        self.client.force_login(self.primary)
        self.assertEqual(self.client.get(self.reverse("tenancy:assistant_edit", args=[self.primary.pk])).status_code, 404)

    def test_assistant_without_grant_is_denied_by_default(self):
        from core.permissions import manager_allows

        self.client.post(self.reverse("tenancy:assistant_add"), self._data())
        a = get_user_model().objects.get(username="asst1")
        key = next(iter(__import__("core.permissions", fromlist=["x"]).MANAGER_FEATURE_KEYS))
        self.assertFalse(manager_allows(a, key))


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class BranchAssignmentPathsTests(TestCase):
    """مسارات التعيين كلها محمية: forward، reverse (branch.staff.add)، set، وعبر المشغّلات على PostgreSQL للـ bulk."""

    def setUp(self):
        self.h1 = make_hospital()[0]
        self.b1 = Branch.objects.filter(hospital=self.h1, is_main=True).first()
        self.h2 = Hospital.objects.create(name="مستشفى ثانٍ")
        self.b2 = Branch.objects.create(name="ف٢", hospital=self.h2, is_main=True)
        self.u = get_user_model().objects.create_user("assign_u", password="Strong-Test-Password-123!", role=UserRole.NURSE)
        HospitalMembership.objects.create(user=self.u, hospital=self.h1, role="STAFF")

    def test_forward_reverse_and_set_refuse_cross_hospital(self):
        from django.db import transaction

        with self.assertRaises(ValidationError), transaction.atomic():
            self.u.branches.add(self.b2)
        with self.assertRaises(ValidationError), transaction.atomic():
            self.b2.staff.add(self.u)
        with self.assertRaises(ValidationError), transaction.atomic():
            self.u.branches.set([self.b1, self.b2])
        self.assertEqual(self.u.branches.count(), 0)

    def test_membership_hospital_cannot_change_while_assigned_elsewhere(self):
        self.u.branches.add(self.b1)
        m = self.u.hospital_membership
        m.hospital = self.h2
        with self.assertRaises(ValidationError):
            m.save()

    def test_through_bulk_create_blocked_by_db_trigger(self):
        from django.db import connection

        if connection.vendor != "postgresql":
            self.skipTest("المشغّلات تعمل على PostgreSQL فقط")
        Through = get_user_model().branches.through
        with self.assertRaises(Exception):
            with transaction.atomic():
                Through.objects.bulk_create([Through(user_id=self.u.pk, branch_id=self.b2.pk)])


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class AssistantVisibilityTests(AssistantManagerUiTests):
    """يرث الإعداد: الرابط للمدير الأساسي فقط، وأسماء الصلاحيات تُعرض (لا مجرد عددها)، والتدقيق يحمل المستشفى."""

    def test_sidebar_link_and_named_permissions_and_audit_hospital(self):
        from medical_records.models import AuditLog

        features = list(__import__("core.permissions", fromlist=["x"]).MANAGER_FEATURE_KEYS)[:1]
        self.client.post(self.reverse("tenancy:assistant_add"), self._data(features=features))
        listing = self.client.get(self.reverse("tenancy:assistant_list"))
        self.assertContains(listing, "asst1")
        self.assertNotContains(listing, "لا صلاحيات إدارية ممنوحة")
        self.assertEqual(AuditLog.objects.filter(model_name="AssistantManager").first().hospital_id, self.h1.pk)
        home = self.client.get(self.reverse("dashboard:home"), follow=True)
        self.assertContains(home, self.reverse("tenancy:assistant_list"))
        a = get_user_model().objects.get(username="asst1")
        self.client.force_login(a)
        self.assertNotContains(self.client.get(self.reverse("dashboard:home"), follow=True), self.reverse("tenancy:assistant_list"))
