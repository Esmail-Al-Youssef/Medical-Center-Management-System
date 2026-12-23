from django.utils.translation import gettext_lazy as _
from core.choice_labels import translated_choices
from django import forms
from patients.models import Patient
from appointments.models import Appointment, AppointmentStatus
from .models import CheckIn

class CheckInForm(forms.Form):
    patient = forms.ModelChoiceField(queryset=Patient.objects.all(), label=_("المريض"))
    appointment = forms.ModelChoiceField(queryset=Appointment.objects.filter(status__in=[AppointmentStatus.SCHEDULED, AppointmentStatus.CONFIRMED]).select_related("patient"), required=False, label=_("الموعد إن وجد"))
    chief_complaint = forms.CharField(max_length=255, required=False, label=_("سبب المراجعة"))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.branches import scope_current, scope_patients_current

        self.fields["patient"].queryset = scope_patients_current(self.fields["patient"].queryset)
        self.fields["appointment"].queryset = scope_current(self.fields["appointment"].queryset)

    def clean(self):
        data = super().clean()
        if data.get("appointment") and data.get("patient") and data["appointment"].patient_id != data["patient"].pk:
            self.add_error("appointment", _("الموعد لا يخص المريض المحدد."))
        return data

class TriageForm(forms.Form):
    priority = forms.ChoiceField(choices=translated_choices(CheckIn.Priority.choices), label=_("الأولوية"))
    triage_notes = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}), label=_("ملاحظات الفرز"))
