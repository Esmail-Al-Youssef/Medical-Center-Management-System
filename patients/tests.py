"""
اختبارات تطبيق patients.

تحذير صادق معتاد: مكتوب فعلياً، غير مُشغَّل هنا. يُشغَّل عبر:
    python manage.py test patients
"""
from core.test_utils import make_hospital
import datetime

from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings, tag
from django.urls import reverse

from accounts.models import User, UserRole
from medical_records.models import AuditLog

from .models import Patient


class PatientMedicalNumberTests(TestCase):
    """يتحقق من التوليد التلقائي والفريد لـmedical_number (الدورة 28)."""

    def test_medical_number_is_generated_automatically(self):
        patient = Patient.objects.create(
            full_name="سالم أحمد",
            birth_date=datetime.date(1990, 1, 1),
            gender=Patient.Gender.MALE,
            phone="0500000001",
        )
        self.assertTrue(patient.medical_number)
        self.assertTrue(patient.medical_number.startswith("MC-"))
        self.assertIn(str(patient.created_at.year), patient.medical_number)

    def test_medical_number_is_unique_even_with_same_name(self):
        """مريضان بنفس الاسم يجب أن يحصلا على رقمين طبيين مختلفين فعلياً."""
        p1 = Patient.objects.create(
            full_name="محمد علي",
            birth_date=datetime.date(1985, 5, 5),
            gender=Patient.Gender.MALE,
            phone="0500000002",
        )
        p2 = Patient.objects.create(
            full_name="محمد علي",
            birth_date=datetime.date(1985, 5, 5),
            gender=Patient.Gender.MALE,
            phone="0500000003",
        )
        self.assertNotEqual(p1.medical_number, p2.medical_number)

    def test_manual_duplicate_medical_number_is_rejected(self):
        """التحقق من unique=True فعلياً على مستوى قاعدة البيانات، حتى لو حاول أحد تمرير قيمة يدوياً."""
        Patient.objects.create(
            full_name="A",
            birth_date=datetime.date(2000, 1, 1),
            gender=Patient.Gender.FEMALE,
            phone="1",
            medical_number="MC-9999-999999",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Patient.objects.create(
                    full_name="B",
                    birth_date=datetime.date(2000, 1, 1),
                    gender=Patient.Gender.FEMALE,
                    phone="2",
                    medical_number="MC-9999-999999",
                )


class PatientDuplicateDetectionTests(TestCase):
    """يختبر find_possible_duplicates() (الدورة 28) مباشرة."""

    def test_finds_patient_with_same_name_and_birth_date(self):
        existing = Patient.objects.create(
            full_name="نورة سعيد",
            birth_date=datetime.date(1995, 3, 3),
            gender=Patient.Gender.FEMALE,
            phone="0511111111",
        )
        matches = Patient.find_possible_duplicates("نورة سعيد", datetime.date(1995, 3, 3))
        self.assertIn(existing, matches)

    def test_does_not_find_patient_with_different_birth_date(self):
        Patient.objects.create(
            full_name="خالد يوسف",
            birth_date=datetime.date(1980, 7, 7),
            gender=Patient.Gender.MALE,
            phone="0522222222",
        )
        matches = Patient.find_possible_duplicates("خالد يوسف", datetime.date(1999, 1, 1))
        self.assertEqual(matches.count(), 0)


class PatientViewsPermissionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.receptionist = User.objects.create_user(
            username="rec1", password="Pass123!", role=UserRole.RECEPTIONIST
        )
        self.doctor = User.objects.create_user(
            username="doc1", password="Pass123!", role=UserRole.DOCTOR
        )
        self.patient = Patient.objects.create(
            full_name="مريض اختبار",
            birth_date=datetime.date(1970, 1, 1),
            gender=Patient.Gender.MALE,
            phone="0533333333",
        )

    def test_receptionist_can_access_patient_list(self):
        self.client.login(username="rec1", password="Pass123!")
        response = self.client.get(reverse("patients:patient_list"))
        self.assertEqual(response.status_code, 200)

    def test_doctor_forbidden_from_patient_list(self):
        """
        قرار معماري من patients/views.py (الدورة 31): PatientListView
        محصور بـADMIN/RECEPTIONIST فقط عبر PatientStaffMixin؛ الطبيب
        يُمنع من هذه الشاشة تحديداً (رغم قدرته على الوصول لملف مريض
        فردي عبر PatientDetailView المفتوح لأدوار أوسع).
        """
        self.client.login(username="doc1", password="Pass123!")
        response = self.client.get(reverse("patients:patient_list"))
        self.assertEqual(response.status_code, 403)

    def test_doctor_without_profile_cannot_view_unassigned_patient(self):
        """لا يُسمح للطبيب بلا ملف وظيفي بتجاوز نطاق المرضى عبر رابط مباشر."""
        self.client.login(username="doc1", password="Pass123!")
        response = self.client.get(reverse("patients:patient_detail", kwargs={"pk": self.patient.pk}))
        self.assertEqual(response.status_code, 404)

    def test_accountant_is_forbidden_from_patient_demographics(self):
        accountant = User.objects.create_user(username="acc1", password="Pass123!", role=UserRole.ACCOUNTANT)
        self.client.force_login(accountant)
        response = self.client.get(reverse("patients:patient_detail", kwargs={"pk": self.patient.pk}))
        self.assertEqual(response.status_code, 403)

    def test_patient_detail_access_is_audited_without_patient_data_payload(self):
        self.client.login(username="rec1", password="Pass123!")
        response = self.client.get(reverse("patients:patient_detail", kwargs={"pk": self.patient.pk}))
        self.assertEqual(response.status_code, 200)
        audit = AuditLog.objects.get(
            model_name="Patient", object_id=str(self.patient.pk), action=AuditLog.Action.VIEW
        )
        self.assertEqual(audit.performed_by, self.receptionist)
        self.assertEqual(audit.details, "عرض الملف الأساسي للمريض")


class TimelineTests(TestCase):
    def setUp(self):
        from accounts.models import User, UserRole
        self.patient = Patient.objects.create(full_name="خط زمني", birth_date="1990-01-01", gender="MALE", phone="1")
        self.admin = User.objects.create_user("tl_admin", password="Str0ng-Pass-9x!", role=UserRole.ADMIN)
        self.rcp = User.objects.create_user("tl_rcp", password="Str0ng-Pass-9x!", role=UserRole.RECEPTIONIST)
        self.acc = User.objects.create_user("tl_acc", password="Str0ng-Pass-9x!", role=UserRole.ACCOUNTANT)

    def test_roles(self):
        from django.urls import reverse
        url = reverse("patients:patient_timeline", args=[self.patient.pk])
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.rcp)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.acc)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_reception_sees_no_clinical_events(self):
        from django.urls import reverse
        from accounts.models import User, UserRole
        from laboratory.models import LabOrder
        LabOrder.objects.create(patient=self.patient, created_by=self.admin)
        self.client.force_login(self.rcp)
        events = self.client.get(reverse("patients:patient_timeline", args=[self.patient.pk])).context["events"]
        self.assertNotIn("lab", {e["kind"] for e in events})
        self.client.force_login(self.admin)
        events = self.client.get(reverse("patients:patient_timeline", args=[self.patient.pk])).context["events"]
        self.assertIn("lab", {e["kind"] for e in events})


@tag("strict")
@override_settings(MCMS_LEGACY_COMPAT=False)
class PatientOwnershipTests(TestCase):
    def setUp(self):
        from core.models import Branch, Hospital

        self.h1 = make_hospital()[0]
        self.h2 = Hospital.objects.create(name="مستشفى آخر")
        self.b1 = Branch.objects.filter(hospital=self.h1, is_main=True).first()
        self.b2 = Branch.objects.create(name="فرع ٢", hospital=self.h2, is_main=True)

    def _p(self, **kw):
        base = dict(full_name="مريض ملكية", birth_date=datetime.date(1990, 1, 1), gender=Patient.Gender.MALE, phone="0500000999")
        base.update(kw)
        return Patient(**base)

    def test_patient_without_hospital_is_refused(self):
        from core.branches import NoHospitalContext

        # بلا مستشفى ولا سياق: يُرفض الحفظ (إما بلا سياق مستشفى أو بخطأ تحقق) ولا يُخمَّن مستشفى.
        with self.assertRaises((ValidationError, NoHospitalContext)), transaction.atomic():
            self._p().save()
        self.assertFalse(Patient.objects.filter(phone="0500000999").exists())

    def test_branch_must_match_hospital(self):
        with self.assertRaises(ValidationError):
            self._p(hospital=self.h1, branch=self.b2).save()

    def test_known_branches_cannot_cross_hospitals_forward_and_reverse(self):
        p = self._p(hospital=self.h1, branch=self.b1)
        p.save()
        with self.assertRaises(ValidationError), transaction.atomic():
            p.known_branches.add(self.b2)
        with self.assertRaises(ValidationError), transaction.atomic():
            self.b2.known_patients.add(p)
        self.assertEqual(p.known_branches.count(), 0)

    def test_bulk_create_without_hospital_hits_db_constraint(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Patient.objects.bulk_create([self._p(medical_number="MC-BULK-1")])
