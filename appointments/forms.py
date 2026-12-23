"""
نموذج حجز/تعديل موعد.

خلافاً للفورمات السابقة في المشروع، لا نعتمد هنا فقط على ModelForm
العادي + clean() بسيط، لأن منطق التحقق (ساعات العمل + التعارض) أصبح
معقَّداً بما يكفي لاستحقاق دوال مخصصة في services.py (الدورة 37) —
هذا الفورم يستدعيها فعلياً بدل تكرار نفس المنطق هنا، وفق قاعدة "تجنب
تكرار منطق الأعمال".
"""
from django.utils.translation import gettext_lazy as _
from django import forms
from django.core.exceptions import ValidationError

from .models import Appointment
from .services import check_doctor_works_at, check_no_overlap_for_doctor


class AppointmentForm(forms.ModelForm):
    class Meta:
        model = Appointment
        fields = ["patient", "doctor", "clinic", "specialty", "date", "start_time", "end_time"]
        widgets = {
            "patient": forms.Select(attrs={"class": "form-select"}),
            "doctor": forms.Select(attrs={"class": "form-select"}),
            "clinic": forms.Select(attrs={"class": "form-select"}),
            "specialty": forms.Select(attrs={"class": "form-select"}),
            "date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "start_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "end_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.branches import scope_by, scope_patients_current

        self.fields["patient"].queryset = scope_patients_current(self.fields["patient"].queryset)
        self.fields["doctor"].queryset = scope_by(self.fields["doctor"].queryset, "user__branches")
        self.fields["clinic"].queryset = scope_by(self.fields["clinic"].queryset, "branch")

    def clean(self):
        """
        يستدعي فعلياً check_doctor_works_at() وcheck_no_overlap_for_doctor()
        من appointments/services.py (الدورة 37) — وليس منطقاً مكرراً هنا
        بصياغة مختلفة. هذا يضمن أن الفورم وbook_appointment() (المستخدَمة
        من views.py لاحقاً) يتفقان دوماً على نفس قواعد العمل بالضبط،
        لأنهما يستدعيان بالحرف نفس الدوال.

        exclude_appointment_id يُمرَّر من self.instance.pk عند التعديل،
        لتفادي اعتبار الموعد الحالي متعارضاً مع نفسه.
        """
        cleaned_data = super().clean()
        doctor = cleaned_data.get("doctor")
        date = cleaned_data.get("date")
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")

        if not all([doctor, date, start_time, end_time]):
            # أحد الحقول الأساسية فارغ أصلاً؛ Django سيعرض خطأ "هذا
            # الحقل مطلوب" تلقائياً لكل حقل، فلا داعٍ لتكرار التحقق هنا.
            return cleaned_data

        if end_time <= start_time:
            raise ValidationError(_("يجب أن يكون وقت النهاية بعد وقت البداية."))

        try:
            clinic = cleaned_data.get("clinic")
            specialty = cleaned_data.get("specialty")
            if clinic and not doctor.clinics.filter(pk=clinic.pk, is_active=True).exists():
                raise ValidationError(_("العيادة المختارة غير مرتبطة بالطبيب أو غير نشطة."))
            if specialty and not doctor.specialties.filter(pk=specialty.pk, is_active=True).exists():
                raise ValidationError(_("التخصص المختار غير مرتبط بالطبيب أو غير نشط."))
            check_doctor_works_at(doctor, date, start_time, end_time, clinic=clinic)
            exclude_id = self.instance.pk if self.instance and self.instance.pk else None
            check_no_overlap_for_doctor(doctor, date, start_time, end_time, exclude_appointment_id=exclude_id)
        except ValidationError as exc:
            # نرفع الخطأ كـnon-field error بدل ربطه بحقل واحد، لأنه
            # ناتج عن تركيبة عدة حقول معاً (الطبيب + التاريخ + الوقت)،
            # وليس خطأً في حقل بعينه.
            raise ValidationError(exc.message)

        return cleaned_data
