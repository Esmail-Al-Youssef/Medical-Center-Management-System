from django import forms
from django.utils.translation import gettext_lazy as _
from core.choice_labels import translated_choices
from django.core.exceptions import ValidationError

from patients.models import Patient
from departments.models import Doctor
from core.branches import BranchUniqueFormMixin, CatalogScopeMixin
from .models import LabOrder, LabOrderItem, LabTest


class LabOrderForm(CatalogScopeMixin, forms.ModelForm):
    ordered_by = forms.ModelChoiceField(queryset=Doctor.objects.select_related("user").all(), required=False, label=_("الطبيب الطالب"), widget=forms.Select(attrs={"class": "form-select"}))
    tests = forms.ModelMultipleChoiceField(
        queryset=LabTest.objects.none(), required=True, widget=forms.CheckboxSelectMultiple,
        label=_("التحاليل المطلوبة"),
    )

    class Meta:
        model = LabOrder
        fields = ["patient", "visit", "priority", "clinical_notes", "ordered_by"]
        widgets = {"clinical_notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["tests"].queryset = LabTest.objects.filter(is_active=True)
        self.fields["priority"].choices = translated_choices(self.fields["priority"].choices)
        if user and getattr(user, "role", None) == "DOCTOR":
            doctor = getattr(user, "doctor_profile", None)
            self.fields["patient"].queryset = Patient.objects.filter(visits__doctor=doctor).distinct() if doctor else Patient.objects.none()
            self.fields["visit"].queryset = self.fields["visit"].queryset.filter(doctor=doctor) if doctor else self.fields["visit"].queryset.none()
            self.fields["ordered_by"].queryset = Doctor.objects.filter(pk=doctor.pk) if doctor else Doctor.objects.none()
            self.fields["ordered_by"].initial = doctor
            self.fields["ordered_by"].disabled = True
        else:
            self.fields["patient"].queryset = Patient.objects.all()
            self.fields["ordered_by"].queryset = Doctor.objects.select_related("user").all()
            from core.branches import scope_choice_fields

            scope_choice_fields(self)

    def clean(self):
        cleaned = super().clean()
        patient, visit = cleaned.get("patient"), cleaned.get("visit")
        if visit and patient and visit.patient_id != patient.id:
            self.add_error("visit", _("الزيارة لا تخص المريض المحدد."))
        return cleaned


class LabResultForm(forms.ModelForm):
    class Meta:
        model = LabOrderItem
        fields = ["result_value", "result_notes"]
        widgets = {"result_notes": forms.Textarea(attrs={"rows": 3})}

    def clean_result_value(self):
        value = self.cleaned_data["result_value"].strip()
        if not value:
            raise ValidationError(_("يجب إدخال نتيجة التحليل."))
        return value


class LabTestForm(BranchUniqueFormMixin, forms.ModelForm):
    branch_unique = (
        ("code", _("يوجد تحليل بهذا الرمز في هذا الفرع.")),
        ("name", _("يوجد تحليل بهذا الاسم في هذا الفرع.")),
    )

    class Meta:
        model = LabTest
        fields = ["code", "name", "specimen", "unit", "reference_range", "price", "is_active"]
        widgets = {
            "code": forms.TextInput(attrs={"class": "form-control"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "specimen": forms.TextInput(attrs={"class": "form-control"}),
            "unit": forms.TextInput(attrs={"class": "form-control"}),
            "reference_range": forms.TextInput(attrs={"class": "form-control"}),
            "price": forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}),
        }
