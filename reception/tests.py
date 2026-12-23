import datetime
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from patients.models import Patient
from .models import CheckIn
from .services import register_arrival, update_checkin
from accounts.models import UserRole
from appointments.models import Appointment, AppointmentStatus
from departments.models import Clinic, Doctor, Specialty

User = get_user_model()

class ReceptionWorkflowTests(TestCase):
    def setUp(self):
        self.receptionist = User.objects.create_user(username="frontdesk_test", password="test-password-123", role="RECEPTIONIST")
        self.nurse = User.objects.create_user(username="triage_test", password="test-password-123", role="NURSE")
        self.patient = Patient.objects.create(full_name="مريض استقبال اختبار", birth_date=datetime.date(1985, 5, 5), gender="FEMALE", phone="0911111111")

    def test_arrival_and_triage_workflow(self):
        checkin = register_arrival(patient=self.patient, appointment=None, chief_complaint="صداع", registered_by=self.receptionist)
        updated = update_checkin(checkin_id=checkin.pk, actor=self.nurse, target_status=CheckIn.Status.TRIAGED, priority=CheckIn.Priority.URGENT, triage_notes="تم الفرز")
        self.assertEqual(updated.status, CheckIn.Status.TRIAGED)
        self.assertEqual(updated.priority, CheckIn.Priority.URGENT)


    def _make_appointment(self, status):
        doctor_user = User.objects.create_user(
            username=f"doctor_{status.lower()}", password="test-password-123", role=UserRole.DOCTOR
        )
        doctor = Doctor.objects.create(user=doctor_user, license_number=f"LIC-{status}")
        clinic = Clinic.objects.create(name=f"عيادة {status}")
        specialty = Specialty.objects.create(name=f"تخصص {status}")
        doctor.clinics.add(clinic)
        doctor.specialties.add(specialty)
        return Appointment.objects.create(
            patient=self.patient, doctor=doctor, clinic=clinic, specialty=specialty,
            date=datetime.date.today(), start_time=datetime.time(10, 0),
            end_time=datetime.time(10, 30), status=status,
        )

    def test_arrival_rejects_cancelled_appointment(self):
        appointment = self._make_appointment(AppointmentStatus.CANCELLED)
        with self.assertRaises(ValidationError):
            register_arrival(
                patient=self.patient, appointment=appointment, chief_complaint="مراجعة",
                registered_by=self.receptionist,
            )
        self.assertFalse(CheckIn.objects.filter(appointment=appointment).exists())

    def test_arrival_rejects_completed_or_no_show_appointment(self):
        for status in (AppointmentStatus.COMPLETED, AppointmentStatus.NO_SHOW):
            with self.subTest(status=status):
                appointment = self._make_appointment(status)
                with self.assertRaises(ValidationError):
                    register_arrival(
                        patient=self.patient, appointment=appointment, chief_complaint="مراجعة",
                        registered_by=self.receptionist,
                    )
                self.assertFalse(CheckIn.objects.filter(appointment=appointment).exists())

    def test_arrival_accepts_confirmed_appointment(self):
        appointment = self._make_appointment(AppointmentStatus.CONFIRMED)
        checkin = register_arrival(
            patient=self.patient, appointment=appointment, chief_complaint="مراجعة",
            registered_by=self.receptionist,
        )
        self.assertEqual(checkin.appointment_id, appointment.pk)

    def test_receptionist_cannot_mark_patient_in_consultation(self):
        checkin = register_arrival(patient=self.patient, appointment=None, chief_complaint="مراجعة", registered_by=self.receptionist)
        with self.assertRaises(ValidationError):
            update_checkin(checkin_id=checkin.pk, actor=self.receptionist, target_status=CheckIn.Status.IN_CONSULTATION)
