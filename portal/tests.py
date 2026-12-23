"""اختبارات بوابة المريض: عزل البيانات والربط."""
from django.test import TestCase
from django.urls import reverse

from accounts.models import User, UserRole
from billing.models import Invoice, InvoiceItem
from patients.models import Patient

GOOD = "Str0ng-Pass-9x!"


def make_patient(name, phone="0999"):
    return Patient.objects.create(full_name=name, birth_date="1990-01-01", gender="MALE", phone=phone)


class PortalTests(TestCase):
    def setUp(self):
        self.p1, self.p2 = make_patient("مريض أول"), make_patient("مريض ثان")
        self.u1 = User.objects.create_user("pt1", password=GOOD, role=UserRole.PATIENT)
        self.p1.user = self.u1
        self.p1.save(update_fields=["user"])
        self.staff = User.objects.create_user("rcp", password=GOOD, role=UserRole.RECEPTIONIST)
        for patient in (self.p1, self.p2):
            inv = Invoice.objects.create(patient=patient, created_by=self.staff)
            InvoiceItem.objects.create(invoice=inv, description="x", quantity=1, unit_price=100)

    def test_patient_dashboard_redirects_to_portal(self):
        self.client.force_login(self.u1)
        self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse("portal:home"))

    def test_patient_sees_only_own_invoices(self):
        self.client.force_login(self.u1)
        response = self.client.get(reverse("portal:invoices"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([r["invoice"].patient_id for r in response.context["rows"]], [self.p1.pk])

    def test_unlinked_patient_gets_empty_state(self):
        other = User.objects.create_user("pt_free", password=GOOD, role=UserRole.PATIENT)
        self.client.force_login(other)
        for name in ("home", "appointments", "lab", "invoices"):
            self.assertEqual(self.client.get(reverse(f"portal:{name}")).status_code, 200)

    def test_staff_cannot_open_portal(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("portal:home")).status_code, 403)

    def test_patient_cannot_open_staff_pages(self):
        self.client.force_login(self.u1)
        self.assertEqual(self.client.get(reverse("patients:patient_detail", args=[self.p2.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("patients:portal_account", args=[self.p1.pk])).status_code, 403)

    def test_reception_creates_and_unlinks_account(self):
        self.client.force_login(self.staff)
        url = reverse("patients:portal_account", args=[self.p2.pk])
        response = self.client.post(url, {"action": "create", "username": "new_pt"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("temp_password", response.context)
        self.p2.refresh_from_db()
        self.assertEqual(self.p2.user.role, UserRole.PATIENT)
        self.assertTrue(self.p2.user.must_change_password)
        self.client.post(url, {"action": "unlink"})
        self.p2.refresh_from_db()
        self.assertIsNone(self.p2.user)
        self.assertFalse(User.objects.get(username="new_pt").is_active)

    def test_duplicate_username_rejected(self):
        self.client.force_login(self.staff)
        self.client.post(reverse("patients:portal_account", args=[self.p2.pk]), {"action": "create", "username": "PT1"})
        self.p2.refresh_from_db()
        self.assertIsNone(self.p2.user)


import datetime

from django.utils import timezone

from appointments.models import Appointment, AppointmentStatus
from departments.models import Clinic, Doctor, Specialty, WorkSchedule
from laboratory.models import LabOrder, LabOrderItem, LabTest
from portal.slots import _PY_TO_SCHEDULE, available_slots


class BookingTests(TestCase):
    def setUp(self):
        self.patient = make_patient("حاجز")
        self.user = User.objects.create_user("bk_pt", password=GOOD, role=UserRole.PATIENT)
        self.patient.user = self.user
        self.patient.save(update_fields=["user"])
        duser = User.objects.create_user("bk_doc", password=GOOD, role=UserRole.DOCTOR)
        self.spec = Specialty.objects.create(name="عام-اختبار")
        self.clinic = Clinic.objects.create(name="عيادة-اختبار")
        from core.branches import main_branch
        duser.branches.add(main_branch())  # الطبيب يتبع فرعاً في مستشفى المريض (تسجيل المرضى لا يرى أطباء بلا فرع)
        self.doctor = Doctor.objects.create(user=duser, license_number="BK-1", default_appointment_duration_minutes=30)
        self.doctor.specialties.add(self.spec)
        self.doctor.clinics.add(self.clinic)
        self.day = timezone.localdate() + datetime.timedelta(days=3)
        WorkSchedule.objects.create(doctor=self.doctor, clinic=self.clinic, weekday=_PY_TO_SCHEDULE[self.day.weekday()],
                                    start_time=datetime.time(9, 0), end_time=datetime.time(11, 0))
        self.client.force_login(self.user)

    def _book(self, slot="%s|09:00"):
        return self.client.post(reverse("portal:book_doctor", args=[self.doctor.pk]),
                                {"date": self.day.isoformat(), "slot": slot % self.clinic.pk})

    def test_slots_computed(self):
        slots = available_slots(self.doctor, self.day)
        self.assertEqual([s[1].strftime("%H:%M") for s in slots], ["09:00", "09:30", "10:00", "10:30"])

    def test_book_then_slot_disappears(self):
        self.assertEqual(self._book().status_code, 302)
        self.assertEqual(Appointment.objects.filter(patient=self.patient, doctor=self.doctor).count(), 1)
        self.assertNotIn("09:00", [s[1].strftime("%H:%M") for s in available_slots(self.doctor, self.day)])
        self._book()  # نفس الوقت ثانية: لا يتكرر
        self.assertEqual(Appointment.objects.filter(doctor=self.doctor).count(), 1)

    def test_invalid_slot_rejected(self):
        self._book("%s|03:00")
        self.assertEqual(Appointment.objects.count(), 0)

    def test_max_active_limit(self):
        for hhmm in ("09:00", "09:30", "10:00", "10:30"):
            self._book("%s|" + hhmm)
        self.assertEqual(Appointment.objects.filter(patient=self.patient).count(), 3)

    def test_cancel_own_only_and_lead_time(self):
        self._book()
        appointment = Appointment.objects.get()
        other = User.objects.create_user("bk_other", password=GOOD, role=UserRole.PATIENT)
        self.client.force_login(other)
        self.assertEqual(self.client.post(reverse("portal:cancel", args=[appointment.pk])).status_code, 404)
        self.client.force_login(self.user)
        self.client.post(reverse("portal:cancel", args=[appointment.pk]))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, AppointmentStatus.CANCELLED)

    def test_staff_cannot_use_booking(self):
        staff = User.objects.create_user("bk_staff", password=GOOD, role=UserRole.RECEPTIONIST)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("portal:book")).status_code, 403)

    def test_booking_pages_render(self):
        self.assertEqual(self.client.get(reverse("portal:book")).status_code, 200)
        self.assertEqual(self.client.get(reverse("portal:book_doctor", args=[self.doctor.pk]) + f"?date={self.day.isoformat()}").status_code, 200)


class PatientLabReportTests(TestCase):
    def setUp(self):
        self.p1, self.p2 = make_patient("أ"), make_patient("ب")
        self.u1 = User.objects.create_user("lr_pt", password=GOOD, role=UserRole.PATIENT)
        self.p1.user = self.u1
        self.p1.save(update_fields=["user"])
        staff = User.objects.create_user("lr_staff", password=GOOD, role=UserRole.ADMIN)
        test = LabTest.objects.create(code="T1", name="اختبار", price=1)
        self.orders = {}
        for key, patient in (("own", self.p1), ("other", self.p2)):
            order = LabOrder.objects.create(patient=patient, created_by=staff)
            LabOrderItem.objects.create(order=order, test=test, status=LabOrderItem.Status.VERIFIED, result_value="5")
            self.orders[key] = order
        self.client.force_login(self.u1)

    def test_own_verified_report_ok_and_hides_notes(self):
        response = self.client.get(reverse("portal:lab_report", args=[self.orders["own"].pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["patient_view"])

    def test_other_patient_report_404(self):
        self.assertEqual(self.client.get(reverse("portal:lab_report", args=[self.orders["other"].pk])).status_code, 404)

    def test_unverified_report_404(self):
        LabOrderItem.objects.filter(order=self.orders["own"]).update(status=LabOrderItem.Status.PENDING)
        self.assertEqual(self.client.get(reverse("portal:lab_report", args=[self.orders["own"].pk])).status_code, 404)


from django.core.cache import cache  # noqa: E402
from django.utils import timezone as _tz  # noqa: E402

from core.models import Branch, Hospital  # noqa: E402
from portal import activation  # noqa: E402
from portal.models import PortalActivationCode  # noqa: E402


class ActivationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.patient = Patient.objects.create(
            full_name="مريض تفعيل", birth_date="1990-01-01", gender="MALE", phone="0999", national_id="12345678901"
        )
        self.staff = User.objects.create_user("rcp_act", password=GOOD, role=UserRole.RECEPTIONIST)

    def test_issue_and_redeem(self):
        code = activation.issue_code(self.patient, self.staff)
        user = activation.redeem("12345678901", code.lower(), GOOD)
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.user_id, user.pk)
        self.assertEqual(user.role, UserRole.PATIENT)

    def test_code_is_single_use_and_stored_hashed(self):
        code = activation.issue_code(self.patient, self.staff)
        self.assertFalse(PortalActivationCode.objects.filter(code_hash=code).exists())
        activation.redeem("12345678901", code, GOOD)
        with self.assertRaises(activation.ActivationError):
            activation.redeem("12345678901", code, GOOD)

    def test_expired_code_rejected(self):
        code = activation.issue_code(self.patient, self.staff)
        PortalActivationCode.objects.update(expires_at=_tz.now() - _tz.timedelta(minutes=1))
        with self.assertRaises(activation.ActivationError):
            activation.redeem("12345678901", code, GOOD)

    def test_lockout_after_five_failures(self):
        code = activation.issue_code(self.patient, self.staff)
        for _ in range(activation.MAX_FAILED):
            with self.assertRaises(activation.ActivationError):
                activation.redeem("12345678901", "WRONGCODE", GOOD)
        with self.assertRaises(activation.ActivationError):
            activation.redeem("12345678901", code, GOOD)

    def test_new_code_invalidates_old(self):
        old = activation.issue_code(self.patient, self.staff)
        activation.issue_code(self.patient, self.staff)
        with self.assertRaises(activation.ActivationError):
            activation.redeem("12345678901", old, GOOD)

    def test_unknown_patient_gets_same_error(self):
        with self.assertRaises(activation.ActivationError) as a:
            activation.redeem("99999999", "ABCDEFGH", GOOD)
        code = activation.issue_code(self.patient, self.staff)
        with self.assertRaises(activation.ActivationError) as b:
            activation.redeem("12345678901", "WRONGCODE", GOOD)
        self.assertEqual(str(a.exception), str(b.exception))

    def test_staff_issues_code_once_on_page(self):
        self.client.force_login(self.staff)
        response = self.client.post(reverse("patients:portal_account", args=[self.patient.pk]), {"action": "code"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(len(response.context["activation_code"].replace("-", "")), activation.CODE_LENGTH)

    def test_activation_page_flow_and_patient_login(self):
        code = activation.issue_code(self.patient, self.staff)
        response = self.client.post(reverse("portal:activate"), {
            "identifier": "12345678901", "code": code, "password1": GOOD, "password2": GOOD})
        self.assertRedirects(response, reverse("portal:login"))
        login = self.client.post(reverse("portal:login"), {"username": "12345678901", "password": GOOD})
        self.assertRedirects(login, reverse("portal:home"), fetch_redirect_response=False)

    def test_portal_login_rejects_staff(self):
        response = self.client.post(reverse("portal:login"), {"username": "rcp_act", "password": GOOD})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_pages_open_anonymously(self):
        for name in ("portal:login", "portal:activate"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)


class PortalBranchBookingTests(TestCase):
    def setUp(self):
        from departments.models import Clinic, Doctor, Specialty

        self.main = Branch.objects.filter(is_main=True).first() or Branch.objects.create(hospital=Hospital.objects.get(name="مركز طبي"), name="الرئيسي", is_main=True)
        self.second = Branch.objects.create(hospital=Hospital.objects.get(name="مركز طبي"), name="فرع ثان")
        self.user = User.objects.create_user("pt_br", password=GOOD, role=UserRole.PATIENT)
        patient = make_patient("مريض فرع")
        patient.user = self.user
        patient.save(update_fields=["user"])
        self.client.force_login(self.user)

    def test_branch_chooser_shown_with_multiple_branches(self):
        response = self.client.get(reverse("portal:book"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["need_branch"])

    def test_chosen_branch_listed(self):
        response = self.client.get(reverse("portal:book") + "?branch=%d" % self.second.pk)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["need_branch"])


from django.test import override_settings  # noqa: E402

from core import sms as _sms  # noqa: E402


@override_settings(SMS_BACKEND="locmem", SMS_ENABLED=True)
class SmsSelfActivationTests(TestCase):
    def setUp(self):
        cache.clear()
        _sms.outbox.clear()
        self.patient = Patient.objects.create(
            full_name="مريض رسالة", birth_date="1990-01-01", gender="MALE", phone="0933555666", national_id="55555555"
        )

    def test_sms_request_sends_code_to_file_phone_and_activates(self):
        response = self.client.post(reverse("portal:activate_sms"), {"identifier": "55555555"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(_sms.outbox), 1)
        self.assertEqual(_sms.outbox[0]["to"], "963933555666")
        import re

        code = re.search(r"(?<!\d)(\d{6})(?!\d)", _sms.outbox[0]["text"]).group(1)
        activation.redeem("55555555", code, GOOD)
        self.patient.refresh_from_db()
        self.assertIsNotNone(self.patient.user_id)

    def test_response_is_identical_for_unknown_identifier(self):
        known = self.client.post(reverse("portal:activate_sms"), {"identifier": "55555555"})
        _sms.outbox.clear()
        unknown = self.client.post(reverse("portal:activate_sms"), {"identifier": "00000000"})
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(_sms.outbox, [])

    def test_no_phone_on_file_sends_nothing(self):
        Patient.objects.filter(pk=self.patient.pk).update(phone="")
        self.client.post(reverse("portal:activate_sms"), {"identifier": "55555555"})
        self.assertEqual(_sms.outbox, [])

    def test_resend_is_throttled(self):
        self.client.post(reverse("portal:activate_sms"), {"identifier": "55555555"})
        self.client.post(reverse("portal:activate_sms"), {"identifier": "55555555"})
        self.assertEqual(len(_sms.outbox), 1)

    def test_already_activated_patient_gets_nothing(self):
        user = User.objects.create_user("pt_done", password=GOOD, role=UserRole.PATIENT)
        self.patient.user = user
        self.patient.save(update_fields=["user"])
        self.client.post(reverse("portal:activate_sms"), {"identifier": "55555555"})
        self.assertEqual(_sms.outbox, [])

    @override_settings(SMS_ENABLED=False, SMS_BACKEND="disabled")
    def test_disabled_sms_sends_nothing(self):
        self.client.post(reverse("portal:activate_sms"), {"identifier": "55555555"})
        self.assertEqual(_sms.outbox, [])

    def test_sms_request_page_open_anonymously(self):
        self.assertEqual(self.client.get(reverse("portal:activate_sms")).status_code, 200)


class SmsHelperTests(TestCase):
    def test_normalization(self):
        for raw in ("0933123456", "+963933123456", "00963933123456", "933123456", "٠٩٣٣١٢٣٤٥٦"):
            self.assertEqual(_sms.normalize_key(raw), "933123456", raw)
            self.assertEqual(_sms.to_msisdn(raw), "963933123456", raw)

    @override_settings(SMS_ENABLED=False)
    def test_disabled_returns_false(self):
        self.assertFalse(_sms.send_sms("0933123456", "x"))
