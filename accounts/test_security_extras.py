"""اختبارات حدّ محاولات الدخول ومهلة الخمول وملف manifest."""
import time

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import User, UserRole

GOOD = "Str0ng-Pass-9x!"


class LoginThrottleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("thr_user", password=GOOD, role=UserRole.DOCTOR)
        self.url = reverse("accounts:login")

    def tearDown(self):
        cache.clear()

    def test_locks_after_five_failures_even_with_correct_password(self):
        for _ in range(5):
            response = self.client.post(self.url, {"username": "thr_user", "password": "wrong"})
            self.assertEqual(response.status_code, 200)
        response = self.client.post(self.url, {"username": "thr_user", "password": GOOD})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_success_before_limit_works_and_resets(self):
        for _ in range(3):
            self.client.post(self.url, {"username": "thr_user", "password": "wrong"})
        response = self.client.post(self.url, {"username": "thr_user", "password": GOOD})
        self.assertEqual(response.status_code, 302)

    def test_other_user_not_locked(self):
        User.objects.create_user("thr_other", password=GOOD, role=UserRole.DOCTOR)
        for _ in range(5):
            self.client.post(self.url, {"username": "thr_user", "password": "wrong"})
        response = self.client.post(self.url, {"username": "thr_other", "password": GOOD})
        self.assertEqual(response.status_code, 302)


class IdleTimeoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("idle_user", password=GOOD, role=UserRole.DOCTOR)
        self.client.force_login(self.user)

    @override_settings(MCMS_IDLE_TIMEOUT_MINUTES=1)
    def test_idle_session_is_logged_out(self):
        session = self.client.session
        session["mc_last_activity"] = time.time() - 600
        session.save()
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    @override_settings(MCMS_IDLE_TIMEOUT_MINUTES=1)
    def test_active_session_stays(self):
        session = self.client.session
        session["mc_last_activity"] = time.time() - 5
        session.save()
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)

    @override_settings(MCMS_IDLE_TIMEOUT_MINUTES=0)
    def test_zero_disables(self):
        session = self.client.session
        session["mc_last_activity"] = time.time() - 99999
        session.save()
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)


class ManifestTests(TestCase):
    def test_manifest_served_to_anonymous(self):
        response = self.client.get(reverse("manifest"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("manifest+json", response["Content-Type"])
