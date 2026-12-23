"""
اختبارات تطبيق appointments — أهم مجموعة اختبارات في المشروع، لأنها
تغطي أكثر الأجزاء حساسية (منع تعارض الحجز). تحذير معتاد: مكتوبة،
غير مُشغَّلة فعلياً. تُشغَّل عبر: python manage.py test appointments

ملاحظة صادقة مهمة: اختبار IntegrityError الفعلي الناتج عن
ExclusionConstraint (appointments/models.py، الدورة 35) يتطلب
PostgreSQL فعلياً مع امتداد btree_gist مفعَّلاً — لن يعمل هذا
الاختبار تحديداً على SQLite حتى لو استُخدمت مؤقتاً للتطوير السريع،
لأن ExclusionConstraint ميزة خاصة بـPostgreSQL فقط. هذا موثَّق هنا
صراحة لتفادي ارتباك المستخدم إن حاول تشغيل الاختبارات على SQLite.
"""
import datetime
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User, UserRole
from departments.models import Clinic, Doctor, Specialty, WorkSchedule
from patients.models import Patient
from notifications.models import Notification, NotificationType

from .models import Appointment, AppointmentStatus
from .services import book_appointment, check_doctor_works_at


class AppointmentServicesTests(TestCase):
    """اختبارات الطبقة الأولى (Python) من appointments/services.py (الدورة 37)."""

    def setUp(self):
        user = User.objects.create_user(username="dr_test", password="Pass123!", role=UserRole.DOCTOR)
        self.doctor = Doctor.objects.create(user=user, license_number="LIC-T001")
        self.specialty = Specialty.objects.create(name="تخصص اختبار")
        self.clinic = Clinic.objects.create(name="عيادة اختبار")
        self.doctor.specialties.add(self.specialty)
        self.doctor.clinics.add(self.clinic)
        self.patient1 = Patient.objects.create(
            full_name="مريض 1", birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0501"
        )
        self.patient2 = Patient.objects.create(
            full_name="مريض 2", birth_date=datetime.date(1991, 1, 1), gender="FEMALE", phone="0502"
        )
        # الأحد وفق WorkSchedule.Weekday (الدورة 21): SUNDAY = 1
        WorkSchedule.objects.create(
            doctor=self.doctor, clinic=self.clinic, weekday=WorkSchedule.Weekday.SUNDAY,
            start_time=datetime.time(9, 0), end_time=datetime.time(17, 0),
        )
        # تاريخ أحد فعلي معروف للاختبار (2026-01-04 يوافق الأحد)
        self.sunday_date = datetime.date(2026, 1, 4)
        self.assertEqual(self.sunday_date.weekday(), 6)  # Python: الأحد=6

    def test_check_doctor_works_at_accepts_time_within_schedule(self):
        """لا يرفع استثناءً إذا كان الوقت ضمن جدول العمل الفعلي."""
        try:
            check_doctor_works_at(self.doctor, self.sunday_date, datetime.time(10, 0), datetime.time(10, 30))
        except ValidationError:
            self.fail("رفع ValidationError رغم أن الوقت ضمن جدول عمل الطبيب فعلياً.")

    def test_check_doctor_works_at_rejects_time_outside_schedule(self):
        with self.assertRaises(ValidationError):
            check_doctor_works_at(self.doctor, self.sunday_date, datetime.time(20, 0), datetime.time(20, 30))

    def test_book_appointment_succeeds_for_valid_slot(self):
        appointment = book_appointment(
            patient=self.patient1, doctor=self.doctor, clinic=self.clinic, specialty=self.specialty,
            date=self.sunday_date, start_time=datetime.time(10, 0), end_time=datetime.time(10, 30),
            created_by=None,
        )
        self.assertEqual(appointment.status, AppointmentStatus.SCHEDULED)

    def test_book_appointment_rejects_overlapping_slot_same_doctor(self):
        """
        جوهر اختبارات appointments: التحقق الفعلي (منطقياً، عبر
        الطبقة الأولى في Python) من رفض حجز متعارض لنفس الطبيب.
        """
        book_appointment(
            patient=self.patient1, doctor=self.doctor, clinic=self.clinic, specialty=self.specialty,
            date=self.sunday_date, start_time=datetime.time(10, 0), end_time=datetime.time(10, 30),
            created_by=None,
        )
        with self.assertRaises(ValidationError):
            book_appointment(
                patient=self.patient2, doctor=self.doctor, clinic=self.clinic, specialty=self.specialty,
                date=self.sunday_date, start_time=datetime.time(10, 15), end_time=datetime.time(10, 45),
                created_by=None,
            )


    def test_schedule_must_match_selected_clinic(self):
        other_clinic = Clinic.objects.create(name="عيادة غير مجدولة")
        with self.assertRaises(ValidationError):
            book_appointment(
                patient=self.patient1, doctor=self.doctor, clinic=other_clinic, specialty=self.specialty,
                date=self.sunday_date, start_time=datetime.time(10, 0), end_time=datetime.time(10, 30), created_by=None,
            )

    def test_update_fields_keeps_stored_time_range_in_sync(self):
        appointment = book_appointment(
            patient=self.patient1, doctor=self.doctor, clinic=self.clinic, specialty=self.specialty,
            date=self.sunday_date, start_time=datetime.time(10, 0), end_time=datetime.time(10, 30),
            created_by=None,
        )
        new_date = self.sunday_date + datetime.timedelta(days=7)
        appointment.date = new_date
        appointment.save(update_fields=["date"])
        appointment.refresh_from_db()

        from django.utils import timezone as _tz
        self.assertEqual(_tz.localtime(appointment.time_range.lower).date(), new_date)
        self.assertEqual(_tz.localtime(appointment.time_range.upper).date(), new_date)
        self.assertEqual(_tz.localtime(appointment.time_range.lower).time(), datetime.time(10, 0))
        self.assertEqual(_tz.localtime(appointment.time_range.upper).time(), datetime.time(10, 30))

    def test_cancelled_appointment_does_not_block_new_booking(self):
        """
        يتحقق من أن ACTIVE_APPOINTMENT_STATUSES (الدورة 35) يعمل فعلياً:
        موعد ملغى لا يمنع حجز موعد جديد في نفس الوقت.
        """
        first = book_appointment(
            patient=self.patient1, doctor=self.doctor, clinic=self.clinic, specialty=self.specialty,
            date=self.sunday_date, start_time=datetime.time(11, 0), end_time=datetime.time(11, 30),
            created_by=None,
        )
        first.status = AppointmentStatus.CANCELLED
        first.cancel_reason = "اختبار"
        first.save()

        try:
            book_appointment(
                patient=self.patient2, doctor=self.doctor, clinic=self.clinic, specialty=self.specialty,
                date=self.sunday_date, start_time=datetime.time(11, 0), end_time=datetime.time(11, 30),
                created_by=None,
            )
        except ValidationError:
            self.fail("رفض حجز في وقت موعد ملغى سابقاً، رغم أن الإلغاء يجب أن يحرر الوقت فعلياً.")


class AppointmentViewsPermissionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.receptionist = User.objects.create_user(
            username="rec_apt", password="Pass123!", role=UserRole.RECEPTIONIST
        )
        self.doctor_user = User.objects.create_user(
            username="doc_apt", password="Pass123!", role=UserRole.DOCTOR
        )

    def test_doctor_cannot_book_appointment(self):
        """الطبيب ليس ضمن allowed_roles لـAppointmentCreateView (الدورة 40)."""
        self.client.login(username="doc_apt", password="Pass123!")
        response = self.client.get(reverse("appointments:appointment_add"))
        self.assertEqual(response.status_code, 403)

    def test_receptionist_can_book_appointment_page(self):
        self.client.login(username="rec_apt", password="Pass123!")
        response = self.client.get(reverse("appointments:appointment_add"))
        self.assertEqual(response.status_code, 200)


class AppointmentNotificationIntegrationTests(TestCase):
    """يتحقق من ربط حجز الموعد بإنشاء إشعار داخلي للطبيب."""

    def setUp(self):
        self.client = Client()
        self.receptionist = User.objects.create_user(
            username="rec_notify", password="Pass123!", role=UserRole.RECEPTIONIST
        )
        doctor_user = User.objects.create_user(
            username="doc_notify", password="Pass123!", role=UserRole.DOCTOR
        )
        self.doctor = Doctor.objects.create(user=doctor_user, license_number="LIC-NOTIFY")
        self.specialty = Specialty.objects.create(name="تخصص إشعار")
        self.clinic = Clinic.objects.create(name="عيادة إشعار")
        self.doctor.specialties.add(self.specialty)
        self.doctor.clinics.add(self.clinic)
        self.patient = Patient.objects.create(
            full_name="مريض الإشعار", birth_date=date(1990, 1, 1), gender="MALE", phone="0500000000"
        )
        # اختيار يوم الأحد القادم حتى يبقى الاختبار صالحاً في أي يوم تشغيل.
        days_until_sunday = (6 - date.today().weekday()) % 7 or 7
        self.appointment_date = date.today() + timedelta(days=days_until_sunday)
        # ترميز WorkSchedule: السبت=0، الأحد=1.
        WorkSchedule.objects.create(
            doctor=self.doctor,
            clinic=self.clinic,
            weekday=WorkSchedule.Weekday.SUNDAY,
            start_time=datetime.time(9, 0),
            end_time=datetime.time(17, 0),
        )

    def test_successful_booking_creates_internal_notification_for_doctor(self):
        self.client.login(username="rec_notify", password="Pass123!")
        response = self.client.post(
            reverse("appointments:appointment_add"),
            {
                "patient": self.patient.pk,
                "doctor": self.doctor.pk,
                "clinic": self.clinic.pk,
                "specialty": self.specialty.pk,
                "date": self.appointment_date.isoformat(),
                "start_time": "10:00",
                "end_time": "10:30",
            },
        )
        self.assertEqual(response.status_code, 302)
        notification = Notification.objects.get(user=self.doctor.user)
        self.assertEqual(notification.notification_type, NotificationType.APPOINTMENT)
        self.assertTrue(notification.is_sent_internally)
        self.assertFalse(notification.is_sent_externally)
        self.assertIn(self.patient.full_name, notification.message)
        self.assertEqual(notification.related_model_name, "Appointment")
