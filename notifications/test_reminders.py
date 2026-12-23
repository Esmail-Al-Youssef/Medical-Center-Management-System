from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from . import reminder_backends


class ReminderBackendTests(SimpleTestCase):
    @override_settings(MCMS_REMINDER_BACKEND="console")
    def test_console_logs_only(self):
        self.assertEqual(reminder_backends.send("0999", "hi"), "LOGGED")

    @override_settings(MCMS_REMINDER_BACKEND="webhook", MCMS_REMINDER_WEBHOOK_URL="")
    def test_webhook_requires_url(self):
        with self.assertRaises(reminder_backends.ReminderError):
            reminder_backends.send("0999", "hi")

    @override_settings(MCMS_REMINDER_BACKEND="webhook", MCMS_REMINDER_WEBHOOK_URL="https://example.invalid/hook", MCMS_REMINDER_WEBHOOK_TOKEN="t")
    def test_webhook_success_and_payload(self):
        response = mock.MagicMock()
        response.status = 200
        response.__enter__.return_value = response
        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            self.assertEqual(reminder_backends.send("0999", "hi"), "SENT")
        request = urlopen.call_args[0][0]
        self.assertIn(b'"to"', request.data)
        self.assertEqual(request.headers["Authorization"], "Bearer t")

    @override_settings(MCMS_REMINDER_BACKEND="nope")
    def test_unknown_backend(self):
        with self.assertRaises(reminder_backends.ReminderError):
            reminder_backends.send("0999", "hi")


class ReminderCommandTests(TestCase):
    def test_runs_with_no_appointments(self):
        out = StringIO()
        call_command("send_appointment_reminders", stdout=out)
        self.assertIn("sent_or_logged=0", out.getvalue())
