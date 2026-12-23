"""اختبارات إدارة كلمات المرور لمدير النظام وإلزام تغيير كلمة المرور.

تغطي: صلاحيات الدور، البحث والفلترة، تعيين/توليد كلمة المرور، إلزام التغيير (middleware)،
تأكيد كلمة مرور المدير، حدّ المحاولات، إنهاء الجلسات، منع إدارة النفس، حماية حسابات
Django الإدارية، التدقيق (بلا أسرار)، وترجمة الواجهة.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from . import password_admin as services
from .admin import PasswordAdminEventAdmin
from .forms import StaffPasswordChangeForm, StaffSetPasswordForm
from .models import PasswordAdminEvent, UserRole

User = get_user_model()
Action = PasswordAdminEvent.Action

PASSWORD = "Strong-Test-Password-123!"
NEW_PASSWORD = "Fresh-Pass-Word-987!"


def make_user(username, role, **extra):
    return User.objects.create_user(username=username, password=PASSWORD, role=role, **extra)


def active_sessions_for(user):
    now = timezone.now()
    return [
        session for session in Session.objects.filter(expire_date__gt=now)
        if str(session.get_decoded().get("_auth_user_id")) == str(user.pk)
    ]


class PasswordAdminBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("pwadmin", UserRole.ADMIN)
        cls.doctor = make_user("pwdoctor", UserRole.DOCTOR, first_name="Sam", last_name="Doc", email="doc@example.test")
        cls.nurse = make_user("pwnurse", UserRole.NURSE)

    def setUp(self):
        self.client.force_login(self.admin)

    def url(self, name, user=None):
        return reverse(f"accounts:{name}", args=[user.pk] if user else [])

    def post(self, name, user, data=None):
        return self.client.post(self.url(name, user), data or {})

    def reauth(self, **extra):
        return {"admin_password": PASSWORD, **extra}

    def set_data(self, **overrides):
        data = {
            "new_password1": NEW_PASSWORD,
            "new_password2": NEW_PASSWORD,
            "must_change": "on",
            "admin_password": PASSWORD,
        }
        data.update(overrides)
        return data


class AccessControlTests(PasswordAdminBase):
    def protected_urls(self):
        target = self.doctor
        return [
            self.url("password_admin_list"),
            self.url("password_admin_detail", target),
            self.url("password_admin_set", target),
            self.url("password_admin_generate", target),
            self.url("password_admin_force_on", target),
            self.url("password_admin_force_off", target),
            self.url("password_admin_sessions", target),
        ]

    def test_anonymous_users_are_redirected_to_login(self):
        self.client.logout()
        for url in self.protected_urls():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response.url)

    def test_every_non_admin_role_gets_403_and_nothing_changes(self):
        for role in [r for r in UserRole.values if r != UserRole.ADMIN]:
            actor = make_user(f"actor_{role.lower()}", role)
            client = Client()
            client.force_login(actor)
            with self.subTest(role=role):
                self.assertEqual(client.get(self.url("password_admin_list")).status_code, 403)
                self.assertEqual(client.get(self.url("password_admin_detail", self.doctor)).status_code, 403)
                response = client.post(self.url("password_admin_set", self.doctor), self.set_data(admin_password=PASSWORD))
                self.assertEqual(response.status_code, 403)
                response = client.post(self.url("password_admin_generate", self.doctor), {"admin_password": PASSWORD})
                self.assertEqual(response.status_code, 403)
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.check_password(PASSWORD))
        self.assertFalse(self.doctor.must_change_password)
        self.assertEqual(PasswordAdminEvent.objects.count(), 0)

    def test_admin_can_open_list_and_detail(self):
        self.assertEqual(self.client.get(self.url("password_admin_list")).status_code, 200)
        response = self.client.get(self.url("password_admin_detail", self.doctor))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "pwdoctor")

    def test_action_urls_get_redirects_to_detail_without_acting(self):
        """GET (مثلاً تبديل اللغة بعد POST فيه أخطاء) يعيد لصفحة التفاصيل ولا ينفّذ أي إجراء."""
        detail = self.url("password_admin_detail", self.doctor)
        events_before = PasswordAdminEvent.objects.count()
        for name in ("password_admin_set", "password_admin_generate", "password_admin_force_on",
                     "password_admin_force_off", "password_admin_sessions"):
            with self.subTest(name=name):
                response = self.client.get(self.url(name, self.doctor))
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response["Location"], detail)
        self.assertEqual(PasswordAdminEvent.objects.count(), events_before)

    def test_action_urls_put_and_delete_not_allowed(self):
        for name in ("password_admin_set", "password_admin_generate"):
            with self.subTest(name=name):
                self.assertEqual(self.client.put(self.url(name, self.doctor)).status_code, 405)
                self.assertEqual(self.client.delete(self.url(name, self.doctor)).status_code, 405)

    def test_patient_and_missing_accounts_are_404(self):
        patient = make_user("pwpatient", UserRole.PATIENT)
        self.assertEqual(self.client.get(self.url("password_admin_detail", patient)).status_code, 404)
        self.assertEqual(self.post("password_admin_generate", patient, self.reauth()).status_code, 404)
        self.assertEqual(self.client.get(reverse("accounts:password_admin_detail", args=[999999])).status_code, 404)


class ListFilterTests(PasswordAdminBase):
    def members(self, **params):
        response = self.client.get(self.url("password_admin_list"), params)
        self.assertEqual(response.status_code, 200)
        return {user.username for user in response.context["members"]}

    def test_search_matches_username_name_and_email(self):
        self.assertEqual(self.members(q="pwdoc"), {"pwdoctor"})
        self.assertEqual(self.members(q="Sam"), {"pwdoctor"})
        self.assertEqual(self.members(q="doc@example"), {"pwdoctor"})
        self.assertEqual(self.members(q="no-such-person"), set())

    def test_role_status_and_forced_filters(self):
        self.nurse.is_active = False
        self.nurse.must_change_password = True
        self.nurse.save()
        self.assertEqual(self.members(role=UserRole.NURSE), {"pwnurse"})
        self.assertEqual(self.members(status="inactive"), {"pwnurse"})
        self.assertNotIn("pwnurse", self.members(status="active"))
        self.assertEqual(self.members(forced="1"), {"pwnurse"})

    def test_unknown_role_filter_is_ignored(self):
        self.assertIn("pwdoctor", self.members(role="NOT_A_ROLE"))

    def test_patient_accounts_are_never_listed(self):
        make_user("pwpatient", UserRole.PATIENT)
        self.assertNotIn("pwpatient", self.members())

    def test_non_superuser_admin_does_not_see_django_admin_accounts(self):
        User.objects.create_superuser(username="root_su", email="su@example.test", password=PASSWORD)
        self.assertNotIn("root_su", self.members())
        su = User.objects.get(username="root_su")
        client = Client()
        client.force_login(su)
        response = client.get(self.url("password_admin_list"))
        self.assertIn("root_su", {user.username for user in response.context["members"]})


class SetPasswordTests(PasswordAdminBase):
    def test_set_password_success_forces_change_and_audits_without_secrets(self):
        response = self.post("password_admin_set", self.doctor, self.set_data())
        self.assertRedirects(response, self.url("password_admin_detail", self.doctor), fetch_redirect_response=False)
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.check_password(NEW_PASSWORD))
        self.assertTrue(self.doctor.must_change_password)
        event = PasswordAdminEvent.objects.get(action=Action.SET_PASSWORD)
        self.assertEqual((event.actor_id, event.target_id), (self.admin.pk, self.doctor.pk))
        self.assertEqual(event.actor_username, "pwadmin")
        self.assertEqual(event.target_username, "pwdoctor")
        self.assertEqual(event.ip_address, "127.0.0.1")
        for value in (event.details, event.actor_username, event.target_username):
            self.assertNotIn(NEW_PASSWORD, value)
            self.assertNotIn(PASSWORD, value)
        self.assertTrue(LogEntry.objects.filter(object_id=str(self.doctor.pk)).exists())

    def test_must_change_checkbox_can_be_left_off(self):
        data = self.set_data()
        data.pop("must_change")
        self.post("password_admin_set", self.doctor, data)
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.check_password(NEW_PASSWORD))
        self.assertFalse(self.doctor.must_change_password)

    def test_mismatched_passwords_are_rejected(self):
        response = self.post("password_admin_set", self.doctor, self.set_data(new_password2="Different-Pass-555!"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("new_password2", response.context["set_form"].errors)
        self.assertNotContains(response, NEW_PASSWORD)
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.check_password(PASSWORD))
        self.assertFalse(PasswordAdminEvent.objects.exists())

    def test_weak_passwords_are_rejected_by_project_validators(self):
        for weak in ("short1!", "123456789012", "password"):
            with self.subTest(password=weak):
                response = self.post("password_admin_set", self.doctor, self.set_data(new_password1=weak, new_password2=weak))
                self.assertEqual(response.status_code, 200)
                self.assertIn("new_password1", response.context["set_form"].errors)
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.check_password(PASSWORD))

    def test_wrong_admin_password_blocks_the_change_and_is_logged(self):
        response = self.post("password_admin_set", self.doctor, self.set_data(admin_password="not-my-password"))
        self.assertEqual(response.status_code, 200)
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.check_password(PASSWORD))
        self.assertFalse(self.doctor.must_change_password)
        self.assertEqual(PasswordAdminEvent.objects.filter(action=Action.REAUTH_FAILED).count(), 1)
        self.assertFalse(PasswordAdminEvent.objects.filter(action=Action.SET_PASSWORD).exists())

    def test_missing_admin_password_blocks_the_change(self):
        data = self.set_data()
        data.pop("admin_password")
        response = self.post("password_admin_set", self.doctor, data)
        self.assertEqual(response.status_code, 200)
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.check_password(PASSWORD))

    def test_set_password_ends_target_sessions_but_not_others(self):
        target_client, other_client = Client(), Client()
        target_client.force_login(self.doctor)
        other_client.force_login(self.nurse)
        self.assertEqual(len(active_sessions_for(self.doctor)), 1)
        self.post("password_admin_set", self.doctor, self.set_data())
        self.assertEqual(active_sessions_for(self.doctor), [])
        self.assertEqual(len(active_sessions_for(self.nurse)), 1)
        self.assertEqual(target_client.get(reverse("dashboard:home")).status_code, 302)


class GeneratePasswordTests(PasswordAdminBase):
    def test_generate_reveals_once_and_forces_change(self):
        response = self.post("password_admin_generate", self.doctor, self.reauth())
        self.assertEqual(response.status_code, 200)
        revealed = response.context["revealed_password"]
        self.assertGreaterEqual(len(revealed), 9)
        self.assertContains(response, escape(revealed))  # الرمز & يُهرَّب في HTML
        self.assertIn("no-store", response["Cache-Control"])
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.check_password(revealed))
        self.assertTrue(self.doctor.must_change_password)
        # لا يظهر مرة ثانية، ولا يُخزَّن في أي حقل تدقيق.
        again = self.client.get(self.url("password_admin_detail", self.doctor))
        self.assertNotContains(again, revealed)
        for event in PasswordAdminEvent.objects.all():
            for value in (event.details, event.actor_username, event.target_username):
                self.assertNotIn(revealed, value)
        self.assertEqual(PasswordAdminEvent.objects.filter(action=Action.GENERATE_PASSWORD).count(), 1)

    def test_generate_requires_admin_password(self):
        response = self.post("password_admin_generate", self.doctor, {"admin_password": "wrong"})
        self.assertEqual(response.status_code, 302)
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.check_password(PASSWORD))
        self.assertEqual(PasswordAdminEvent.objects.filter(action=Action.REAUTH_FAILED).count(), 1)

    def test_generated_passwords_are_valid_strong_and_random(self):
        seen = set()
        for _ in range(25):
            candidate = services.generate_temporary_password(self.doctor)
            self.assertEqual(len(candidate), services.TEMP_PASSWORD_LENGTH)
            self.assertTrue(any(c.isupper() for c in candidate))
            self.assertTrue(any(c.islower() for c in candidate))
            self.assertTrue(any(c.isdigit() for c in candidate))
            self.assertTrue(any(c in "!@#$%&*?" for c in candidate))
            for ambiguous in "0O1lI":
                self.assertNotIn(ambiguous, candidate)
            seen.add(candidate)
        self.assertEqual(len(seen), 25)


class ForceChangeAndSessionTests(PasswordAdminBase):
    def test_force_on_and_off(self):
        self.post("password_admin_force_on", self.doctor, self.reauth())
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.must_change_password)
        self.assertTrue(PasswordAdminEvent.objects.filter(action=Action.FORCE_CHANGE_ON).exists())
        self.post("password_admin_force_off", self.doctor, self.reauth())
        self.doctor.refresh_from_db()
        self.assertFalse(self.doctor.must_change_password)
        self.assertTrue(PasswordAdminEvent.objects.filter(action=Action.FORCE_CHANGE_OFF).exists())

    def test_force_requires_correct_admin_password(self):
        self.post("password_admin_force_on", self.doctor, {"admin_password": "wrong"})
        self.doctor.refresh_from_db()
        self.assertFalse(self.doctor.must_change_password)

    def test_end_sessions_only_affects_the_target(self):
        target_client, other_client = Client(), Client()
        target_client.force_login(self.doctor)
        other_client.force_login(self.nurse)
        response = self.post("password_admin_sessions", self.doctor, self.reauth())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(active_sessions_for(self.doctor), [])
        self.assertEqual(len(active_sessions_for(self.nurse)), 1)
        self.assertEqual(len(active_sessions_for(self.admin)), 1)
        event = PasswordAdminEvent.objects.get(action=Action.END_SESSIONS)
        self.assertEqual(event.details, "sessions=1")

    def test_end_sessions_requires_correct_admin_password(self):
        target_client = Client()
        target_client.force_login(self.doctor)
        self.post("password_admin_sessions", self.doctor, {"admin_password": "wrong"})
        self.assertEqual(len(active_sessions_for(self.doctor)), 1)


class SelfAndPrivilegeProtectionTests(PasswordAdminBase):
    def test_admin_cannot_manage_own_account_from_this_page(self):
        for name, data in (
            ("password_admin_set", self.set_data()),
            ("password_admin_generate", self.reauth()),
            ("password_admin_force_on", self.reauth()),
            ("password_admin_force_off", self.reauth()),
            ("password_admin_sessions", self.reauth()),
        ):
            with self.subTest(name=name):
                response = self.post(name, self.admin, data)
                self.assertRedirects(response, self.url("password_admin_detail", self.admin), fetch_redirect_response=False)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password(PASSWORD))
        self.assertFalse(self.admin.must_change_password)
        self.assertEqual(PasswordAdminEvent.objects.filter(action=Action.DENIED).count(), 5)
        self.assertEqual(len(active_sessions_for(self.admin)), 1)

    def test_own_detail_page_points_to_password_change(self):
        response = self.client.get(self.url("password_admin_detail", self.admin))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["is_self"])
        self.assertContains(response, reverse("accounts:password_change"))

    def test_non_superuser_admin_cannot_touch_django_admin_accounts(self):
        superuser = User.objects.create_superuser(username="root_su", email="su@example.test", password=PASSWORD)
        staff = make_user("django_staff", UserRole.RECEPTIONIST)
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        for target in (superuser, User.objects.get(pk=staff.pk)):
            with self.subTest(target=target.username):
                self.assertEqual(self.client.get(self.url("password_admin_detail", target)).status_code, 403)
                self.assertEqual(self.post("password_admin_generate", target, self.reauth()).status_code, 403)
                self.assertEqual(self.post("password_admin_set", target, self.set_data()).status_code, 403)
        superuser.refresh_from_db()
        self.assertTrue(superuser.check_password(PASSWORD))
        self.assertEqual(PasswordAdminEvent.objects.filter(action=Action.DENIED).count(), 6)

    def test_superuser_may_manage_other_staff_accounts(self):
        superuser = User.objects.create_superuser(username="root_su", email="su@example.test", password=PASSWORD)
        client = Client()
        client.force_login(superuser)
        response = client.post(self.url("password_admin_force_on", self.doctor), {"admin_password": PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.must_change_password)

    def test_can_manage_rules(self):
        patient = make_user("rules_patient", UserRole.PATIENT)
        self.assertFalse(services.can_manage(self.admin, patient))
        self.assertTrue(services.can_manage(self.admin, self.doctor))

    def test_forwarded_for_header_is_never_trusted_for_audit_ip(self):
        self.client.post(
            self.url("password_admin_force_on", self.doctor), {"admin_password": PASSWORD},
            HTTP_X_FORWARDED_FOR="203.0.113.9",
        )
        self.assertEqual(PasswordAdminEvent.objects.get(action=Action.FORCE_CHANGE_ON).ip_address, "127.0.0.1")


class RateLimitTests(PasswordAdminBase):
    def fail_reauth(self, times):
        for _ in range(times):
            self.post("password_admin_force_on", self.doctor, {"admin_password": "wrong"})

    def test_five_failed_confirmations_lock_out_even_the_correct_password(self):
        self.fail_reauth(services.MAX_FAILED_REAUTH)
        self.assertEqual(PasswordAdminEvent.objects.filter(action=Action.REAUTH_FAILED).count(), 5)
        response = self.post("password_admin_force_on", self.doctor, self.reauth())
        self.assertEqual(response.status_code, 302)
        self.doctor.refresh_from_db()
        self.assertFalse(self.doctor.must_change_password)
        self.assertTrue(PasswordAdminEvent.objects.filter(action=Action.RATE_LIMITED).exists())

    def test_four_failures_do_not_lock_out(self):
        self.fail_reauth(services.MAX_FAILED_REAUTH - 1)
        self.post("password_admin_force_on", self.doctor, self.reauth())
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.must_change_password)

    def test_old_failures_expire_after_the_window(self):
        self.fail_reauth(services.MAX_FAILED_REAUTH)
        PasswordAdminEvent.objects.update(created_at=timezone.now() - services.THROTTLE_WINDOW - timedelta(minutes=1))
        self.assertFalse(services.is_rate_limited(self.admin))
        self.post("password_admin_force_on", self.doctor, self.reauth())
        self.doctor.refresh_from_db()
        self.assertTrue(self.doctor.must_change_password)

    def test_success_action_volume_is_limited_per_admin(self):
        PasswordAdminEvent.objects.bulk_create(
            [PasswordAdminEvent(actor=self.admin, action=Action.END_SESSIONS) for _ in range(services.MAX_SUCCESS_ACTIONS)]
        )
        self.assertTrue(services.is_rate_limited(self.admin))
        response = self.post("password_admin_force_on", self.doctor, self.reauth())
        self.assertEqual(response.status_code, 302)
        self.doctor.refresh_from_db()
        self.assertFalse(self.doctor.must_change_password)

    def test_limit_is_per_actor(self):
        self.fail_reauth(services.MAX_FAILED_REAUTH)
        other_admin = make_user("pwadmin2", UserRole.ADMIN)
        self.assertTrue(services.is_rate_limited(self.admin))
        self.assertFalse(services.is_rate_limited(other_admin))


class MustChangePasswordMiddlewareTests(TestCase):
    def setUp(self):
        self.user = make_user("forced_user", UserRole.RECEPTIONIST, must_change_password=True)
        self.client.force_login(self.user)
        self.change_url = reverse("accounts:password_change")

    def test_forced_user_is_redirected_from_every_page_to_password_change(self):
        for name in ("dashboard:home", "patients:patient_list", "accounts:staff_list"):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertRedirects(response, self.change_url, fetch_redirect_response=False)

    def test_forced_user_post_to_other_pages_is_also_redirected(self):
        response = self.client.post(reverse("patients:patient_list"), {})
        self.assertRedirects(response, self.change_url, fetch_redirect_response=False)

    def test_forced_user_can_open_change_page_and_sees_notice_flag(self):
        response = self.client.get(self.change_url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["forced_change"])

    def test_forced_user_can_log_out_and_switch_language(self):
        response = self.client.post(reverse("set_language"), {"language": "en", "next": "/"})
        self.assertNotEqual(response.url, self.change_url)
        response = self.client.post(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_unforced_user_is_not_affected(self):
        User.objects.filter(pk=self.user.pk).update(must_change_password=False)
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)
        response = self.client.get(self.change_url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["forced_change"])

    def test_changing_password_clears_the_requirement(self):
        response = self.client.post(self.change_url, {
            "old_password": PASSWORD, "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD,
        })
        self.assertRedirects(response, reverse("accounts:password_change_done"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_password)
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)

    def test_forced_change_must_differ_from_the_temporary_password(self):
        response = self.client.post(self.change_url, {
            "old_password": PASSWORD, "new_password1": PASSWORD, "new_password2": PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("new_password1", response.context["form"].errors)
        self.user.refresh_from_db()
        self.assertTrue(self.user.must_change_password)

    def test_wrong_old_password_keeps_the_requirement(self):
        response = self.client.post(self.change_url, {
            "old_password": "wrong", "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD,
        })
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.must_change_password)

    def test_same_password_is_allowed_when_not_forced(self):
        User.objects.filter(pk=self.user.pk).update(must_change_password=False)
        response = self.client.post(self.change_url, {
            "old_password": PASSWORD, "new_password1": PASSWORD, "new_password2": PASSWORD,
        })
        self.assertRedirects(response, reverse("accounts:password_change_done"), fetch_redirect_response=False)


class ForcedFlagClearingFormTests(TestCase):
    """الاستعادة بالرمز أو بالرابط تستخدم StaffSetPasswordForm، فيجب أن تُزيل الإلزام أيضاً."""

    def test_set_password_form_clears_flag(self):
        user = make_user("reset_user", UserRole.NURSE, must_change_password=True)
        form = StaffSetPasswordForm(user, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)
        self.assertTrue(user.check_password(NEW_PASSWORD))

    def test_set_password_form_without_commit_does_not_persist_but_sets_attribute(self):
        user = make_user("reset_user2", UserRole.NURSE, must_change_password=True)
        form = StaffSetPasswordForm(user, {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.assertTrue(form.is_valid(), form.errors)
        form.save(commit=False)
        self.assertFalse(user.must_change_password)
        user.refresh_from_db()
        self.assertTrue(user.must_change_password)

    def test_change_form_clears_flag(self):
        user = make_user("change_user", UserRole.NURSE, must_change_password=True)
        form = StaffPasswordChangeForm(user, {
            "old_password": PASSWORD, "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD,
        })
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        user.refresh_from_db()
        self.assertFalse(user.must_change_password)


class AuditModelAndAdminTests(TestCase):
    def test_event_keeps_username_snapshots_when_account_is_removed(self):
        temp = make_user("temp_account", UserRole.NURSE)
        event = PasswordAdminEvent.objects.create(target=temp, target_username="temp_account", action=Action.SET_PASSWORD)
        temp.delete()
        event.refresh_from_db()
        self.assertIsNone(event.target_id)
        self.assertEqual(event.target_username, "temp_account")

    def test_django_admin_exposes_events_read_only(self):
        request = RequestFactory().get("/admin/")
        request.user = User.objects.create_superuser(username="root_su", email="su@example.test", password=PASSWORD)
        model_admin = PasswordAdminEventAdmin(PasswordAdminEvent, admin.site)
        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_change_permission(request))
        self.assertFalse(model_admin.has_delete_permission(request))

    def test_migrations_match_models(self):
        """يحرس الترحيل المكتوب يدوياً (0008) من أي اختلاف عن النموذج."""
        try:
            call_command("makemigrations", "accounts", check=True, dry_run=True, interactive=False, verbosity=0)
        except SystemExit:
            self.fail("accounts models and migrations are out of sync; run makemigrations accounts.")


class TranslationTests(PasswordAdminBase):
    def test_list_page_is_arabic_by_default_and_english_when_selected(self):
        arabic = self.client.get(self.url("password_admin_list"))
        self.assertContains(arabic, "إدارة كلمات المرور")
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"
        english = self.client.get(self.url("password_admin_list"))
        self.assertContains(english, "Password management")
        self.assertNotContains(english, "إدارة كلمات المرور")

    def test_event_action_labels_are_translated_in_english(self):
        PasswordAdminEvent.objects.create(target=self.doctor, actor=self.admin, actor_username="pwadmin",
                                          target_username="pwdoctor", action=Action.END_SESSIONS)
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"
        response = self.client.get(self.url("password_admin_detail", self.doctor))
        self.assertContains(response, "User sessions ended")
