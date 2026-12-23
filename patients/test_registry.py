from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts.models import User, UserRole
from departments.models import Doctor
from medical_records.models import AuditLog
from patients import views as patient_views
from patients.forms import PatientForm, normalize_national_id
from patients.models import Patient


def make_patient(**kw):
    data = dict(full_name="سامر أحمد خالد", mother_name="ليلى", birth_date="2018-05-04", gender="MALE", phone="0999000001")
    data.update(kw)
    return Patient.objects.create(**data)


def form_data(**kw):
    data = {"full_name": "مريض جديد", "birth_date": "1990-01-01", "gender": "MALE", "phone": "0999111222"}
    data.update(kw)
    return data


class NationalIdTests(TestCase):
    def test_arabic_digits_normalized(self):
        self.assertEqual(normalize_national_id("٠١٢٣ ٤٥٦٧-٨٩٠١"), "012345678901")

    def test_duplicate_rejected(self):
        make_patient(national_id="12345678901")
        form = PatientForm(data=form_data(national_id="12345678901"))
        self.assertFalse(form.is_valid())
        self.assertIn("national_id", form.errors)

    def test_arabic_digit_duplicate_rejected(self):
        make_patient(national_id="12345678901")
        form = PatientForm(data=form_data(national_id="١٢٣٤٥٦٧٨٩٠١"))
        self.assertFalse(form.is_valid())

    def test_bad_format_rejected(self):
        self.assertFalse(PatientForm(data=form_data(national_id="12ab")).is_valid())

    def test_blank_allowed_many_times(self):
        for i in range(3):
            form = PatientForm(data=form_data(full_name=f"طفل {i}", birth_date=f"201{i}-01-01"))
            self.assertTrue(form.is_valid(), form.errors)
            form.save()
        self.assertEqual(Patient.objects.filter(national_id__isnull=True).count(), 3)

    def test_edit_own_id_ok(self):
        patient = make_patient(national_id="12345678901")
        form = PatientForm(data=form_data(national_id="12345678901"), instance=patient)
        self.assertTrue(form.is_valid(), form.errors)

    def test_child_duplicate_warning_uses_mother(self):
        make_patient()
        form = PatientForm(data=form_data(full_name="سامر أحمد خالد", mother_name="ليلى", birth_date="2019-01-01"))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.get_possible_duplicates().exists())


class DoctorLookupTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("lk_doc", password="Str0ng-Pass-9x!", role=UserRole.DOCTOR)
        Doctor.objects.create(user=self.user, license_number="LIC-LK1")
        self.patient = make_patient(national_id="99887766554")
        self.client.force_login(self.user)

    def detail(self):
        return self.client.get(reverse("patients:patient_detail", args=[self.patient.pk])).status_code

    def test_no_access_without_lookup(self):
        self.assertEqual(self.detail(), 404)

    def test_lookup_by_national_id_grants_access_and_audits(self):
        response = self.client.get(reverse("patients:patient_lookup"), {"q": "99887766554"})
        self.assertEqual(response.context["result"], self.patient)
        self.assertEqual(self.detail(), 200)
        self.assertTrue(AuditLog.objects.filter(performed_by=self.user, model_name="Patient", object_id=str(self.patient.pk)).exists())

    def test_lookup_by_medical_number(self):
        response = self.client.get(reverse("patients:patient_lookup"), {"q": self.patient.medical_number})
        self.assertEqual(response.context["result"], self.patient)

    def test_name_needs_mother_and_birth(self):
        url = reverse("patients:patient_lookup")
        self.assertIsNone(self.client.get(url, {"q": "سامر أحمد خالد"}).context["result"])
        self.assertIsNone(self.client.get(url, {"q": "سامر أحمد خالد", "mother": "ليلى"}).context["result"])
        self.assertIsNone(self.client.get(url, {"q": "سامر", "mother": "ليلى", "birth": "2018-05-04"}).context["result"])
        full = self.client.get(url, {"q": "سامر أحمد خالد", "mother": "ليلى", "birth": "2018-05-04"})
        self.assertEqual(full.context["result"], self.patient)

    def test_no_partial_match(self):
        self.assertIsNone(self.client.get(reverse("patients:patient_lookup"), {"q": "9988776"}).context["result"])

    def test_doctor_has_no_patient_list(self):
        self.assertEqual(self.client.get(reverse("patients:patient_list")).status_code, 403)

    def test_rate_limit(self):
        old = patient_views.LOOKUP_LIMIT
        patient_views.LOOKUP_LIMIT = 3
        try:
            url = reverse("patients:patient_lookup")
            for _ in range(3):
                self.client.get(url, {"q": "00000000000"})
            self.assertTrue(self.client.get(url, {"q": "00000000000"}).context["throttled"])
        finally:
            patient_views.LOOKUP_LIMIT = old

    def test_other_roles_forbidden(self):
        nurse = User.objects.create_user("lk_nurse", password="Str0ng-Pass-9x!", role=UserRole.NURSE)
        self.client.force_login(nurse)
        self.assertEqual(self.client.get(reverse("patients:patient_lookup")).status_code, 403)
