"""اختبارات التنبيهات السريرية للوصفات."""
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from accounts.models import User, UserRole
from medical_records.models import AuditLog
from patients.models import Patient
from pharmacy.models import DrugInteraction, Medication, Prescription
from pharmacy.safety import check_prescription
from pharmacy.services import create_prescription

GOOD = "Str0ng-Pass-9x!"


def med(code, name, generic=""):
    return Medication.objects.create(code=code, name=name, generic_name=generic)


class SafetyEngineTests(TestCase):
    def setUp(self):
        self.patient = Patient.objects.create(full_name="مريض", birth_date="1980-01-01", gender="MALE", phone="1")
        self.doctor = User.objects.create_user("sf_doc", password=GOOD, role=UserRole.ADMIN)
        call_command("load_interactions")

    def test_direct_allergy(self):
        self.patient.allergies = "بنسلين، Aspirin"
        amox = med("A1", "Amoxil", "amoxicillin")
        aspirin = med("A2", "Aspirin Cardio", "aspirin")
        kinds = {a.kind for a in check_prescription(self.patient, [amox, aspirin])}
        self.assertEqual(kinds, {"ALLERGY"})
        self.assertEqual(len([a for a in check_prescription(self.patient, [amox, aspirin]) if a.kind == "ALLERGY"]), 2)

    def test_no_allergy_no_alert(self):
        self.patient.allergies = ""
        self.assertEqual(check_prescription(self.patient, [med("B1", "Panadol", "paracetamol")]), [])

    def test_interaction_within_new_prescription(self):
        alerts = check_prescription(self.patient, [med("C1", "Coumadin", "warfarin"), med("C2", "Brufen", "ibuprofen")])
        self.assertEqual([a.kind for a in alerts], ["INTERACTION"])
        self.assertEqual(alerts[0].severity, "MAJOR")

    def test_interaction_with_open_prescription_and_duplicate(self):
        warfarin = med("D1", "Coumadin", "warfarin")
        create_prescription(patient=self.patient, prescribed_by=self.doctor, items=[
            {"medication_id": warfarin.pk, "dose": "5mg", "frequency": "daily", "duration": "7d", "quantity_prescribed": 7}])
        alerts = check_prescription(self.patient, [med("D2", "Aspirin Protect", "aspirin"), warfarin])
        kinds = sorted(a.kind for a in alerts)
        self.assertEqual(kinds, ["DUPLICATE", "INTERACTION"])

    def test_load_interactions_idempotent_and_normalized(self):
        count = DrugInteraction.objects.count()
        call_command("load_interactions")
        self.assertEqual(DrugInteraction.objects.count(), count)
        rule = DrugInteraction.objects.get(drug_a="aspirin", drug_b="warfarin")
        self.assertEqual(rule.severity, "MAJOR")


class PrescriptionAlertFlowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("sf_admin", password=GOOD, role=UserRole.ADMIN)
        self.patient = Patient.objects.create(full_name="حساس", birth_date="1980-01-01", gender="MALE", phone="1", allergies="penicillin")
        self.drug = med("E1", "Amoxil", "amoxicillin")
        self.client.force_login(self.admin)

    def _post(self, ack=False):
        data = {
            "patient": self.patient.pk, "visit": "", "notes": "",
            "items-TOTAL_FORMS": "1", "items-INITIAL_FORMS": "0", "items-MIN_NUM_FORMS": "1", "items-MAX_NUM_FORMS": "20",
            "items-0-medication": self.drug.pk, "items-0-dose": "500mg", "items-0-frequency": "x3", "items-0-duration": "5d",
            "items-0-quantity_prescribed": "15",
        }
        if ack:
            data["ack_alerts"] = "1"
        return self.client.post(reverse("pharmacy:prescription_create"), data)

    def test_blocked_until_acknowledged(self):
        response = self._post()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["alerts"])
        self.assertEqual(Prescription.objects.count(), 0)

    def test_override_creates_and_audits(self):
        response = self._post(ack=True)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Prescription.objects.count(), 1)
        self.assertTrue(AuditLog.objects.filter(details__startswith="تجاوز تنبيهات سريرية").exists())
