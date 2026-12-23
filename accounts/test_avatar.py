"""اختبارات الصورة الشخصية: رفع/إزالة، التحقق من النوع والحجم، والعرض للمسجَّلين فقط."""
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import User, UserRole

# PNG 1x1 صالح.
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82")

TMP_MEDIA = tempfile.mkdtemp(prefix="mcms_media_")


@override_settings(MEDIA_ROOT=TMP_MEDIA)
class AvatarTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        self.user = User.objects.create_user("avatar_doc", password="Str0ng-Pass-9x!", role=UserRole.DOCTOR)
        self.patient = User.objects.create_user("avatar_pat", password="Str0ng-Pass-9x!", role=UserRole.PATIENT)
        self.client.force_login(self.user)
        self.url = reverse("accounts:profile")

    def _upload(self, name="me.png", content=PNG, **extra):
        return self.client.post(self.url, {"avatar": SimpleUploadedFile(name, content, content_type="image/png"), **extra})

    def test_anonymous_redirected(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertEqual(self.client.get(reverse("accounts:avatar", args=[self.user.pk])).status_code, 302)

    def test_profile_page_renders(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_upload_ok_and_served(self):
        response = self._upload()
        self.assertRedirects(response, self.url)
        self.user.refresh_from_db()
        self.assertTrue(self.user.avatar.name.startswith("avatars/u"))
        served = self.client.get(reverse("accounts:avatar", args=[self.user.pk]))
        self.assertEqual(served.status_code, 200)
        self.assertEqual(served["Content-Type"], "image/png")
        self.assertEqual(served["X-Content-Type-Options"], "nosniff")

    def test_bad_extension_rejected(self):
        response = self._upload(name="evil.svg", content=b"<svg/>")
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)

    def test_fake_png_rejected(self):
        self._upload(name="fake.png", content=b"not really an image at all")
        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)

    def test_too_large_rejected(self):
        self._upload(content=PNG + b"\x00" * (2 * 1024 * 1024))
        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)

    def test_remove(self):
        self._upload()
        self.user.refresh_from_db()
        self.assertTrue(self.user.avatar)
        response = self.client.post(self.url, {"remove": "on"})
        self.assertRedirects(response, self.url)
        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)

    def test_empty_submit_is_an_error(self):
        self.assertEqual(self.client.post(self.url, {}).status_code, 200)

    def test_patient_cannot_see_staff_avatar_but_sees_own(self):
        self._upload()
        self.client.force_login(self.patient)
        self.assertEqual(self.client.get(reverse("accounts:avatar", args=[self.user.pk])).status_code, 404)
        self._upload()
        self.assertEqual(self.client.get(reverse("accounts:avatar", args=[self.patient.pk])).status_code, 200)

    def test_missing_avatar_is_404(self):
        self.assertEqual(self.client.get(reverse("accounts:avatar", args=[self.user.pk])).status_code, 404)
