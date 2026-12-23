"""اختبارات الجاهزية للإنتاج: فحوص الصحة، ترويسات الأمان، تسجيل الأحداث."""
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User, UserRole

GOOD = "Str0ng-Pass-9x!"


class HealthTests(TestCase):
    def test_healthz_public(self):
        response = self.client.get(reverse("healthz"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_readyz_checks_db_and_cache(self):
        response = self.client.get(reverse("readyz"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["checks"], {"database": "ok", "cache": "ok"})

    def test_robots_disallows_all(self):
        self.assertIn("Disallow: /", self.client.get(reverse("robots")).content.decode())


class SecurityHeaderTests(TestCase):
    def test_csp_on_public_page(self):
        response = self.client.get(reverse("accounts:login"))
        csp = response["Content-Security-Policy"]
        self.assertIn("script-src 'self'", csp)
        script_src = [part for part in csp.split(";") if part.strip().startswith("script-src")][0]
        self.assertNotIn("unsafe-inline", script_src)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("Permissions-Policy", response)

    @override_settings(MCMS_CSP_MODE="report-only")
    def test_report_only_mode(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertNotIn("Content-Security-Policy", response)
        self.assertIn("Content-Security-Policy-Report-Only", response)

    def test_authenticated_pages_not_cached(self):
        user = User.objects.create_user("hdr_user", password=GOOD, role=UserRole.RECEPTIONIST)
        self.client.force_login(user)
        self.assertIn("no-store", self.client.get(reverse("dashboard:home"))["Cache-Control"])

    def test_no_inline_scripts_or_handlers_in_templates(self):
        import re
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent / "templates"
        bad = []
        for path in root.rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            if re.search(r"<script(?![^>]*\bsrc=)", text) or re.search(r"\son(click|submit|change|load|error)=", text):
                bad.append(str(path.relative_to(root)))
        self.assertEqual(bad, [], "CSP يمنع السكربتات/المعالجات المضمّنة")


class SecurityLoggingTests(TestCase):
    def test_failed_login_is_logged_without_password(self):
        User.objects.create_user("log_user", password=GOOD, role=UserRole.DOCTOR)
        with self.assertLogs("mcms.security", level="WARNING") as captured:
            self.client.post(reverse("accounts:login"), {"username": "log_user", "password": "wrong-pass-123"})
        joined = "\n".join(captured.output)
        self.assertIn("login_failed", joined)
        self.assertNotIn("wrong-pass-123", joined)
