import os

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import URLPattern, URLResolver, get_resolver

from accounts.models import UserRole

SKIP_WORDS = ("logout", "media", "static", "__debug__")
REGEX_CHARS = set("<(^$*+[\\")


def _collect(patterns, prefix=""):
    found = []
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            found.extend(_collect(pattern.url_patterns, route))
        elif isinstance(pattern, URLPattern):
            if any(ch in route for ch in REGEX_CHARS) or any(w in route for w in SKIP_WORDS):
                continue
            found.append("/" + route)
    return found


class RoleSmokeTests(TestCase):
    """Every role opens every static page: no server error, and staff pages stay admin-only."""

    def test_every_static_page_for_every_role(self):
        User = get_user_model()
        urls = sorted(set(_collect(get_resolver().url_patterns)))
        lines, server_errors, creation_problems, staff_leaks = [], [], [], []
        for role, _label in UserRole.choices:
            user = User(username="smoke_" + role.lower(), role=role, is_active=True)
            user.set_unusable_password()
            try:
                user.save()
            except Exception as exc:  # noqa: BLE001
                creation_problems.append("%s: %s" % (role, exc))
                continue
            if role == UserRole.DOCTOR:
                try:
                    from departments.models import Doctor
                    Doctor.objects.create(user=user, license_number="SMOKE-0001")
                except Exception as exc:  # noqa: BLE001
                    creation_problems.append("DOCTOR profile: %s" % exc)
            client = Client(raise_request_exception=False)
            client.force_login(user)
            for url in urls:
                status = client.get(url).status_code
                lines.append("%s\t%s\t%s" % (role, url, status))
                if status >= 500:
                    server_errors.append("%s %s -> %s" % (role, url, status))
                if url.startswith("/accounts/staff/") and role != UserRole.ADMIN and status == 200:
                    staff_leaks.append("%s %s -> 200" % (role, url))
        path = os.environ.get("MCMS_MATRIX_FILE")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines))
        self.assertEqual(creation_problems, [], "could not create test users: %s" % creation_problems)
        self.assertEqual(server_errors, [], "pages returning 5xx: %s" % server_errors)
        self.assertEqual(staff_leaks, [], "staff pages opened by non-admin: %s" % staff_leaks)
