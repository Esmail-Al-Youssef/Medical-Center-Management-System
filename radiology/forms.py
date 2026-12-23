from django.utils.translation import gettext_lazy as _
from core.choice_labels import translated_choices
from django import forms
from patients.models import Patient
from medical_records.models import Visit
from .models import RadiologyOrder

class RadiologyOrderForm(forms.Form):
    patient = forms.ModelChoiceField(queryset=Patient.objects.all(), label=_("المريض"))
    visit = forms.ModelChoiceField(queryset=Visit.objects.select_related("patient").all(), required=False, label=_("الزيارة"))
    modality = forms.ChoiceField(choices=translated_choices(RadiologyOrder.Modality.choices), label=_("نوع التصوير"))
    body_site = forms.CharField(max_length=160, label=_("موضع التصوير"))
    clinical_indication = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), label=_("الاستطباب السريري"))
    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user and getattr(user, "role", None) == "DOCTOR":
            doctor = getattr(user, "doctor_profile", None)
            self.fields["patient"].queryset = Patient.objects.filter(visits__doctor=doctor).distinct() if doctor else Patient.objects.none()
            self.fields["visit"].queryset = Visit.objects.filter(doctor=doctor).select_related("patient") if doctor else Visit.objects.none()
        else:
            from core.branches import scope_choice_fields

            scope_choice_fields(self)

    def clean(self):
        data = super().clean()
        if data.get("visit") and data.get("patient") and data["visit"].patient_id != data["patient"].pk:
            self.add_error("visit", _("الزيارة لا تخص المريض المحدد."))
        return data

class RadiologyReportForm(forms.Form):
    report = forms.CharField(widget=forms.Textarea(attrs={"rows": 5}), label=_("تقرير الأشعة"))


class RadiologyAttachmentForm(forms.Form):
    attachment = forms.FileField(
        label=_("المرفق الطبي"),
        help_text=_("الأنواع المدعومة: PDF وJPEG وPNG وDICOM؛ الحد الأقصى 20 ميغابايت."),
    )
