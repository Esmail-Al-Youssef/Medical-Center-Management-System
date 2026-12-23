"""
اختبارات تطبيق referrals — جوهرها اختبار آلة الحالات فعلياً.
تحذير معتاد: مكتوبة، غير مُشغَّلة فعلياً. تُشغَّل عبر:
python manage.py test referrals
"""
import datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from accounts.models import User, UserRole
from departments.models import Doctor, Specialty
from patients.models import Patient

from .models import Referral, ReferralStatus, ReferralStatusHistory
from .state_machine import transition


class ReferralStateMachineTests(TestCase):
    def setUp(self):
        self.referring_user = User.objects.create_user(
            username="dr_ref", password="Pass123!", role=UserRole.DOCTOR
        )
        self.referring_doctor = Doctor.objects.create(user=self.referring_user, license_number="LIC-R001")

        self.target_user = User.objects.create_user(
            username="dr_target", password="Pass123!", role=UserRole.DOCTOR
        )
        self.target_doctor = Doctor.objects.create(user=self.target_user, license_number="LIC-R002")

        self.other_doctor_user = User.objects.create_user(
            username="dr_other_ref", password="Pass123!", role=UserRole.DOCTOR
        )
        self.other_doctor = Doctor.objects.create(user=self.other_doctor_user, license_number="LIC-R003")

        self.specialty = Specialty.objects.create(name="تخصص تحويل")
        self.patient = Patient.objects.create(
            full_name="مريض تحويل", birth_date=datetime.date(1985, 1, 1), gender="MALE", phone="0588888888"
        )
        self.referral = Referral.objects.create(
            patient=self.patient,
            referring_doctor=self.referring_doctor,
            target_doctor=self.target_doctor,
            target_specialty=self.specialty,
            reason="اختبار",
        )

    def test_draft_to_sent_by_referring_doctor_succeeds(self):
        """جوهر الاختبارات: انتقال مسموح من الطرف المخوَّل ينجح فعلياً ويُسجَّل في التاريخ."""
        transition(referral=self.referral, to_status=ReferralStatus.SENT, user=self.referring_user)
        self.referral.refresh_from_db()
        self.assertEqual(self.referral.status, ReferralStatus.SENT)
        self.assertIsNotNone(self.referral.sent_at)
        self.assertTrue(
            ReferralStatusHistory.objects.filter(
                referral=self.referral, from_status=ReferralStatus.DRAFT, to_status=ReferralStatus.SENT
            ).exists()
        )

    def test_draft_to_accepted_is_rejected_as_invalid_transition(self):
        """DRAFT → ACCEPTED غير موجود في REFERRAL_TRANSITIONS إطلاقاً (يجب المرور بـSENT أولاً)."""
        with self.assertRaises(ValidationError):
            transition(referral=self.referral, to_status=ReferralStatus.ACCEPTED, user=self.target_user)

    def test_unauthorized_doctor_cannot_send_referral(self):
        """طبيب ليس الطبيب المحوِّل لهذا التحويل تحديداً لا يملك صلاحية إرساله، حتى لو كان الانتقال نفسه مسموحاً."""
        with self.assertRaises(PermissionDenied):
            transition(referral=self.referral, to_status=ReferralStatus.SENT, user=self.other_doctor_user)

    def test_decline_without_reason_is_rejected(self):
        """SENT → DECLINED يتطلب decline_reason فعلياً (وليس فقط تعليقاً نظرياً)."""
        transition(referral=self.referral, to_status=ReferralStatus.SENT, user=self.referring_user)
        self.referral.refresh_from_db()
        with self.assertRaises(ValidationError):
            transition(referral=self.referral, to_status=ReferralStatus.DECLINED, user=self.target_user)

    def test_decline_with_reason_succeeds(self):
        transition(referral=self.referral, to_status=ReferralStatus.SENT, user=self.referring_user)
        self.referral.refresh_from_db()
        self.referral.decline_reason = "التخصص غير متوفر حالياً"
        self.referral.save(update_fields=["decline_reason"])
        transition(referral=self.referral, to_status=ReferralStatus.DECLINED, user=self.target_user)
        self.referral.refresh_from_db()
        self.assertEqual(self.referral.status, ReferralStatus.DECLINED)

    def test_declined_referral_has_no_further_transitions(self):
        """DECLINED نهائية فعلاً: لا توجد أي قيمة في REFERRAL_TRANSITIONS لها كمفتاح."""
        transition(referral=self.referral, to_status=ReferralStatus.SENT, user=self.referring_user)
        self.referral.refresh_from_db()
        self.referral.decline_reason = "سبب"
        self.referral.save(update_fields=["decline_reason"])
        transition(referral=self.referral, to_status=ReferralStatus.DECLINED, user=self.target_user)
        self.referral.refresh_from_db()

        with self.assertRaises(ValidationError):
            transition(referral=self.referral, to_status=ReferralStatus.SENT, user=self.referring_user)


class ReferralRecordAccessTests(TestCase):
    def setUp(self):
        from django.urls import reverse
        from accounts.models import User, UserRole
        from departments.models import Doctor
        from patients.models import Patient
        import datetime
        self.doctor_user = User.objects.create_user(username="ref_doctor_a", password="StrongPass123!", role=UserRole.DOCTOR)
        self.doctor = Doctor.objects.create(user=self.doctor_user, license_number="REF-ACCESS-A")
        self.other_user = User.objects.create_user(username="ref_doctor_b", password="StrongPass123!", role=UserRole.DOCTOR)
        self.other_doctor = Doctor.objects.create(user=self.other_user, license_number="REF-ACCESS-B")
        self.patient = Patient.objects.create(full_name="مريض تحويل", birth_date=datetime.date(1980, 1, 1), gender="MALE", phone="0555")
        self.referral = Referral.objects.create(patient=self.patient, referring_doctor=self.doctor, target_doctor=self.other_doctor, target_specialty=Specialty.objects.create(name="REF-TEST-SPEC"), reason="سبب الاختبار")
        self.reverse = reverse

    def test_unrelated_doctor_cannot_open_referral_detail(self):
        self.client.force_login(self.other_user)
        outsider = User.objects.create_user(username="ref_doctor_c", password="StrongPass123!", role=UserRole.DOCTOR)
        from departments.models import Doctor
        Doctor.objects.create(user=outsider, license_number="REF-ACCESS-C")
        self.client.force_login(outsider)
        response = self.client.get(self.reverse("referrals:referral_detail", kwargs={"pk": self.referral.pk}))
        self.assertEqual(response.status_code, 404)

    def test_unrelated_doctor_cannot_change_referral_decline_reason(self):
        from accounts.models import User, UserRole
        from departments.models import Doctor
        outsider = User.objects.create_user(username="ref_doctor_d", password="StrongPass123!", role=UserRole.DOCTOR)
        Doctor.objects.create(user=outsider, license_number="REF-ACCESS-D")
        self.client.force_login(outsider)
        response = self.client.post(self.reverse("referrals:referral_decline", kwargs={"pk": self.referral.pk}), {"decline_reason": "تغيير غير مصرح"})
        self.assertEqual(response.status_code, 404)
        self.referral.refresh_from_db()
        self.assertEqual(self.referral.decline_reason, "")


class ReferralTransitionUpdateTests(TestCase):
    def test_decline_reason_is_saved_as_part_of_authorized_transition(self):
        from accounts.models import User, UserRole
        from departments.models import Doctor
        from patients.models import Patient
        from .models import Referral, ReferralStatus
        from .state_machine import transition
        import datetime
        source_user = User.objects.create_user(username="source_doc", password="StrongPass123!", role=UserRole.DOCTOR)
        target_user = User.objects.create_user(username="target_doc", password="StrongPass123!", role=UserRole.DOCTOR)
        source = Doctor.objects.create(user=source_user, license_number="REF-UPDATE-S")
        target = Doctor.objects.create(user=target_user, license_number="REF-UPDATE-T")
        patient = Patient.objects.create(full_name="مريض انتقال", birth_date=datetime.date(1980, 1, 1), gender="MALE", phone="0566")
        referral = Referral.objects.create(patient=patient, referring_doctor=source, target_doctor=target, target_specialty=Specialty.objects.create(name="REF-TEST-SPEC"), reason="سبب")
        referral.status = ReferralStatus.SENT
        referral.save(update_fields=["status"])
        transition(referral=referral, to_status=ReferralStatus.DECLINED, user=target_user, updates={"decline_reason": "لا يناسب الحالة"})
        referral.refresh_from_db()
        self.assertEqual(referral.decline_reason, "لا يناسب الحالة")
        self.assertEqual(referral.status, ReferralStatus.DECLINED)


class ReferralSpecialtyAssignmentTests(TestCase):
    def test_specialty_doctor_can_accept_unassigned_referral(self):
        source_user = User.objects.create_user(username="ref_source_unassigned", password="StrongPass123!", role=UserRole.DOCTOR)
        target_user = User.objects.create_user(username="ref_target_unassigned", password="StrongPass123!", role=UserRole.DOCTOR)
        source = Doctor.objects.create(user=source_user, license_number="REF-UNASSIGNED-S")
        target = Doctor.objects.create(user=target_user, license_number="REF-UNASSIGNED-T")
        specialty = Specialty.objects.create(name="تخصص غير مسند")
        target.specialties.add(specialty)
        patient = Patient.objects.create(full_name="مريض تحويل تخصص", birth_date=datetime.date(1982, 1, 1), gender="MALE", phone="0577")
        referral = Referral.objects.create(patient=patient, referring_doctor=source, target_specialty=specialty, reason="تحويل حسب التخصص")

        transition(referral=referral, to_status=ReferralStatus.SENT, user=source_user)
        transition(referral=referral, to_status=ReferralStatus.ACCEPTED, user=target_user)
        referral.refresh_from_db()
        self.assertEqual(referral.target_doctor_id, target.pk)
        self.assertEqual(referral.status, ReferralStatus.ACCEPTED)

    def test_completion_requires_return_report(self):
        source_user = User.objects.create_user(username="ref_report_source", password="StrongPass123!", role=UserRole.DOCTOR)
        target_user = User.objects.create_user(username="ref_report_target", password="StrongPass123!", role=UserRole.DOCTOR)
        source = Doctor.objects.create(user=source_user, license_number="REF-REPORT-S")
        target = Doctor.objects.create(user=target_user, license_number="REF-REPORT-T")
        specialty = Specialty.objects.create(name="تخصص تقرير")
        patient = Patient.objects.create(full_name="مريض تقرير", birth_date=datetime.date(1981, 1, 1), gender="FEMALE", phone="0578")
        referral = Referral.objects.create(patient=patient, referring_doctor=source, target_doctor=target, target_specialty=specialty, reason="تحويل")
        referral.status = ReferralStatus.IN_PROGRESS
        referral.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            transition(referral=referral, to_status=ReferralStatus.COMPLETED, user=target_user)


class ReferralAppointmentSchedulingTests(TestCase):
    def test_scheduling_creates_and_links_real_appointment(self):
        from datetime import date, time, timedelta
        from django.urls import reverse
        from departments.models import Clinic, WorkSchedule
        from appointments.models import Appointment

        source_user = User.objects.create_user(
            username="schedule_source", password="StrongPass123!", role=UserRole.DOCTOR
        )
        target_user = User.objects.create_user(
            username="schedule_target", password="StrongPass123!", role=UserRole.DOCTOR
        )
        source = Doctor.objects.create(user=source_user, license_number="SCHED-SOURCE")
        target = Doctor.objects.create(user=target_user, license_number="SCHED-TARGET")
        specialty = Specialty.objects.create(name="تخصص جدولة التحويل")
        target.specialties.add(specialty)
        clinic = Clinic.objects.create(name="عيادة جدولة التحويل")
        target.clinics.add(clinic)
        patient = Patient.objects.create(
            full_name="مريض جدولة", birth_date=date(1980, 1, 1), gender="MALE", phone="0599000001"
        )
        referral = Referral.objects.create(
            patient=patient, referring_doctor=source, target_doctor=target,
            target_specialty=specialty, reason="تحويل يحتاج موعداً",
        )
        transition(referral=referral, to_status=ReferralStatus.SENT, user=source_user)
        transition(referral=referral, to_status=ReferralStatus.ACCEPTED, user=target_user)

        appointment_date = date.today() + timedelta(days=7)
        weekday_map = {5: 0, 6: 1, 0: 2, 1: 3, 2: 4, 3: 5, 4: 6}
        WorkSchedule.objects.create(
            doctor=target, clinic=clinic,
            weekday=weekday_map[appointment_date.weekday()],
            start_time=time(8, 0), end_time=time(18, 0),
        )

        self.client.force_login(target_user)
        response = self.client.post(
            reverse("referrals:referral_schedule", kwargs={"pk": referral.pk}),
            {"clinic": clinic.pk, "date": appointment_date.isoformat(),
             "start_time": "10:00", "end_time": "10:30"},
        )
        self.assertEqual(response.status_code, 302)
        referral.refresh_from_db()
        self.assertEqual(referral.status, ReferralStatus.SCHEDULED)
        self.assertIsNotNone(referral.resulting_appointment_id)
        appointment = Appointment.objects.get(pk=referral.resulting_appointment_id)
        self.assertEqual(appointment.patient_id, patient.pk)
        self.assertEqual(appointment.doctor_id, target.pk)
        self.assertEqual(appointment.specialty_id, specialty.pk)


class ReferralCreateAccessTests(TestCase):
    def setUp(self):
        from django.urls import reverse
        from appointments.models import Appointment
        from departments.models import Clinic
        from datetime import date, time

        self.doctor_user = User.objects.create_user(
            username="ref_create_doctor", password="StrongPass123!", role=UserRole.DOCTOR
        )
        self.doctor = Doctor.objects.create(user=self.doctor_user, license_number="REF-CREATE-01")
        self.patient = Patient.objects.create(
            full_name="مريض مرتبط", birth_date=datetime.date(1980, 1, 1),
            gender="MALE", phone="0555000001",
        )
        self.other_patient = Patient.objects.create(
            full_name="مريض غير مرتبط", birth_date=datetime.date(1981, 1, 1),
            gender="FEMALE", phone="0555000002",
        )
        self.specialty = Specialty.objects.create(name="تخصص إنشاء تحويل")
        self.clinic = Clinic.objects.create(name="عيادة إنشاء تحويل")
        self.appointment = Appointment.objects.create(
            patient=self.patient, doctor=self.doctor, clinic=self.clinic,
            specialty=self.specialty, date=date.today(),
            start_time=time(9, 0), end_time=time(9, 30), created_by=self.doctor_user,
        )
        self.reverse = reverse

    def test_doctor_cannot_create_referral_for_unrelated_patient(self):
        self.client.force_login(self.doctor_user)
        response = self.client.get(self.reverse(
            "referrals:referral_add", kwargs={"patient_pk": self.other_patient.pk}
        ))
        self.assertEqual(response.status_code, 404)

    def test_doctor_can_create_referral_for_patient_with_own_appointment(self):
        self.client.force_login(self.doctor_user)
        response = self.client.get(self.reverse(
            "referrals:referral_add", kwargs={"patient_pk": self.patient.pk}
        ))
        self.assertEqual(response.status_code, 200)

    def test_referral_creation_writes_audit_log_atomically(self):
        from medical_records.models import AuditLog
        from .models import Referral

        self.client.force_login(self.doctor_user)
        response = self.client.post(
            self.reverse("referrals:referral_add", kwargs={"patient_pk": self.patient.pk}),
            {
                "target_specialty": self.specialty.pk,
                "target_doctor": "",
                "reason": "طلب رأي تخصصي",
                "priority": "ROUTINE",
                "clinical_details": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        referral = Referral.objects.get(patient=self.patient, referring_doctor=self.doctor)
        self.assertTrue(AuditLog.objects.filter(
            model_name="Referral", object_id=str(referral.pk),
            action=AuditLog.Action.CREATE, performed_by=self.doctor_user,
        ).exists())
