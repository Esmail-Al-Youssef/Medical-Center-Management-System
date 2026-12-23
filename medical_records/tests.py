"""
اختبارات تطبيق medical_records. تحذير معتاد: مكتوبة، غير مُشغَّلة فعلياً.
تُشغَّل عبر: python manage.py test medical_records
"""
import datetime

from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User, UserRole
from departments.models import Clinic, Doctor, Nurse, Specialty
from appointments.models import Appointment
from patients.models import Patient

from .forms import VisitForm
from .models import AuditLog, Visit, VitalSigns
from .vital_forms import VitalSignsForm


class VisitFormTests(TestCase):
    def test_blood_pressure_requires_both_values_together(self):
        """يتحقق فعلياً من قاعدة clean() في VisitForm (الدورة 46)."""
        form = VisitForm(data={
            "chief_complaint": "صداع", "diagnosis": "إجهاد",
            "blood_pressure_systolic": 120,  # بلا diastolic
        })
        self.assertFalse(form.is_valid())
        self.assertIn("يجب إدخال كلا قيمتي ضغط الدم", str(form.errors))

    def test_valid_form_with_both_blood_pressure_values(self):
        form = VisitForm(data={
            "chief_complaint": "فحص دوري", "diagnosis": "سليم",
            "blood_pressure_systolic": 120, "blood_pressure_diastolic": 80,
        })
        self.assertTrue(form.is_valid())


class VisitCreateViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.doctor_user = User.objects.create_user(
            username="dr_visit", password="Pass123!", role=UserRole.DOCTOR
        )
        self.doctor = Doctor.objects.create(user=self.doctor_user, license_number="LIC-V001")
        self.patient = Patient.objects.create(
            full_name="مريض الزيارة", birth_date=datetime.date(1988, 1, 1), gender="MALE", phone="0599999999"
        )
        self.clinic = Clinic.objects.create(name="عيادة اختبار الزيارة")
        self.specialty = Specialty.objects.create(name="تخصص اختبار الزيارة")
        self.appointment = Appointment.objects.create(
            patient=self.patient, doctor=self.doctor, clinic=self.clinic,
            specialty=self.specialty, date=datetime.date.today(),
            start_time=datetime.time(10, 0), end_time=datetime.time(10, 20),
            created_by=self.doctor_user,
        )

    def test_doctor_can_create_visit_and_audit_log_is_recorded(self):
        """
        جوهر اختبارات هذا التطبيق: يتحقق أن AuditLog يُسجَّل فعلياً
        عند إنشاء زيارة (وليس فقط أن الزيارة نفسها تُحفظ).
        """
        self.client.login(username="dr_visit", password="Pass123!")
        response = self.client.post(
            reverse("medical_records:visit_add", kwargs={"patient_pk": self.patient.pk}),
            {"chief_complaint": "سعال", "diagnosis": "التهاب بسيط", "treatment_plan": "راحة وسوائل"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Visit.objects.count(), 1)
        visit = Visit.objects.first()
        self.assertEqual(visit.patient, self.patient)
        self.assertEqual(visit.doctor, self.doctor)

        audit_entries = AuditLog.objects.filter(model_name="Visit", object_id=str(visit.pk))
        self.assertTrue(audit_entries.filter(action=AuditLog.Action.CREATE).exists())

    def test_non_doctor_cannot_create_visit(self):
        """
        يتحقق من التصحيح الذي أجريته في views.py (الدورة 47): تضييق
        allowed_roles إلى DOCTOR فقط، رغم أن DoctorOnlyMixin كان يسمح
        بـADMIN أيضاً.
        """
        admin_user = User.objects.create_user(
            username="admin_visit", password="Pass123!", role=UserRole.ADMIN
        )
        self.client.login(username="admin_visit", password="Pass123!")
        response = self.client.get(
            reverse("medical_records:visit_add", kwargs={"patient_pk": self.patient.pk})
        )
        self.assertEqual(response.status_code, 403)

    def test_doctor_cannot_open_another_doctors_visit(self):
        other_user = User.objects.create_user(
            username="dr_other_visit", password="Pass123!", role=UserRole.DOCTOR
        )
        other_doctor = Doctor.objects.create(user=other_user, license_number="LIC-V002")
        visit = Visit.objects.create(
            patient=self.patient, doctor=other_doctor,
            chief_complaint="خاص", diagnosis="خاص",
        )
        self.client.login(username="dr_visit", password="Pass123!")
        response = self.client.get(reverse("medical_records:visit_detail", kwargs={"pk": visit.pk}))
        self.assertEqual(response.status_code, 404)
        self.assertFalse(AuditLog.objects.filter(
            model_name="Visit", object_id=str(visit.pk), action=AuditLog.Action.VIEW
        ).exists())

    def test_doctor_cannot_create_visit_for_unassigned_patient(self):
        other_patient = Patient.objects.create(
            full_name="مريض غير مرتبط", birth_date=datetime.date(1990, 1, 1),
            gender="FEMALE", phone="0500000000",
        )
        self.client.login(username="dr_visit", password="Pass123!")
        response = self.client.get(reverse(
            "medical_records:visit_add", kwargs={"patient_pk": other_patient.pk}
        ))
        self.assertEqual(response.status_code, 404)

    def test_visit_detail_view_records_audit_log_on_view(self):
        visit = Visit.objects.create(
            patient=self.patient, doctor=self.doctor, chief_complaint="تجربة", diagnosis="تجربة"
        )
        self.client.login(username="dr_visit", password="Pass123!")
        self.client.get(reverse("medical_records:visit_detail", kwargs={"pk": visit.pk}))
        self.assertTrue(
            AuditLog.objects.filter(
                model_name="Visit", object_id=str(visit.pk), action=AuditLog.Action.VIEW
            ).exists()
        )


class VitalSignsWorkflowTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.nurse_user = User.objects.create_user(username="nurse_vitals", password="Pass123!", role=UserRole.NURSE)
        self.nurse = Nurse.objects.create(user=self.nurse_user)
        self.clinic = Clinic.objects.create(name="عيادة التمريض")
        self.nurse.clinics.add(self.clinic)
        doctor_user = User.objects.create_user(username="doctor_vitals", password="Pass123!", role=UserRole.DOCTOR)
        doctor = Doctor.objects.create(user=doctor_user, license_number="LIC-VITAL-01")
        patient = Patient.objects.create(full_name="مريض العلامات", birth_date=datetime.date(1985, 1, 1), gender="MALE", phone="0511111111")
        specialty = Specialty.objects.create(name="تخصص العلامات")
        appointment = Appointment.objects.create(
            patient=patient, doctor=doctor, clinic=self.clinic, specialty=specialty,
            date=datetime.date.today(), start_time=datetime.time(11, 0), end_time=datetime.time(11, 20), created_by=doctor_user,
        )
        self.visit = Visit.objects.create(patient=patient, doctor=doctor, appointment=appointment, chief_complaint="فحص", diagnosis="قيد التقييم")

    def test_nurse_can_record_vitals_for_assigned_clinic_and_audit_is_created(self):
        self.client.login(username="nurse_vitals", password="Pass123!")
        response = self.client.post(reverse("medical_records:vital_signs_add", kwargs={"visit_pk": self.visit.pk}), {
            "blood_pressure_systolic": 120, "blood_pressure_diastolic": 80,
            "heart_rate": 72, "temperature_celsius": "36.7",
            "respiratory_rate": 16, "oxygen_saturation": 98,
            "weight_kg": "70.00", "height_cm": "175.0", "note": "تم القياس",
        })
        self.assertEqual(response.status_code, 302)
        record = VitalSigns.objects.get(visit=self.visit)
        self.assertEqual(record.recorded_by, self.nurse_user)
        self.assertTrue(AuditLog.objects.filter(model_name="VitalSigns", object_id=str(record.pk), action=AuditLog.Action.CREATE).exists())

    def test_nurse_cannot_access_visit_outside_assigned_clinic(self):
        other_clinic = Clinic.objects.create(name="عيادة خارج النطاق")
        self.visit.appointment.clinic = other_clinic
        self.visit.appointment.save()
        self.client.login(username="nurse_vitals", password="Pass123!")
        response = self.client.get(reverse("medical_records:vital_signs_add", kwargs={"visit_pk": self.visit.pk}))
        self.assertEqual(response.status_code, 404)

    def test_vital_form_rejects_invalid_blood_pressure_and_oxygen(self):
        form = VitalSignsForm(data={"blood_pressure_systolic": 70, "blood_pressure_diastolic": 90, "oxygen_saturation": 120})
        self.assertFalse(form.is_valid())
