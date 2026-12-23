"""اختبارات الواجهة البرمجية وWebhooks واستبيان الرضا."""
from core.test_utils import make_hospital
import datetime
import hashlib
import hmac
from unittest import mock

from django.core.management import call_command
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings, tag
from django.urls import reverse
from django.utils import timezone

from accounts.models import User, UserRole
from appointments.models import Appointment, AppointmentStatus, VisitFeedback
from departments.models import Clinic, Doctor, Specialty
from core.models import Hospital
from integrations import webhooks
from integrations.models import ApiKey, WebhookDelivery, WebhookEndpoint
from patients.models import Patient

GOOD = "Str0ng-Pass-9x!"


def make_world():
    patient = Patient.objects.create(full_name="مريض API", birth_date="1990-01-01", gender="MALE", phone="0911")
    duser = User.objects.create_user("api_doc", password=GOOD, role=UserRole.DOCTOR)
    doctor = Doctor.objects.create(user=duser, license_number="API-1")
    spec, clinic = Specialty.objects.create(name="س"), Clinic.objects.create(name="ع")
    doctor.specialties.add(spec)
    doctor.clinics.add(clinic)
    return patient, doctor, spec, clinic


def book(patient, doctor, spec, clinic, day, hour=9, status=AppointmentStatus.SCHEDULED):
    return Appointment.objects.create(patient=patient, doctor=doctor, clinic=clinic, specialty=spec, date=day,
                                      start_time=datetime.time(hour, 0), end_time=datetime.time(hour, 30), status=status)


class ApiTests(TestCase):
    def setUp(self):
        self.patient, self.doctor, self.spec, self.clinic = make_world()
        self.key, self.raw = ApiKey.issue(name="ERP", scopes="appointments:read")
        self.auth = {"HTTP_AUTHORIZATION": f"Bearer {self.raw}"}

    def test_requires_valid_key(self):
        self.assertEqual(self.client.get(reverse("api_ping")).status_code, 401)
        self.assertEqual(self.client.get(reverse("api_ping"), HTTP_AUTHORIZATION="Bearer mcms_deadbeef_x").status_code, 401)
        self.assertEqual(self.client.get(reverse("api_ping"), **self.auth).status_code, 200)

    def test_key_stored_hashed(self):
        self.assertNotIn(self.raw, self.key.key_hash)
        self.assertEqual(self.key.key_hash, hashlib.sha256(self.raw.encode()).hexdigest())

    def test_inactive_key_rejected(self):
        ApiKey.objects.filter(pk=self.key.pk).update(is_active=False)
        self.assertEqual(self.client.get(reverse("api_ping"), **self.auth).status_code, 401)

    def test_scope_enforced(self):
        self.assertEqual(self.client.get(reverse("api_patients") + "?medical_number=x", **self.auth).status_code, 403)

    def test_appointments_listing_has_no_pii(self):
        book(self.patient, self.doctor, self.spec, self.clinic, timezone.localdate() + datetime.timedelta(days=1))
        body = self.client.get(reverse("api_appointments"), **self.auth).json()
        self.assertEqual(body["count"], 1)
        self.assertNotIn("full_name", body["results"][0])
        self.assertEqual(body["results"][0]["medical_number"], self.patient.medical_number)

    def test_patients_scope_and_lookup(self):
        _key, raw = ApiKey.issue(name="CRM", scopes="patients:read")
        auth = {"HTTP_AUTHORIZATION": f"Bearer {raw}"}
        ok = self.client.get(reverse("api_patients") + f"?medical_number={self.patient.medical_number}", **auth)
        self.assertEqual(ok.json()["full_name"], "مريض API")
        self.assertEqual(self.client.get(reverse("api_patients") + "?medical_number=NOPE", **auth).status_code, 404)
        self.assertEqual(self.client.get(reverse("api_patients"), **auth).status_code, 400)

    def test_post_not_allowed(self):
        self.assertEqual(self.client.post(reverse("api_ping"), **self.auth).status_code, 405)

    def test_create_api_key_command(self):
        from io import StringIO
        out = StringIO()
        call_command("create_api_key", "X", hospital_id=Hospital.objects.get(name="مركز طبي").pk, stdout=out)
        self.assertIn("mcms_", out.getvalue())


class WebhookTests(TestCase):
    def setUp(self):
        self.patient, self.doctor, self.spec, self.clinic = make_world()
        self.endpoint = WebhookEndpoint.objects.create(name="hook", url="https://example.com/hook", secret="s3cret", hospital=Hospital.objects.get(name="مركز طبي"))

    def test_appointment_created_enqueues(self):
        with self.captureOnCommitCallbacks(execute=True):
            book(self.patient, self.doctor, self.spec, self.clinic, timezone.localdate() + datetime.timedelta(days=1))
        delivery = WebhookDelivery.objects.get()
        self.assertEqual(delivery.event, "appointment.created")
        self.assertNotIn("full_name", str(delivery.payload))

    def test_cancel_enqueues_once(self):
        with self.captureOnCommitCallbacks(execute=True):
            appointment = book(self.patient, self.doctor, self.spec, self.clinic, timezone.localdate() + datetime.timedelta(days=1))
        with self.captureOnCommitCallbacks(execute=True):
            appointment.status = AppointmentStatus.CANCELLED
            appointment.save()
        self.assertEqual(sorted(WebhookDelivery.objects.values_list("event", flat=True)), ["appointment.cancelled", "appointment.created"])

    def test_delivery_is_signed(self):
        with self.captureOnCommitCallbacks(execute=True):
            book(self.patient, self.doctor, self.spec, self.clinic, timezone.localdate() + datetime.timedelta(days=1))
        delivery = WebhookDelivery.objects.get()
        captured = {}

        class FakeResponse:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def fake_urlopen(request, timeout):
            captured["body"], captured["sig"] = request.data, request.get_header("X-mcms-signature")
            return FakeResponse()

        with mock.patch.object(webhooks, "_is_public_host", return_value=True), mock.patch("urllib.request.urlopen", fake_urlopen):
            self.assertTrue(webhooks.deliver(delivery))
        expected = hmac.new(b"s3cret", captured["body"], hashlib.sha256).hexdigest()
        self.assertEqual(captured["sig"], f"sha256={expected}")
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, WebhookDelivery.Status.SENT)

    def test_private_address_blocked_and_retries_then_fails(self):
        endpoint = WebhookEndpoint.objects.create(name="internal", url="https://127.0.0.1/hook", secret="x", hospital=Hospital.objects.get(name="مركز طبي"))
        delivery = WebhookDelivery.objects.create(endpoint=endpoint, event="appointment.created", payload={})
        for _ in range(webhooks.MAX_ATTEMPTS):
            webhooks.deliver(delivery)
        delivery.refresh_from_db()
        self.assertEqual(delivery.status, WebhookDelivery.Status.FAILED)
        self.assertIn("داخلية", delivery.last_error)

    @override_settings(DEBUG=False)
    def test_http_scheme_rejected_in_production(self):
        self.assertTrue(webhooks.validate_url("http://example.com/x"))


class FeedbackTests(TestCase):
    def setUp(self):
        self.patient, self.doctor, self.spec, self.clinic = make_world()
        self.user = User.objects.create_user("fb_pt", password=GOOD, role=UserRole.PATIENT)
        self.patient.user = self.user
        self.patient.save(update_fields=["user"])
        self.done = book(self.patient, self.doctor, self.spec, self.clinic, timezone.localdate() - datetime.timedelta(days=1), status=AppointmentStatus.COMPLETED)
        self.client.force_login(self.user)

    def test_rate_once(self):
        url = reverse("portal:rate", args=[self.done.pk])
        self.client.post(url, {"rating": "5"})
        self.client.post(url, {"rating": "1"})
        self.assertEqual(VisitFeedback.objects.get().rating, 5)

    def test_invalid_rating_and_foreign_appointment(self):
        self.client.post(reverse("portal:rate", args=[self.done.pk]), {"rating": "9"})
        self.assertEqual(VisitFeedback.objects.count(), 0)
        other = Patient.objects.create(full_name="آخر", birth_date="1990-01-01", gender="MALE", phone="2")
        theirs = book(other, self.doctor, self.spec, self.clinic, timezone.localdate() - datetime.timedelta(days=2), status=AppointmentStatus.COMPLETED)
        self.assertEqual(self.client.post(reverse("portal:rate", args=[theirs.pk]), {"rating": "5"}).status_code, 404)

    def test_scheduled_appointment_not_ratable(self):
        future = book(self.patient, self.doctor, self.spec, self.clinic, timezone.localdate() + datetime.timedelta(days=2), hour=11)
        self.assertEqual(self.client.post(reverse("portal:rate", args=[future.pk]), {"rating": "5"}).status_code, 404)


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class ScopedIntegrationTests(TestCase):
    def setUp(self):
        self.h1 = make_hospital()[0]
        self.h2 = Hospital.objects.create(name="مستشفى ثانٍ")

    def test_key_without_hospital_is_refused(self):
        with self.assertRaises(ValidationError):
            ApiKey.issue(name="x", scopes="patients:read")
        with self.assertRaises(ValidationError):
            WebhookEndpoint.objects.create(name="h", url="https://example.com/h", secret="s")

    def test_key_of_one_hospital_cannot_read_patient_of_another(self):
        from core.models import Branch
        from patients.models import Patient

        branch2 = Branch.objects.create(name="ف٢", hospital=self.h2, is_main=True)
        p2 = Patient.objects.create(full_name="مريض ٢", birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0911", hospital=self.h2, branch=branch2)
        _key, raw = ApiKey.issue(name="k1", scopes="patients:read", hospital=self.h1)
        resp = self.client.get("/api/v1/patients/", {"medical_number": p2.medical_number}, HTTP_AUTHORIZATION=f"Bearer {raw}")
        self.assertEqual(resp.status_code, 404)

    def test_webhook_goes_only_to_event_hospital(self):
        from integrations.webhooks import enqueue

        e1 = WebhookEndpoint.objects.create(name="a", url="https://example.com/a", secret="s", hospital=self.h1)
        WebhookEndpoint.objects.create(name="b", url="https://example.com/b", secret="s", hospital=self.h2)
        with self.captureOnCommitCallbacks(execute=True):
            enqueue("appointment.created", {"id": 1}, hospital_id=self.h1.pk)
        self.assertEqual([d.endpoint_id for d in WebhookDelivery.objects.all()], [e1.pk])
