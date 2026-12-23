from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import RequestFactory, TestCase
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from accounts.models import UserRole
from core import permissions as perms
from core.mixins import RoleRequiredMixin
from core.models import RoleModuleAccess
from medical_records.models import AuditLog

User = get_user_model()


def make(role):
    user = User(username="perm_" + role.lower(), role=role, is_active=True)
    user.set_unusable_password()
    user.save()
    return user


class PermissionsBase(TestCase):
    def setUp(self):
        cache.clear()
        self.users = {role: make(role) for role in [r for r, _l in UserRole.choices]}
        from core.branches import main_branch

        self.mgr = User(username="perm_mgr", role="ADMIN", is_active=True, is_branch_manager=True)
        self.mgr.set_unusable_password()
        self.mgr.save()
        self.mgr.branches.set([main_branch()])

    def login(self, role):
        self.client.force_login(self.users[role])

    def set_override(self, role, module, allowed):
        RoleModuleAccess.objects.update_or_create(role=role, module=module, defaults={"allowed": allowed})
        perms.clear_cache()


class DefaultsMatchOriginalSidebarTests(PermissionsBase):
    """بلا أي تخصيص، يرى كل دور نفس بنود القائمة التي كان يراها قبل الميزة."""

    EXPECTED = {
        "ADMIN": {"patients", "appointments", "referrals", "followups", "laboratory", "pharmacy", "radiology", "reception", "billing", "accounting"},
        "RECEPTIONIST": {"patients", "appointments", "followups", "reception"},
        "DOCTOR": {"appointments", "referrals", "laboratory", "radiology", "reception"},
        "NURSE": {"appointments", "reception"},
        "FOLLOWUP_STAFF": {"followups"},
        "ACCOUNTANT": {"billing", "accounting"},
        "LAB_TECHNICIAN": {"laboratory"},
        "PHARMACIST": {"pharmacy"},
        "RADIOLOGY_TECHNICIAN": {"radiology"},
    }
    ROUTES = {
        "patients": "patients:patient_list", "appointments": "appointments:appointment_list", "referrals": "referrals:referral_list",
        "followups": "followups:followup_list", "laboratory": "laboratory:order_list", "pharmacy": "pharmacy:dashboard",
        "radiology": "radiology:order_list", "reception": "reception:queue", "billing": "billing:invoice_list",
        "accounting": "accounting:session_list",
    }

    def test_nav_access_matches_original_menu(self):
        for role, expected in self.EXPECTED.items():
            nav = perms.nav_access(self.users[role])
            visible = {m for m in self.ROUTES if nav.get(m)}
            self.assertEqual(visible, expected, role)

    def test_rendered_sidebar_matches(self):
        for role in ("RECEPTIONIST", "ACCOUNTANT", "NURSE"):
            self.login(role)
            html = self.client.get(reverse("notifications:notification_list")).content.decode()
            for module, route in self.ROUTES.items():
                present = 'href="%s"' % reverse(route) in html
                self.assertEqual(present, module in self.EXPECTED[role], "%s/%s" % (role, module))


class DefaultsMatchViewsTests(TestCase):
    """DEFAULT_ACCESS لا ينحرف عن allowed_roles الفعلية في الصفحات."""

    def _views(self, patterns, ns=""):
        for pattern in patterns:
            if isinstance(pattern, URLResolver):
                yield from self._views(pattern.url_patterns, pattern.app_name or ns)
            elif isinstance(pattern, URLPattern):
                yield ns, pattern.name, getattr(pattern.callback, "view_class", None)

    def test_declared_roles_are_in_defaults(self):
        problems = []
        for ns, name, view_class in self._views(get_resolver().url_patterns):
            module = perms.module_for_url(ns, name)
            roles = getattr(view_class, "allowed_roles", None)
            if not module or not roles:
                continue
            for role in {str(r) for r in roles} - {"ADMIN"}:
                if role not in perms.DEFAULT_ACCESS.get(module, {}):
                    problems.append("%s:%s role %s missing in %s" % (ns, name, role, module))
        self.assertEqual(problems, [])

    def test_url_overrides(self):
        self.assertEqual(perms.module_for_url("pharmacy", "prescription_create"), "medical_records")
        self.assertEqual(perms.module_for_url("pharmacy", "medication_pricing_list"), "billing")
        self.assertEqual(perms.module_for_url("pharmacy", "dashboard"), "pharmacy")
        self.assertIsNone(perms.module_for_url("accounts", "staff_list"))
        self.assertIsNone(perms.module_for_url("dashboard", "audit_log"))


class DenyTests(PermissionsBase):
    def test_deny_blocks_every_page_of_module(self):
        self.login("RECEPTIONIST")
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 200)
        self.set_override("RECEPTIONIST", "patients", False)
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("patients:patient_add")).status_code, 403)
        self.assertEqual(self.client.get(reverse("appointments:appointment_list")).status_code, 200)

    def test_deny_enforced_even_for_pages_without_role_mixin(self):
        self.login("DOCTOR")
        self.set_override("DOCTOR", "appointments", False)
        self.assertEqual(self.client.get(reverse("appointments:appointment_list")).status_code, 403)

    def test_deny_removes_menu_item(self):
        self.login("RECEPTIONIST")
        self.set_override("RECEPTIONIST", "followups", False)
        html = self.client.get(reverse("notifications:notification_list")).content.decode()
        self.assertNotIn('href="%s"' % reverse("followups:followup_list"), html)

    def test_admin_and_patient_ignore_overrides(self):
        RoleModuleAccess.objects.create(role="ADMIN", module="patients", allowed=False)
        RoleModuleAccess.objects.create(role="PATIENT", module="patients", allowed=True)
        perms.clear_cache()
        self.assertIsNone(perms.override_for("ADMIN", "patients"))
        self.assertIsNone(perms.override_for("PATIENT", "patients"))
        self.login("ADMIN")
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 200)
        self.client.logout()
        self.login("PATIENT")
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 403)


class GrantTests(PermissionsBase):
    def test_grant_opens_shared_pages_and_menu(self):
        self.login("ACCOUNTANT")
        self.assertEqual(self.client.get(reverse("pharmacy:dashboard")).status_code, 403)
        self.set_override("ACCOUNTANT", "pharmacy", True)
        self.assertEqual(self.client.get(reverse("pharmacy:dashboard")).status_code, 200)
        html = self.client.get(reverse("notifications:notification_list")).content.decode()
        self.assertIn('href="%s"' % reverse("pharmacy:dashboard"), html)

    def test_grant_does_not_open_admin_only_pages(self):
        class AdminOnly(RoleRequiredMixin):
            allowed_roles = ["ADMIN"]

        request = RequestFactory().get("/")
        request.resolver_match = SimpleNamespace(app_name="pharmacy", url_name="dashboard")
        self.set_override("NURSE", "pharmacy", True)
        self.assertFalse(AdminOnly()._granted_by_admin(request, "NURSE"))

        class Shared(RoleRequiredMixin):
            allowed_roles = ["ADMIN", "PHARMACIST"]

        self.assertTrue(Shared()._granted_by_admin(request, "NURSE"))

    def test_grant_only_applies_to_its_own_module(self):
        self.set_override("ACCOUNTANT", "pharmacy", True)
        self.login("ACCOUNTANT")
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 403)


class PermissionsPageTests(PermissionsBase):
    def test_only_admin_opens_page(self):
        for role in ("RECEPTIONIST", "ACCOUNTANT", "DOCTOR"):
            self.client.logout()
            self.login(role)
            self.assertEqual(self.client.get(reverse("dashboard:role_permissions")).status_code, 403, role)
        self.client.logout()
        self.client.force_login(self.mgr)
        response = self.client.get(reverse("dashboard:role_permissions"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "acc__RECEPTIONIST__patients")
        # مدير النظام يرى مصفوفة مدراء الفروع لا مصفوفة الأدوار
        self.client.logout()
        self.login("ADMIN")
        response = self.client.get(reverse("dashboard:role_permissions"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "acc__RECEPTIONIST__patients")
        self.assertContains(response, "mgr__%s__" % self.mgr.pk)

    def test_save_creates_updates_deletes_and_audits(self):
        self.client.force_login(self.mgr)
        url = reverse("dashboard:role_permissions")
        self.client.post(url, {"acc__RECEPTIONIST__patients": "deny", "acc__ACCOUNTANT__pharmacy": "allow", "acc__NURSE__billing": "bogus"})
        self.assertFalse(RoleModuleAccess.objects.get(role="RECEPTIONIST", module="patients").allowed)
        self.assertTrue(RoleModuleAccess.objects.get(role="ACCOUNTANT", module="pharmacy").allowed)
        self.assertFalse(RoleModuleAccess.objects.filter(role="NURSE").exists())
        self.assertTrue(AuditLog.objects.filter(model_name="RoleModuleAccess").exists())
        self.assertIs(perms.override_for("RECEPTIONIST", "patients"), False)
        # إرجاع الخانة للافتراضي يحذف الصف
        self.client.post(url, {"acc__ACCOUNTANT__pharmacy": "allow"})
        self.assertFalse(RoleModuleAccess.objects.filter(role="RECEPTIONIST", module="patients").exists())
        self.assertIsNone(perms.override_for("RECEPTIONIST", "patients"))
        self.assertEqual(RoleModuleAccess.objects.count(), 1)

    def test_post_without_changes_writes_no_audit(self):
        self.client.force_login(self.mgr)
        self.client.post(reverse("dashboard:role_permissions"), {})
        self.assertFalse(AuditLog.objects.filter(model_name="RoleModuleAccess").exists())

    def test_patient_cannot_post(self):
        self.login("PATIENT")
        response = self.client.post(reverse("dashboard:role_permissions"), {"acc__RECEPTIONIST__patients": "deny"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(RoleModuleAccess.objects.exists())
