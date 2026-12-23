"""
اختبارات تطبيق departments.

تحذير صادق (مكرَّر من accounts/tests.py الدورة 20): هذا الملف مكتوب
فعلياً لكنه غير مُشغَّل فعلياً هنا (لا Django متاح). ستُشغَّل فعلياً عبر:

    python manage.py test departments
"""
import datetime

from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import User, UserRole

from .models import Clinic, Doctor, Nurse, Specialty, WorkSchedule
from .forms import DoctorForm, NurseForm


class SpecialtyModelTests(TestCase):
    def test_specialty_name_must_be_unique(self):
        """يتحقق من unique=True على name فعلياً على مستوى قاعدة البيانات."""
        Specialty.objects.create(name="طب القلب")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Specialty.objects.create(name="طب القلب")


class DoctorModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="dr_sami", password="Pass123!", role=UserRole.DOCTOR
        )
        self.specialty = Specialty.objects.create(name="طب الأطفال")
        self.clinic = Clinic.objects.create(name="عيادة 1")

    def test_doctor_license_number_must_be_unique(self):
        Doctor.objects.create(user=self.user, license_number="LIC-1001")
        other_user = User.objects.create_user(
            username="dr_other", password="Pass123!", role=UserRole.DOCTOR
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Doctor.objects.create(user=other_user, license_number="LIC-1001")

    def test_doctor_can_have_multiple_specialties_and_clinics(self):
        doctor = Doctor.objects.create(user=self.user, license_number="LIC-2002")
        second_specialty = Specialty.objects.create(name="الطب الباطني")
        doctor.specialties.add(self.specialty, second_specialty)
        doctor.clinics.add(self.clinic)
        self.assertEqual(doctor.specialties.count(), 2)
        self.assertEqual(doctor.clinics.count(), 1)


class WorkScheduleConstraintTests(TestCase):
    """
    يختبر فعلياً أن CheckConstraint المعرَّف في departments/models.py
    (الدورة 21) يعمل على مستوى قاعدة البيانات، وليس فقط في الفورم.
    """

    def setUp(self):
        user = User.objects.create_user(username="dr_x", password="Pass123!", role=UserRole.DOCTOR)
        self.doctor = Doctor.objects.create(user=user, license_number="LIC-3003")
        self.clinic = Clinic.objects.create(name="عيادة 2")

    def test_end_time_before_start_time_is_rejected_by_database(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WorkSchedule.objects.create(
                    doctor=self.doctor,
                    clinic=self.clinic,
                    weekday=WorkSchedule.Weekday.SUNDAY,
                    start_time=datetime.time(14, 0),
                    end_time=datetime.time(10, 0),  # قبل وقت البداية — يجب أن يُرفض
                )

    def test_valid_schedule_is_accepted(self):
        schedule = WorkSchedule.objects.create(
            doctor=self.doctor,
            clinic=self.clinic,
            weekday=WorkSchedule.Weekday.SUNDAY,
            start_time=datetime.time(9, 0),
            end_time=datetime.time(17, 0),
        )
        self.assertIsNotNone(schedule.pk)


class DepartmentsViewsPermissionTests(TestCase):
    """تحقق من أن إدارة التخصصات محصورة بـADMIN فعلياً (403 لغير المخوَّل)."""

    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(
            username="admin2", password="AdminPass123!", role=UserRole.ADMIN
        )
        self.receptionist = User.objects.create_user(
            username="reception2", password="RecPass123!", role=UserRole.RECEPTIONIST
        )

    def test_admin_can_list_specialties(self):
        self.client.login(username="admin2", password="AdminPass123!")
        response = self.client.get(reverse("departments:specialty_list"))
        self.assertEqual(response.status_code, 200)

    def test_receptionist_forbidden_from_specialty_management(self):
        self.client.login(username="reception2", password="RecPass123!")
        response = self.client.get(reverse("departments:specialty_list"))
        self.assertEqual(response.status_code, 403)


class EmployeeProfileLinkTests(TestCase):
    def test_doctor_form_only_offers_unlinked_doctor_accounts(self):
        available = User.objects.create_user(username="doctor_available", password="Pass123!", role=UserRole.DOCTOR)
        linked = User.objects.create_user(username="doctor_linked", password="Pass123!", role=UserRole.DOCTOR)
        Doctor.objects.create(user=linked, license_number="LIC-LINK-01")
        form = DoctorForm()
        offered_ids = set(form.fields["user"].queryset.values_list("pk", flat=True))
        self.assertIn(available.pk, offered_ids)
        self.assertNotIn(linked.pk, offered_ids)

    def test_nurse_form_only_offers_unlinked_nurse_accounts(self):
        available = User.objects.create_user(username="nurse_available", password="Pass123!", role=UserRole.NURSE)
        linked = User.objects.create_user(username="nurse_linked", password="Pass123!", role=UserRole.NURSE)
        Nurse.objects.create(user=linked)
        form = NurseForm()
        offered_ids = set(form.fields["user"].queryset.values_list("pk", flat=True))
        self.assertIn(available.pk, offered_ids)
        self.assertNotIn(linked.pk, offered_ids)

    def test_non_admin_cannot_manage_nurse_profiles(self):
        receptionist = User.objects.create_user(username="nurseprofile_reception", password="Pass123!", role=UserRole.RECEPTIONIST)
        self.client.force_login(receptionist)
        response = self.client.get(reverse("departments:nurse_list"))
        self.assertEqual(response.status_code, 403)
