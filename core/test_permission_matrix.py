"""مصفوفة الصلاحيات (صارمة): أساسي / مساعد / موظف / عضوية غير مؤكدة / تغيير الصفة / مالك المنصة."""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings, tag
from django.urls import reverse

from accounts.models import ManagerAccess, UserRole
from core.permissions import MANAGER_FEATURE_KEYS, manager_allows
from core.test_strict_isolation import PW, make_staff
from core.test_utils import make_hospital
from tenancy.models import HospitalMembership, MembershipRole

User = get_user_model()


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class PermissionMatrixTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.h, cls.b = make_hospital()
        cls.primary = make_staff("pm_primary", UserRole.ADMIN, cls.h, cls.b, manager=True)
        cls.assistant = make_staff("pm_assistant", UserRole.ADMIN, cls.h, cls.b, manager=True,
                                   membership_role=MembershipRole.ASSISTANT)

    def test_primary_has_all_features_by_default(self):
        self.assertTrue(all(manager_allows(self.primary, k) for k in MANAGER_FEATURE_KEYS))

    def test_assistant_has_nothing_unless_explicitly_granted(self):
        self.assertFalse(any(manager_allows(self.assistant, k) for k in MANAGER_FEATURE_KEYS))
        key = MANAGER_FEATURE_KEYS[0]
        ManagerAccess.objects.create(user=self.assistant, feature=key, allowed=True)
        from core.permissions import clear_manager_cache
        clear_manager_cache(self.assistant.pk)
        self.assertTrue(manager_allows(self.assistant, key))
        self.assertFalse(any(manager_allows(self.assistant, k) for k in MANAGER_FEATURE_KEYS if k != key))

    def test_manager_account_without_membership_gets_nothing(self):
        legacy = User.objects.create_user("pm_legacy", password=PW, role=UserRole.ADMIN, is_branch_manager=True)
        self.assertFalse(any(manager_allows(legacy, k) for k in MANAGER_FEATURE_KEYS))

    def test_manager_flag_with_staff_membership_gets_nothing(self):
        u = make_staff("pm_staffmgr", UserRole.ADMIN, self.h, self.b, manager=True,
                       membership_role=MembershipRole.STAFF)
        self.assertFalse(any(manager_allows(u, k) for k in MANAGER_FEATURE_KEYS))

    def test_role_change_does_not_keep_old_grants(self):
        key = MANAGER_FEATURE_KEYS[0]
        ManagerAccess.objects.create(user=self.assistant, feature=key, allowed=True)
        m = HospitalMembership.objects.get(user=self.assistant)
        m.role = MembershipRole.STAFF
        m.save()
        m.role = MembershipRole.ASSISTANT
        m.save()
        self.assertFalse(ManagerAccess.objects.filter(user=self.assistant, allowed=True).exists())
        self.assertFalse(manager_allows(self.assistant, key))

    def test_platform_owner_has_no_clinical_access(self):
        owner = User.objects.create_superuser("pm_owner", password=PW)
        self.client.force_login(owner)
        for name in ("patients:patient_list", "billing:invoice_list", "pharmacy:medication_list", "accounting:session_list"):
            try:
                url = reverse(name)
            except Exception:
                continue
            self.assertIn(self.client.get(url).status_code, (302, 403, 404), name)
