"""اختبارات هوية المركز والبيانات التجريبية وطباعة الفاتورة."""
import struct
import zlib

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User, UserRole
from billing.models import Invoice, InvoiceItem
from core.models import ClinicProfile
from patients.models import Patient

GOOD = "Str0ng-Pass-9x!"


def tiny_png():
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"\x00\xff\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class BrandingTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("br_admin", password=GOOD, role=UserRole.ADMIN)
        self.rcp = User.objects.create_user("br_rcp", password=GOOD, role=UserRole.RECEPTIONIST)

    def test_only_admin_can_edit(self):
        self.client.force_login(self.rcp)
        self.assertEqual(self.client.get(reverse("dashboard:clinic_settings")).status_code, 403)

    def test_admin_saves_name_and_logo(self):
        self.client.force_login(self.admin)
        with override_settings(MEDIA_ROOT="/tmp/mcms_test_media"):
            response = self.client.post(reverse("dashboard:clinic_settings"), {
                "name": "مركز الأمل", "name_en": "Hope Center", "phone": "0111", "address": "دمشق", "footer_note": "",
                "logo": SimpleUploadedFile("logo.png", tiny_png(), content_type="image/png"),
            })
            self.assertEqual(response.status_code, 302)
            self.assertEqual(ClinicProfile.load().name, "مركز الأمل")
            self.assertEqual(self.client.get(reverse("clinic_logo")).status_code, 200)
        self.assertContains(self.client.get(reverse("dashboard:home")), "مركز الأمل")

    def test_fake_image_rejected(self):
        self.client.force_login(self.admin)
        with override_settings(MEDIA_ROOT="/tmp/mcms_test_media"):
            response = self.client.post(reverse("dashboard:clinic_settings"), {
                "name": "x", "logo": SimpleUploadedFile("evil.png", b"<script>alert(1)</script>", content_type="image/png"),
            })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ClinicProfile.load().logo)

    def test_logo_404_when_missing(self):
        self.assertEqual(self.client.get(reverse("clinic_logo")).status_code, 404)


class InvoicePrintTests(TestCase):
    def test_print_for_accountant_only(self):
        acc = User.objects.create_user("pr_acc", password=GOOD, role=UserRole.ACCOUNTANT)
        rcp = User.objects.create_user("pr_rcp", password=GOOD, role=UserRole.RECEPTIONIST)
        patient = Patient.objects.create(full_name="مريض", birth_date="1990-01-01", gender="MALE", phone="1")
        invoice = Invoice.objects.create(patient=patient, created_by=acc)
        InvoiceItem.objects.create(invoice=invoice, description="كشفية", quantity=2, unit_price=50)
        self.client.force_login(acc)
        response = self.client.get(reverse("billing:invoice_print", args=[invoice.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "100")
        self.client.force_login(rcp)
        self.assertEqual(self.client.get(reverse("billing:invoice_print", args=[invoice.pk])).status_code, 403)


class SeedDemoTests(TestCase):
    @override_settings(DEBUG=True)
    def test_seed_is_idempotent_and_populates(self):
        call_command("seed_demo")
        count = Patient.objects.count()
        self.assertGreaterEqual(count, 28)
        call_command("seed_demo")
        self.assertEqual(Patient.objects.count(), count)
        portal = User.objects.get(username="demo_patient")
        self.assertEqual(portal.patient_profile.user_id, portal.pk)

    @override_settings(DEBUG=False)
    def test_refuses_without_force(self):
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command("seed_demo")
