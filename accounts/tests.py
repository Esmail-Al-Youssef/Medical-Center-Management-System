"""
اختبارات تطبيق accounts.

تحذير صادق ومهم: هذا الملف **مكتوب فعلياً** (IMPLEMENTED) لكنه
**لم يُشغَّل فعلياً بعد** (ليس TESTED) لعدم توفر Django في بيئة
تنفيذ هذه المحادثة (موثَّق منذ الدورة 1). وفق القاعدة الصريحة في
docs/ARCHITECTURE.md: "إذا كتبت اختباراً ولم تشغّله، فحالته
ليست TESTED". سيشغّله المستخدم فعلياً عبر:

    python manage.py test accounts

ويُتوقع أن تنجح كل الاختبارات أدناه بناءً على مراجعة منطقية دقيقة
للكود الفعلي في models.py وforms.py وviews.py وurls.py، لكن هذا
توقّع مبني على مراجعة، وليس نتيجة تشغيل فعلي.
"""
from django.test import Client, TestCase
from django.urls import reverse

from .models import User, UserRole


class UserModelTests(TestCase):
    def test_create_user_with_role(self):
        """التحقق من إنشاء مستخدم بدور محدَّد وأن الخصائص المساعدة تعمل بشكل صحيح."""
        user = User.objects.create_user(
            username="dr_ahmed",
            password="StrongPass123!",
            role=UserRole.DOCTOR,
            first_name="أحمد",
        )
        self.assertTrue(user.is_doctor)
        self.assertFalse(user.is_receptionist)
        self.assertFalse(user.is_patient_role)
        self.assertIn("أحمد", str(user))

    def test_password_is_hashed_not_plaintext(self):
        """التحقق الصريح من أن كلمة المرور لا تُخزَّن كنص صريح (قاعدة أمان إلزامية)."""
        user = User.objects.create_user(
            username="nurse_sara", password="AnotherPass456!", role=UserRole.NURSE
        )
        self.assertNotEqual(user.password, "AnotherPass456!")
        self.assertTrue(user.check_password("AnotherPass456!"))


class LoginViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username="receptionist1", password="ReceptionPass789!", role=UserRole.RECEPTIONIST
        )

    def test_login_page_loads(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)

    def test_successful_login_redirects(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "receptionist1", "password": "ReceptionPass789!"},
        )
        self.assertEqual(response.status_code, 302)

    def test_failed_login_shows_error_and_does_not_authenticate(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "receptionist1", "password": "WrongPassword"},
        )
        self.assertEqual(response.status_code, 200)  # يبقى في نفس الصفحة، لا إعادة توجيه عند فشل الدخول
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_logout_requires_post(self):
        """تسجيل الخروج عبر GET يجب ألا يُنفَّذ فعلياً (قرار معماري من الدورة 17: POST فقط لمنع CSRF)."""
        self.client.login(username="receptionist1", password="ReceptionPass789!")
        response = self.client.get(reverse("accounts:logout"))
        # GET على LogoutView في Django الحديث يُعيد 405 Method Not Allowed
        self.assertEqual(response.status_code, 405)


class StaffCreateViewPermissionTests(TestCase):
    """
    اختبار صلاحيات حرج: يجب أن يُرفض الوصول لغير ADMIN فعلياً على
    مستوى الخادم (403)، وليس فقط إخفاء الرابط — تطبيق مباشر لقاعدة
    الأمان الإلزامية في docs/ARCHITECTURE.md.
    """

    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(
            username="admin1", password="AdminPass123!", role=UserRole.ADMIN
        )
        self.doctor = User.objects.create_user(
            username="doctor1", password="DoctorPass123!", role=UserRole.DOCTOR
        )

    def test_admin_can_access_staff_create(self):
        self.client.login(username="admin1", password="AdminPass123!")
        response = self.client.get(reverse("accounts:staff_create"))
        self.assertEqual(response.status_code, 200)

    def test_non_admin_is_forbidden(self):
        """هذا الاختبار هو جوهر قاعدة 'لا تعتبر رقم السجل أو الرابط وسيلة حماية':
        الطبيب يعرف الرابط تماماً (لأنه عام في الكود)، لكن يُمنع فعلياً."""
        self.client.login(username="doctor1", password="DoctorPass123!")
        response = self.client.get(reverse("accounts:staff_create"))
        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_redirected_to_login(self):
        response = self.client.get(reverse("accounts:staff_create"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

class StaffListViewPermissionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(
            username="manager_list", password="ManagerPass123!", role=UserRole.ADMIN
        )
        self.doctor = User.objects.create_user(
            username="doctor_list", password="DoctorPass123!", role=UserRole.DOCTOR
        )

    def test_admin_can_view_staff_list(self):
        self.client.login(username="manager_list", password="ManagerPass123!")
        response = self.client.get(reverse("accounts:staff_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "doctor_list")

    def test_non_admin_cannot_view_staff_list(self):
        self.client.login(username="doctor_list", password="DoctorPass123!")
        response = self.client.get(reverse("accounts:staff_list"))
        self.assertEqual(response.status_code, 403)

    def test_staff_list_excludes_patient_accounts(self):
        User.objects.create_user(
            username="patient_private", password="PatientPass123!", role=UserRole.PATIENT
        )
        self.client.login(username="manager_list", password="ManagerPass123!")
        response = self.client.get(reverse("accounts:staff_list"))
        self.assertNotContains(response, "patient_private")
