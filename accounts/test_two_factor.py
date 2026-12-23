"""اختبارات التحقق بخطوتين (TOTP)."""
import time

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from . import totp
from .models import User, UserRole

GOOD = "Str0ng-Pass-9x!"


class TotpAlgorithmTests(TestCase):
    def test_rfc6238_vector(self):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
        self.assertEqual(totp._hotp(secret, 59 // 30, 8), "94287082")
        self.assertEqual(totp.verify(secret, "287082", at=59), 1)
        self.assertIsNone(totp.verify(secret, "000000", at=59))


class TwoFactorFlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("tf_user", password=GOOD, role=UserRole.DOCTOR)
        self.client.force_login(self.user)

    def tearDown(self):
        cache.clear()

    def _enable(self):
        self.client.get(reverse("accounts:two_factor_setup"))
        secret = self.client.session["mc_2fa_pending_secret"]
        response = self.client.post(reverse("accounts:two_factor_setup"), {"code": totp.current_code(secret)})
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        return secret

    def test_enable_requires_valid_code(self):
        self.client.get(reverse("accounts:two_factor_setup"))
        self.client.post(reverse("accounts:two_factor_setup"), {"code": "000000"})
        self.user.refresh_from_db()
        self.assertFalse(self.user.totp_enabled)

    def test_enable_flow(self):
        secret = self._enable()
        self.assertTrue(self.user.totp_enabled)
        self.assertEqual(self.user.totp_secret, secret)

    def test_middleware_redirects_until_verified(self):
        secret = self._enable()
        client = self.client_class()
        client.force_login(self.user)
        response = client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:two_factor_verify"), response["Location"])
        # رمز خاطئ لا يفتح الجلسة
        client.post(reverse("accounts:two_factor_verify"), {"code": "111111"})
        self.assertEqual(client.get(reverse("dashboard:home")).status_code, 302)
        # رمز صحيح (مختلف عن المستخدم في التفعيل: نفس الرمز مرفوض بسبب replay)
        counter = int(time.time() // 30) + 1
        code = totp._hotp(secret, counter, 6)
        client.post(reverse("accounts:two_factor_verify"), {"code": code}, follow=False)
        self.assertEqual(client.get(reverse("dashboard:home")).status_code, 200)

    def test_replay_is_rejected(self):
        secret = self._enable()
        client = self.client_class()
        client.force_login(self.user)
        # نفس رمز التفعيل (نفس العدّاد) يجب ألا يُقبل ثانية
        client.post(reverse("accounts:two_factor_verify"), {"code": totp.current_code(secret)})
        self.assertEqual(client.get(reverse("dashboard:home")).status_code, 302)

    def test_logout_allowed_while_unverified(self):
        self._enable()
        client = self.client_class()
        client.force_login(self.user)
        response = client.post(reverse("accounts:logout"))
        self.assertNotIn(reverse("accounts:two_factor_verify"), response.get("Location", ""))

    def test_throttle_logs_out_after_failures(self):
        self._enable()
        client = self.client_class()
        client.force_login(self.user)
        for _ in range(5):
            client.post(reverse("accounts:two_factor_verify"), {"code": "123456"})
        self.assertNotIn("_auth_user_id", client.session)

    def test_unsafe_next_ignored(self):
        self._enable()
        client = self.client_class()
        client.force_login(self.user)
        response = client.get(reverse("accounts:two_factor_verify") + "?next=https://evil.example/")
        self.assertEqual(response.status_code, 200)
        # نموذج تبديل اللغة يضع المسار الحالي في next (نسبي وآمن)؛ المهم ألا يصير أي next رابطاً خارجياً.
        values = [chunk.split('"')[0] for chunk in response.content.decode().split('name="next" value="')[1:]]
        self.assertTrue(values)
        self.assertFalse([v for v in values if v.startswith(("http://", "https://", "//"))])
        self.assertIn('name="next" value="' + reverse("dashboard:home") + '"', response.content.decode())

    def test_disable_command(self):
        self._enable()
        call_command("disable_2fa", "tf_user")
        self.user.refresh_from_db()
        self.assertFalse(self.user.totp_enabled)
        self.assertEqual(self.user.totp_secret, "")


class RequiredRolesTests(TestCase):
    @override_settings(MCMS_REQUIRE_2FA_ROLES=["DOCTOR"])
    def test_required_role_sent_to_setup(self):
        user = User.objects.create_user("req_doc", password=GOOD, role=UserRole.DOCTOR)
        self.client.force_login(user)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:two_factor_setup"), response["Location"])
        self.assertEqual(self.client.get(reverse("accounts:two_factor_setup")).status_code, 200)


class RecoveryCodeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("rc_user", password=GOOD, role=UserRole.DOCTOR)
        self.client.force_login(self.user)

    def _enable(self):
        self.client.get(reverse("accounts:two_factor_setup"))
        secret = self.client.session["mc_2fa_pending_secret"]
        response = self.client.post(reverse("accounts:two_factor_setup"), {"code": totp.current_code(secret)})
        self.assertEqual(response.status_code, 200)
        return response.context["recovery_codes"]

    def test_codes_shown_once_and_stored_hashed(self):
        codes = self._enable()
        self.assertEqual(len(codes), totp.RECOVERY_COUNT)
        self.user.refresh_from_db()
        self.assertNotIn(codes[0].replace("-", ""), self.user.totp_recovery)
        self.assertNotIn("recovery_codes", self.client.get(reverse("accounts:two_factor_setup")).context)

    def test_recovery_code_logs_in_once(self):
        codes = self._enable()
        client = self.client_class()
        client.force_login(self.user)
        client.post(reverse("accounts:two_factor_verify"), {"code": codes[0]})
        self.assertEqual(client.get(reverse("dashboard:home")).status_code, 200)
        other = self.client_class()
        other.force_login(self.user)
        other.post(reverse("accounts:two_factor_verify"), {"code": codes[0]})  # نفس الرمز مرفوض
        self.assertEqual(other.get(reverse("dashboard:home")).status_code, 302)

    def test_primitives(self):
        codes, stored = totp.generate_recovery_codes(2)
        ok, rest = totp.consume_recovery(stored, codes[0].upper())
        self.assertTrue(ok)
        self.assertFalse(totp.consume_recovery(rest, codes[0])[0])
