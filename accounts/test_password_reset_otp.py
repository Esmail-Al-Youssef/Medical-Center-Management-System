from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core import sms

from .models import PasswordResetOTP
from .security import get_password_reset_client_ip
import hashlib
import hmac


@override_settings(SMS_BACKEND="locmem", SMS_ENABLED=True)
class PasswordResetOTPTests(TestCase):
    def setUp(self):
        sms.outbox.clear()
        self.user = get_user_model().objects.create_user(
            username="otp_user", phone_number="0933123456",
            password="OldSecurePassword!2026", role="DOCTOR",
        )

    def request_code(self, phone=None):
        return self.client.post(reverse("accounts:password_reset"), {
            "phone": phone or self.user.phone_number,
        })

    def code_from_email(self):
        body = sms.outbox[-1]["text"]
        import re
        match = re.search(r"(?<!\d)(\d{6})(?!\d)", body)
        self.assertIsNotNone(match)
        return match.group(1)

    def verify(self, code):
        return self.client.post(reverse("accounts:password_reset_verify"), {"code": code})


    def _post_for_user(self, user, remote_addr="127.0.0.1", server_port="8000", cf_ip=None, xff=None):
        headers = {"REMOTE_ADDR": remote_addr, "SERVER_PORT": server_port}
        if cf_ip is not None:
            headers["HTTP_CF_CONNECTING_IP"] = cf_ip
        if xff is not None:
            headers["HTTP_X_FORWARDED_FOR"] = xff
        return self.client.post(reverse("accounts:password_reset"), {"phone": user.phone_number}, **headers)

    def _ip_hash(self, value):
        from django.conf import settings
        return hmac.new(settings.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()

    def test_cloudflare_header_is_used_only_on_dedicated_loopback_origin_port(self):
        request = self.client.post("/", REMOTE_ADDR="127.0.0.1", SERVER_PORT="8001",
                                   HTTP_CF_CONNECTING_IP="203.0.113.10").wsgi_request
        self.assertEqual(get_password_reset_client_ip(request), "203.0.113.10")

    def test_cloudflare_header_is_ignored_on_local_listener(self):
        request = self.client.post("/", REMOTE_ADDR="127.0.0.1", SERVER_PORT="8000",
                                   HTTP_CF_CONNECTING_IP="203.0.113.10").wsgi_request
        self.assertEqual(get_password_reset_client_ip(request), "127.0.0.1")

    def test_forwarded_headers_are_ignored_for_non_loopback_peer(self):
        request = self.client.post("/", REMOTE_ADDR="198.51.100.20", SERVER_PORT="8001",
                                   HTTP_CF_CONNECTING_IP="203.0.113.10",
                                   HTTP_X_FORWARDED_FOR="203.0.113.11").wsgi_request
        self.assertEqual(get_password_reset_client_ip(request), "198.51.100.20")

    def test_x_forwarded_for_is_never_trusted_even_on_tunnel_origin_port(self):
        request = self.client.post("/", REMOTE_ADDR="127.0.0.1", SERVER_PORT="8001",
                                   HTTP_X_FORWARDED_FOR="203.0.113.99").wsgi_request
        self.assertEqual(get_password_reset_client_ip(request), "127.0.0.1")

    def test_missing_cloudflare_header_falls_back_to_loopback_peer(self):
        request = self.client.post("/", REMOTE_ADDR="127.0.0.1", SERVER_PORT="8001").wsgi_request
        self.assertEqual(get_password_reset_client_ip(request), "127.0.0.1")

    def test_different_cloudflare_clients_get_different_ip_hashes(self):
        other = get_user_model().objects.create_user(
            username="otp_other_ip", phone_number="0944000001", password="OtherPassword!2026", role="NURSE"
        )
        self._post_for_user(self.user, server_port="8001", cf_ip="203.0.113.10")
        self._post_for_user(other, server_port="8001", cf_ip="203.0.113.11")
        first = PasswordResetOTP.objects.get(user=self.user)
        second = PasswordResetOTP.objects.get(user=other)
        self.assertNotEqual(first.request_ip_hash, second.request_ip_hash)
        self.assertEqual(first.request_ip_hash, self._ip_hash("203.0.113.10"))
        self.assertEqual(second.request_ip_hash, self._ip_hash("203.0.113.11"))

    def test_same_cloudflare_client_shares_ip_rate_limit_across_accounts(self):
        users = [self.user]
        for index in range(1, 6):
            users.append(get_user_model().objects.create_user(
                username=f"otp_shared_{index}", phone_number=f"094410{index:04d}",
                password="OtherPassword!2026", role="NURSE"
            ))
        for user in users[:5]:
            self._post_for_user(user, server_port="8001", cf_ip="203.0.113.25")
        self._post_for_user(users[5], server_port="8001", cf_ip="203.0.113.25")
        self.assertEqual(PasswordResetOTP.objects.filter(request_ip_hash=self._ip_hash("203.0.113.25")).count(), 5)

    def test_rate_limit_is_separate_for_different_cloudflare_clients(self):
        users = [self.user]
        for index in range(1, 6):
            users.append(get_user_model().objects.create_user(
                username=f"otp_separate_{index}", phone_number=f"094420{index:04d}",
                password="OtherPassword!2026", role="NURSE"
            ))
        for user in users[:5]:
            self._post_for_user(user, server_port="8001", cf_ip="203.0.113.30")
        self._post_for_user(users[5], server_port="8001", cf_ip="203.0.113.31")
        self.assertEqual(PasswordResetOTP.objects.filter(request_ip_hash=self._ip_hash("203.0.113.31")).count(), 1)

    def test_ip_rate_limit_expires_after_fifteen_minutes(self):
        users = [self.user]
        for index in range(1, 7):
            users.append(get_user_model().objects.create_user(
                username=f"otp_expiry_{index}", phone_number=f"094430{index:04d}",
                password="OtherPassword!2026", role="NURSE"
            ))
        for user in users[:5]:
            self._post_for_user(user, server_port="8001", cf_ip="203.0.113.40")
        PasswordResetOTP.objects.filter(request_ip_hash=self._ip_hash("203.0.113.40")).update(
            created_at=timezone.now() - timedelta(minutes=16)
        )
        self._post_for_user(users[5], server_port="8001", cf_ip="203.0.113.40")
        self.assertEqual(PasswordResetOTP.objects.filter(request_ip_hash=self._ip_hash("203.0.113.40")).count(), 6)

    @override_settings(SMS_ENABLED=False, SMS_BACKEND="disabled")
    def test_sms_disabled_blocks_otp_without_creating_challenge(self):
        response = self.client.post(reverse("accounts:password_reset"), {
            "phone": self.user.phone_number,
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(sms.outbox, [])
        self.assertFalse(PasswordResetOTP.objects.filter(user=self.user).exists())
        self.assertNotIn("password_reset_otp_id", self.client.session)

    def test_registered_phone_gets_six_digit_sms_and_stores_only_hash(self):
        response = self.request_code()
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(sms.outbox), 1)
        challenge = PasswordResetOTP.objects.get(user=self.user)
        self.assertEqual(sms.outbox[-1]["to"], "963933123456")
        code = self.code_from_email()
        self.assertEqual(len(code), 6)
        self.assertTrue(code.isdigit())
        self.assertNotEqual(challenge.code_hash, code)
        self.assertTrue(challenge.expires_at <= challenge.created_at + timedelta(minutes=5, seconds=1))

    def test_account_enumeration_response_is_generic(self):
        known = self.request_code(self.user.phone_number)
        unknown = self.request_code("0999999999")
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.url, unknown.url)

    def test_wrong_code_is_rejected(self):
        self.request_code()
        response = self.verify("000000" if self.code_from_email() != "000000" else "000001")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(PasswordResetOTP.objects.get(user=self.user).verified_at)

    def test_expired_code_is_rejected(self):
        self.request_code()
        challenge = PasswordResetOTP.objects.get(user=self.user)
        challenge.expires_at = timezone.now() - timedelta(seconds=1)
        challenge.save(update_fields=["expires_at"])
        response = self.verify(self.code_from_email())
        self.assertRedirects(response, reverse("accounts:password_reset"))

    def test_code_cannot_be_reused_after_successful_verification(self):
        self.request_code()
        self.assertEqual(self.verify(self.code_from_email()).status_code, 302)
        response = self.verify(self.code_from_email())
        self.assertRedirects(response, reverse("accounts:password_reset"))

    def test_new_code_invalidates_old_code(self):
        self.request_code()
        old_code = self.code_from_email()
        challenge = PasswordResetOTP.objects.get(user=self.user)
        challenge.created_at = timezone.now() - timedelta(minutes=2)
        challenge.save(update_fields=["created_at"])
        self.request_code()
        self.assertEqual(PasswordResetOTP.objects.filter(user=self.user, consumed_at__isnull=True).count(), 1)
        response = self.verify(old_code)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(PasswordResetOTP.objects.filter(user=self.user, verified_at__isnull=False).first())

    def test_fifth_failed_attempt_consumes_code(self):
        self.request_code()
        challenge = PasswordResetOTP.objects.get(user=self.user)
        wrong = "000000" if self.code_from_email() != "000000" else "000001"
        for _ in range(5):
            self.verify(wrong)
        challenge.refresh_from_db()
        self.assertEqual(challenge.attempts, 5)
        self.assertIsNotNone(challenge.consumed_at)

    def test_send_rate_limit_prevents_immediate_resend(self):
        self.request_code()
        self.request_code()
        self.assertEqual(len(sms.outbox), 1)
        self.assertEqual(PasswordResetOTP.objects.filter(user=self.user).count(), 1)

    def test_password_does_not_change_before_valid_otp(self):
        self.request_code()
        self.verify("123456")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("OldSecurePassword!2026"))

    def test_only_verified_challenge_can_change_password_and_login_succeeds(self):
        self.request_code()
        self.assertEqual(self.verify(self.code_from_email()).status_code, 302)
        response = self.client.post(reverse("accounts:password_reset_new_password"), {
            "new_password1": "NewVeryStrongPassword!2026",
            "new_password2": "NewVeryStrongPassword!2026",
        })
        self.assertRedirects(response, reverse("accounts:password_reset_otp_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("NewVeryStrongPassword!2026"))
        challenge = PasswordResetOTP.objects.get(user=self.user)
        self.assertIsNotNone(challenge.consumed_at)
        self.assertTrue(self.client.login(username="otp_user", password="NewVeryStrongPassword!2026"))

    def test_expired_session_cannot_set_password_after_otp_verification(self):
        self.request_code()
        self.assertEqual(self.verify(self.code_from_email()).status_code, 302)
        self.client.session.flush()
        response = self.client.post(reverse("accounts:password_reset_new_password"), {
            "new_password1": "NewVeryStrongPassword!2026",
            "new_password2": "NewVeryStrongPassword!2026",
        })
        self.assertRedirects(response, reverse("accounts:password_reset"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("OldSecurePassword!2026"))

    def test_unverified_session_cannot_change_another_users_password(self):
        other = get_user_model().objects.create_user(
            username="other", phone_number="0955000001", password="OtherOldPassword!2026", role="NURSE"
        )
        response = self.client.post(reverse("accounts:password_reset_new_password"), {
            "new_password1": "NewVeryStrongPassword!2026",
            "new_password2": "NewVeryStrongPassword!2026",
        })
        self.assertRedirects(response, reverse("accounts:password_reset"))
        other.refresh_from_db()
        self.assertTrue(other.check_password("OtherOldPassword!2026"))

    def test_sms_failure_does_not_create_usable_session_challenge(self):
        with patch("core.sms.send_sms", return_value=False):
            self.request_code()
        challenge = PasswordResetOTP.objects.get(user=self.user)
        self.assertIsNotNone(challenge.consumed_at)
        self.assertNotIn("password_reset_otp_id", self.client.session)

    def test_csrf_is_required_for_otp_submission(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse("accounts:password_reset"), {"phone": self.user.phone_number})
        self.assertEqual(response.status_code, 403)

    def test_signed_in_password_change_route_remains_available(self):
        self.client.login(username="otp_user", password="OldSecurePassword!2026")
        response = self.client.get(reverse("accounts:password_change"))
        self.assertEqual(response.status_code, 200)

    def test_phone_formats_match_same_account(self):
        for raw in ("+963 933 123 456", "00963933123456", "933123456", "٠٩٣٣١٢٣٤٥٦"):
            sms.outbox.clear()
            PasswordResetOTP.objects.all().delete()
            self.request_code(raw)
            self.assertEqual(len(sms.outbox), 1, raw)

    def test_linked_patient_can_recover_by_file_phone(self):
        from patients.models import Patient

        pu = get_user_model().objects.create_user(username="pt_otp", password="OldSecurePassword!2026", role="PATIENT")
        Patient.objects.create(full_name="مريض", birth_date="1990-01-01", gender="MALE", phone="0966111222", user=pu)
        self.request_code("0966111222")
        self.assertEqual(len(sms.outbox), 1)
        self.assertEqual(PasswordResetOTP.objects.filter(user=pu).count(), 1)

    def test_shared_phone_is_ambiguous_and_sends_nothing(self):
        get_user_model().objects.create_user(
            username="dup_phone", phone_number="+963933123456", password="OtherPassword!2026", role="NURSE")
        self.request_code()
        self.assertEqual(sms.outbox, [])

    def test_staff_forms_reject_duplicate_phone(self):
        from .forms import StaffCreationForm

        form = StaffCreationForm(data={
            "username": "newstaff", "first_name": "a", "last_name": "b", "phone_number": "0933 123 456",
            "role": "NURSE", "password1": "Zx9!unique-Pass-77", "password2": "Zx9!unique-Pass-77"})
        form.is_valid()
        self.assertIn("phone_number", form.errors)
