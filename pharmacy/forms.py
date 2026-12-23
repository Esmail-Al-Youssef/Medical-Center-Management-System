from decimal import Decimal

from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from core.branches import CatalogScopeMixin
from .models import Medication


class StockReceiveForm(CatalogScopeMixin, forms.Form):
    medication = forms.ModelChoiceField(queryset=Medication.objects.filter(is_active=True), label=_("الدواء"), widget=forms.Select(attrs={"class": "form-select"}))
    batch_number = forms.CharField(max_length=80, label=_("رقم التشغيلة"), widget=forms.TextInput(attrs={"class": "form-control"}))
    expiry_date = forms.DateField(label=_("تاريخ الانتهاء"), widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}))
    quantity = forms.IntegerField(min_value=1, label=_("الكمية"), widget=forms.NumberInput(attrs={"class": "form-control", "min": 1}))
    purchase_unit_cost = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0, label=_("تكلفة الوحدة"), widget=forms.NumberInput(attrs={"class": "form-control", "min": 0, "step": "0.01"}))
    supplier_name = forms.CharField(max_length=180, required=False, label=_("المورد"), widget=forms.TextInput(attrs={"class": "form-control"}))

    def clean_expiry_date(self):
        value = self.cleaned_data["expiry_date"]
        if value <= timezone.localdate():
            raise forms.ValidationError(_("يجب اختيار تاريخ انتهاء مستقبلي."))
        return value

from django.forms import formset_factory
from patients.models import Patient
from medical_records.models import Visit


class PrescriptionHeaderForm(forms.Form):
    patient = forms.ModelChoiceField(queryset=Patient.objects.none(), label=_("المريض"), widget=forms.Select(attrs={"class": "form-select"}))
    visit = forms.ModelChoiceField(queryset=Visit.objects.none(), required=False, label=_("الزيارة المرتبطة"), widget=forms.Select(attrs={"class": "form-select"}))
    notes = forms.CharField(required=False, label=_("ملاحظات"), widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user and getattr(user, "role", None) == "DOCTOR":
            doctor = getattr(user, "doctor_profile", None)
            self.fields["patient"].queryset = Patient.objects.filter(visits__doctor=doctor).distinct() if doctor else Patient.objects.none()
            self.fields["visit"].queryset = Visit.objects.filter(doctor=doctor).select_related("patient") if doctor else Visit.objects.none()
        else:
            self.fields["patient"].queryset = Patient.objects.all()
            self.fields["visit"].queryset = Visit.objects.select_related("patient", "doctor").all()
            from core.branches import scope_choice_fields

            scope_choice_fields(self)

    def clean(self):
        cleaned = super().clean()
        patient, visit = cleaned.get("patient"), cleaned.get("visit")
        if visit and patient and visit.patient_id != patient.pk:
            self.add_error("visit", _("الزيارة لا تخص المريض المحدد."))
        return cleaned


class PrescriptionItemForm(CatalogScopeMixin, forms.Form):
    medication = forms.ModelChoiceField(queryset=Medication.objects.filter(is_active=True), label=_("الدواء"), widget=forms.Select(attrs={"class": "form-select"}))
    dose = forms.CharField(max_length=120, label=_("الجرعة"), widget=forms.TextInput(attrs={"class": "form-control"}))
    route = forms.CharField(max_length=80, required=False, label=_("طريقة الاستخدام"), widget=forms.TextInput(attrs={"class": "form-control"}))
    frequency = forms.CharField(max_length=120, label=_("التكرار"), widget=forms.TextInput(attrs={"class": "form-control"}))
    duration = forms.CharField(max_length=80, label=_("المدة"), widget=forms.TextInput(attrs={"class": "form-control"}))
    quantity_prescribed = forms.IntegerField(min_value=1, label=_("الكمية"), widget=forms.NumberInput(attrs={"class": "form-control", "min": 1}))
    instructions = forms.CharField(required=False, label=_("تعليمات"), widget=forms.TextInput(attrs={"class": "form-control"}))


PrescriptionItemFormSet = formset_factory(PrescriptionItemForm, extra=1, min_num=1, validate_min=True, max_num=20, validate_max=True)

from django.forms import formset_factory
from .models import Supplier


class PurchaseOrderHeaderForm(CatalogScopeMixin, forms.Form):
    supplier = forms.ModelChoiceField(
        queryset=Supplier.objects.filter(is_active=True), label=_("المورد"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    notes = forms.CharField(required=False, label=_("ملاحظات"), widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))


class PurchaseOrderItemForm(CatalogScopeMixin, forms.Form):
    medication = forms.ModelChoiceField(queryset=Medication.objects.filter(is_active=True), label=_("الدواء"), widget=forms.Select(attrs={"class": "form-select"}))
    batch_number = forms.CharField(max_length=80, label=_("رقم التشغيلة"), widget=forms.TextInput(attrs={"class": "form-control"}))
    expiry_date = forms.DateField(label=_("تاريخ الانتهاء"), widget=forms.DateInput(attrs={"type": "date", "class": "form-control"}))
    quantity = forms.IntegerField(min_value=1, label=_("الكمية"), widget=forms.NumberInput(attrs={"class": "form-control", "min": 1}))
    unit_cost = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0, label=_("تكلفة الوحدة"), widget=forms.NumberInput(attrs={"class": "form-control", "min": 0, "step": "0.01"}))

    def clean_expiry_date(self):
        value = self.cleaned_data["expiry_date"]
        if value <= timezone.localdate():
            raise forms.ValidationError(_("يجب أن يكون تاريخ الانتهاء في المستقبل."))
        return value


PurchaseOrderItemFormSet = formset_factory(PurchaseOrderItemForm, extra=1, min_num=1, validate_min=True, max_num=30, validate_max=True)


class MedicationSalePriceForm(forms.Form):
    sale_price = forms.DecimalField(
        label=_("سعر البيع للمريض"), min_value=Decimal("0.01"), max_digits=12, decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}),
    )
