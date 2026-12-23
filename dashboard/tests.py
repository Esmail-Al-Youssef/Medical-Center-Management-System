"""اختبارات لوحة الطبيب وصلاحيات نطاق بياناتها."""
from django.test import TestCase
from django.urls import reverse

from accounts.models import User, UserRole
from departments.models import Doctor


class DoctorDashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="doctor_dashboard",
            password="StrongPass123!",
            role=UserRole.DOCTOR,
            first_name="طبيب",
            last_name="اختبار",
        )
        Doctor.objects.create(user=self.user, license_number="DASH-LIC-001")

    def test_doctor_gets_dedicated_dashboard(self):
        self.client.login(username="doctor_dashboard", password="StrongPass123!")
        response = self.client.get(reverse("dashboard:home"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/doctor_home.html")
        self.assertEqual(response.context["dashboard_title"], "لوحة الطبيب")
        self.assertEqual(response.context["todays_appointments"], 0)
        self.assertQuerySetEqual(response.context["upcoming_appointments"], [])

    def test_doctor_without_professional_profile_sees_setup_warning(self):
        user = User.objects.create_user(
            username="doctor_without_profile",
            password="StrongPass123!",
            role=UserRole.DOCTOR,
        )
        self.client.force_login(user)
        response = self.client.get(reverse("dashboard:home"))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["doctor_profile_missing"])


class NurseDashboardTests(TestCase):
    def test_nurse_gets_dedicated_dashboard(self):
        nurse = User.objects.create_user(username="nurse_dashboard", password="StrongPass123!", role=UserRole.NURSE)
        self.client.force_login(nurse)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/nurse_home.html")
        self.assertTrue(response.context["nurse_profile_missing"])
