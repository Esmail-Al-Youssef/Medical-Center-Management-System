import datetime
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from patients.models import Patient
from .models import RadiologyOrder
from .services import create_radiology_order, transition_radiology_order

User = get_user_model()

class RadiologyWorkflowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="rad_admin", password="test-password-123", role="ADMIN")
        self.tech = User.objects.create_user(username="rad_tech", password="test-password-123", role="RADIOLOGY_TECHNICIAN")
        self.other_tech = User.objects.create_user(username="rad_tech_other", password="test-password-123", role="RADIOLOGY_TECHNICIAN")
        self.doctor = User.objects.create_user(username="rad_doctor", password="test-password-123", role="DOCTOR")
        self.patient = Patient.objects.create(full_name="مريض اختبار الأشعة", birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0900000000")

    def test_order_requires_report_before_completion(self):
        order = create_radiology_order(patient=self.patient, visit=None, modality=RadiologyOrder.Modality.XRAY, body_site="الصدر", clinical_indication="سعال", requested_by=self.admin)
        transition_radiology_order(order_id=order.pk, target_status=RadiologyOrder.Status.IN_PROGRESS, actor=self.tech)
        with self.assertRaises(ValidationError):
            transition_radiology_order(order_id=order.pk, target_status=RadiologyOrder.Status.COMPLETED, actor=self.tech, report=" ")
        completed = transition_radiology_order(order_id=order.pk, target_status=RadiologyOrder.Status.COMPLETED, actor=self.tech, report="لا توجد ملاحظات اختبارية")
        self.assertEqual(completed.status, RadiologyOrder.Status.COMPLETED)

    def test_doctor_cannot_approve_radiology_report(self):
        order = create_radiology_order(patient=self.patient, visit=None, modality=RadiologyOrder.Modality.XRAY, body_site="الصدر", clinical_indication="استطباب اختبار", requested_by=self.admin)
        transition_radiology_order(order_id=order.pk, target_status=RadiologyOrder.Status.IN_PROGRESS, actor=self.tech)
        with self.assertRaises(ValidationError):
            transition_radiology_order(order_id=order.pk, target_status=RadiologyOrder.Status.COMPLETED, actor=self.doctor, report="تقرير غير مصرح")
        order.refresh_from_db()
        self.assertEqual(order.status, RadiologyOrder.Status.IN_PROGRESS)
        self.assertEqual(order.report, "")

    def test_unassigned_technician_cannot_approve_another_technicians_order(self):
        order = create_radiology_order(patient=self.patient, visit=None, modality=RadiologyOrder.Modality.CT, body_site="الرأس", clinical_indication="استطباب اختبار", requested_by=self.admin)
        transition_radiology_order(order_id=order.pk, target_status=RadiologyOrder.Status.IN_PROGRESS, actor=self.tech)
        with self.assertRaises(ValidationError):
            transition_radiology_order(order_id=order.pk, target_status=RadiologyOrder.Status.COMPLETED, actor=self.other_tech, report="تقرير غير مصرح")
        order.refresh_from_db()
        self.assertEqual(order.status, RadiologyOrder.Status.IN_PROGRESS)

    def test_technician_cannot_cancel_order(self):
        order = create_radiology_order(patient=self.patient, visit=None, modality=RadiologyOrder.Modality.CT, body_site="الرأس", clinical_indication="استطباب اختبار", requested_by=self.admin)
        with self.assertRaises(ValidationError):
            transition_radiology_order(order_id=order.pk, target_status=RadiologyOrder.Status.CANCELLED, actor=self.tech)


class RadiologyFileAccessTests(TestCase):
    """Private medical files must never be downloadable outside order scope."""

    def setUp(self):
        self.admin = User.objects.create_user(username="file_admin", password="test-password-123", role="ADMIN")
        self.tech = User.objects.create_user(username="file_tech", password="test-password-123", role="RADIOLOGY_TECHNICIAN")
        self.doctor = User.objects.create_user(username="file_doctor", password="test-password-123", role="DOCTOR")
        self.patient = Patient.objects.create(full_name="مريض مرفقات اختبار", birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0900000001")

    def _order_with_file(self):
        order = create_radiology_order(
            patient=self.patient, visit=None, modality=RadiologyOrder.Modality.XRAY,
            body_site="الصدر", clinical_indication="مرفق اختبار", requested_by=self.admin,
        )
        order.status = RadiologyOrder.Status.IN_PROGRESS
        order.assigned_to = self.tech
        order.save(update_fields=["status", "assigned_to", "updated_at"])
        order.image_file.save(
            "radiology-test.pdf",
            SimpleUploadedFile("radiology-test.pdf", b"test-pdf-content", content_type="application/pdf"),
            save=True,
        )
        return order

    def test_radiology_technician_can_download_order_attachment(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            order = self._order_with_file()
            self.client.force_login(self.tech)
            response = self.client.get(f"/radiology/{order.pk}/file/")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "application/octet-stream")
            self.assertIn("attachment", response["Content-Disposition"])
            self.assertEqual(response["Cache-Control"], "private, no-store, max-age=0")
            self.assertEqual(b"".join(response.streaming_content), b"test-pdf-content")

    def test_unassigned_technician_cannot_download_attachment(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            order = self._order_with_file()
            self.client.force_login(User.objects.create_user(
                username="unassigned_tech", password="test-password-123",
                role="RADIOLOGY_TECHNICIAN",
            ))
            response = self.client.get(f"/radiology/{order.pk}/file/")
            self.assertEqual(response.status_code, 404)

    def test_doctor_cannot_download_unrelated_order_attachment(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            order = self._order_with_file()
            self.client.force_login(self.doctor)
            response = self.client.get(f"/radiology/{order.pk}/file/")
            self.assertEqual(response.status_code, 404)

    def test_anonymous_user_cannot_download_attachment(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            order = self._order_with_file()
            response = self.client.get(f"/radiology/{order.pk}/file/")
            self.assertEqual(response.status_code, 302)

    def test_missing_attachment_returns_404(self):
        order = create_radiology_order(
            patient=self.patient, visit=None, modality=RadiologyOrder.Modality.XRAY,
            body_site="الصدر", clinical_indication="بدون مرفق", requested_by=self.admin,
        )
        self.client.force_login(self.tech)
        response = self.client.get(f"/radiology/{order.pk}/file/")
        self.assertEqual(response.status_code, 404)

    def test_public_media_path_is_not_served_by_django(self):
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            order = self._order_with_file()
            response = self.client.get(f"/media/{order.image_file.name}")
            self.assertEqual(response.status_code, 404)


class RadiologyFileContentValidatorTests(TestCase):
    def test_accepts_supported_signatures_and_resets_stream(self):
        from .validators import validate_radiology_file_content

        samples = [
            ("image.jpg", b"\xff\xd8\xff" + b"payload"),
            ("image.png", b"\x89PNG\r\n\x1a\n" + b"payload"),
            ("report.pdf", b"%PDF-1.7\n" + b"payload"),
            ("scan.dcm", b"\x00" * 128 + b"DICM" + b"payload"),
        ]
        for filename, content in samples:
            with self.subTest(filename=filename):
                upload = SimpleUploadedFile(filename, content)
                validate_radiology_file_content(upload)
                self.assertEqual(upload.tell(), 0)

    def test_rejects_executable_renamed_as_pdf(self):
        from .validators import validate_radiology_file_content

        upload = SimpleUploadedFile("report.pdf", b"MZ" + b"\x00" * 128)
        with self.assertRaises(ValidationError):
            validate_radiology_file_content(upload)

    def test_rejects_extension_content_mismatch(self):
        from .validators import validate_radiology_file_content

        upload = SimpleUploadedFile("scan.dcm", b"%PDF-1.7")
        with self.assertRaises(ValidationError):
            validate_radiology_file_content(upload)


class RadiologyAttachmentUploadTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username="upload_admin", password="test-password-123", role="ADMIN")
        self.tech = User.objects.create_user(username="upload_tech", password="test-password-123", role="RADIOLOGY_TECHNICIAN")
        self.other_tech = User.objects.create_user(username="upload_other_tech", password="test-password-123", role="RADIOLOGY_TECHNICIAN")
        self.patient = Patient.objects.create(full_name="مريض رفع الأشعة", birth_date=datetime.date(1990, 1, 1), gender="MALE", phone="0900000002")
        self.order = create_radiology_order(
            patient=self.patient, visit=None, modality=RadiologyOrder.Modality.XRAY,
            body_site="الصدر", clinical_indication="اختبار رفع", requested_by=self.admin,
        )
        self.order.status = RadiologyOrder.Status.IN_PROGRESS
        self.order.assigned_to = self.tech
        self.order.save(update_fields=["status", "assigned_to", "updated_at"])

    @override_settings(RADIOLOGY_CLAMAV_HOST="clamav-test", RADIOLOGY_CLAMAV_PORT=3310)
    def test_assigned_technician_can_upload_after_validation_and_scan(self):
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        with tempfile.TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            self.client.force_login(self.tech)
            upload = SimpleUploadedFile("result.pdf", b"%PDF-1.7\nmedical test", content_type="application/pdf")
            with patch("radiology.services.scan_radiology_file_for_malware", return_value=True):
                response = self.client.post(
                    f"/radiology/{self.order.pk}/upload/",
                    {"attachment": upload},
                )
            self.assertEqual(response.status_code, 302)
            self.order.refresh_from_db()
            self.assertTrue(self.order.image_file.name.endswith(".pdf"))

    def test_unassigned_technician_cannot_upload(self):
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.other_tech)
        upload = SimpleUploadedFile("result.pdf", b"%PDF-1.7\nmedical test", content_type="application/pdf")
        with patch("radiology.services.scan_radiology_file_for_malware", return_value=True):
            response = self.client.post(f"/radiology/{self.order.pk}/upload/", {"attachment": upload})
        self.assertEqual(response.status_code, 302)
        self.order.refresh_from_db()
        self.assertFalse(self.order.image_file)

    def test_upload_fails_closed_when_malware_scan_fails(self):
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.core.exceptions import ValidationError
        from radiology.services import upload_radiology_attachment
        upload = SimpleUploadedFile("result.pdf", b"%PDF-1.7\nmedical test")
        with patch("radiology.services.scan_radiology_file_for_malware", side_effect=ValidationError("scanner unavailable")):
            with self.assertRaises(ValidationError):
                upload_radiology_attachment(order_id=self.order.pk, uploaded_file=upload, actor=self.tech)
        self.order.refresh_from_db()
        self.assertFalse(self.order.image_file)


class RadiologyMalwareScannerProtocolTests(TestCase):
    def test_clamav_instream_protocol_accepts_clean_file(self):
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        from radiology.security import scan_radiology_file_for_malware

        class FakeConnection:
            def __init__(self):
                self.sent = []
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def settimeout(self, value):
                self.timeout = value
            def sendall(self, data):
                self.sent.append(data)
            def recv(self, size):
                return b"stream: OK\0"

        connection = FakeConnection()
        upload = SimpleUploadedFile("clean.pdf", b"%PDF-1.7\ncontent")
        with override_settings(RADIOLOGY_CLAMAV_HOST="clamav", RADIOLOGY_CLAMAV_PORT=3310):
            with patch("radiology.security.socket.create_connection", return_value=connection):
                self.assertTrue(scan_radiology_file_for_malware(upload))
        self.assertEqual(connection.sent[0], b"zINSTREAM\0")
        self.assertEqual(connection.sent[-1], b"\x00\x00\x00\x00")
        self.assertEqual(upload.tell(), 0)

    def test_clamav_instream_protocol_reads_fragmented_tcp_response(self):
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        from radiology.security import scan_radiology_file_for_malware

        class FragmentedConnection:
            def __init__(self):
                self.parts = [b"stream:", b" OK", b"\x00"]
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def settimeout(self, value):
                pass
            def sendall(self, data):
                pass
            def recv(self, size):
                return self.parts.pop(0) if self.parts else b""

        with override_settings(RADIOLOGY_CLAMAV_HOST="clamav", RADIOLOGY_CLAMAV_PORT=3310):
            with patch("radiology.security.socket.create_connection", return_value=FragmentedConnection()):
                self.assertTrue(scan_radiology_file_for_malware(
                    SimpleUploadedFile("fragmented.pdf", b"%PDF-1.7")
                ))

    def test_clamav_instream_protocol_rejects_unterminated_response(self):
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.core.exceptions import ValidationError
        from radiology.security import scan_radiology_file_for_malware

        class TruncatedConnection:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def settimeout(self, value):
                pass
            def sendall(self, data):
                pass
            def recv(self, size):
                return b"stream: OK"  # EOF without clamd's NUL terminator

        with override_settings(RADIOLOGY_CLAMAV_HOST="clamav", RADIOLOGY_CLAMAV_PORT=3310):
            with patch("radiology.security.socket.create_connection", return_value=TruncatedConnection()):
                with self.assertRaises(ValidationError):
                    scan_radiology_file_for_malware(
                        SimpleUploadedFile("truncated.pdf", b"%PDF-1.7")
                    )

    def test_clamav_instream_protocol_rejects_infected_file(self):
        from unittest.mock import patch
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.core.exceptions import ValidationError
        from radiology.security import scan_radiology_file_for_malware

        class FakeConnection:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def settimeout(self, value):
                pass
            def sendall(self, data):
                pass
            def recv(self, size):
                return b"stream: Eicar-Test-Signature FOUND\0"

        with override_settings(RADIOLOGY_CLAMAV_HOST="clamav", RADIOLOGY_CLAMAV_PORT=3310):
            with patch("radiology.security.socket.create_connection", return_value=FakeConnection()):
                with self.assertRaises(ValidationError):
                    scan_radiology_file_for_malware(SimpleUploadedFile("infected.pdf", b"%PDF-1.7"))

    def test_missing_clamav_configuration_fails_closed(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.core.exceptions import ValidationError
        from radiology.security import scan_radiology_file_for_malware

        with override_settings(RADIOLOGY_CLAMAV_HOST=""):
            with self.assertRaises(ValidationError):
                scan_radiology_file_for_malware(SimpleUploadedFile("clean.pdf", b"%PDF-1.7"))
