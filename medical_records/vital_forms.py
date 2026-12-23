from django.utils.translation import gettext as _
from django import forms
from .models import VitalSigns


class VitalSignsForm(forms.ModelForm):
    class Meta:
        model = VitalSigns
        fields = [
            "blood_pressure_systolic", "blood_pressure_diastolic", "heart_rate",
            "temperature_celsius", "respiratory_rate", "oxygen_saturation",
            "weight_kg", "height_cm", "note",
        ]
        widgets = {
            "blood_pressure_systolic": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 300}),
            "blood_pressure_diastolic": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 200}),
            "heart_rate": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 300}),
            "temperature_celsius": forms.NumberInput(attrs={"class": "form-control", "step": "0.1", "min": 25, "max": 45}),
            "respiratory_rate": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 100}),
            "oxygen_saturation": forms.NumberInput(attrs={"class": "form-control", "min": 1, "max": 100}),
            "weight_kg": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": 0}),
            "height_cm": forms.NumberInput(attrs={"class": "form-control", "step": "0.1", "min": 0}),
            "note": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def clean_oxygen_saturation(self):
        value = self.cleaned_data.get("oxygen_saturation")
        if value is not None and not 1 <= value <= 100:
            raise forms.ValidationError(_("يجب أن تكون نسبة تشبع الأكسجين بين 1 و100."))
        return value

    def clean(self):
        data = super().clean()
        systolic, diastolic = data.get("blood_pressure_systolic"), data.get("blood_pressure_diastolic")
        measurements = [data.get(name) for name in ("blood_pressure_systolic", "blood_pressure_diastolic", "heart_rate", "temperature_celsius", "respiratory_rate", "oxygen_saturation", "weight_kg", "height_cm")]
        if not any(value is not None for value in measurements):
            raise forms.ValidationError(_("أدخل قياساً حيوياً واحداً على الأقل."))
        bounds = {
            "blood_pressure_systolic": (1, 300), "blood_pressure_diastolic": (1, 200),
            "heart_rate": (1, 300), "temperature_celsius": (25, 45),
            "respiratory_rate": (1, 100), "oxygen_saturation": (1, 100),
            "weight_kg": (0.01, 500), "height_cm": (1, 250),
        }
        for field, (minimum, maximum) in bounds.items():
            value = data.get(field)
            if value is not None and not minimum <= value <= maximum:
                self.add_error(field, _("القيمة يجب أن تكون بين %(minimum)s و%(maximum)s.") % {"minimum": minimum, "maximum": maximum})
        if bool(systolic) != bool(diastolic):
            raise forms.ValidationError(_("يجب إدخال قيمتي الضغط الانقباضي والانبساطي معاً."))
        if systolic and diastolic and systolic <= diastolic:
            raise forms.ValidationError(_("يجب أن تكون قيمة الضغط الانقباضي أكبر من الانبساطي."))
        return data
