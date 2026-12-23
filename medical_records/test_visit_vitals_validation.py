from django.test import TestCase

from medical_records.forms import VisitForm


class VisitVitalsValidationTests(TestCase):
    def _errors(self, **values):
        data = {"chief_complaint": "x"}
        data.update(values)
        form = VisitForm(data=data)
        form.is_valid()
        return " ".join(form.non_field_errors())

    def test_systolic_must_exceed_diastolic(self):
        self.assertIn("الانقباضي", self._errors(blood_pressure_systolic=80, blood_pressure_diastolic=120))

    def test_impossible_temperature_is_rejected(self):
        self.assertIn("الحرارة", self._errors(temperature_celsius="50"))

    def test_impossible_pulse_is_rejected(self):
        self.assertIn("النبض", self._errors(heart_rate=400))

    def test_normal_values_raise_no_vitals_error(self):
        errors = self._errors(blood_pressure_systolic=120, blood_pressure_diastolic=80,
                              temperature_celsius="37", heart_rate=75)
        for word in ("الانقباضي", "الحرارة", "النبض"):
            self.assertNotIn(word, errors)
