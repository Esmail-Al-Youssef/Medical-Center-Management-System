"""
نماذج تطبيق referrals.

لا يوجد حقل status في أي فورم هنا — الحالة تُدار حصراً عبر
referrals/state_machine.py (الدورة 52)، تطبيقاً للقرار المعماري
نفسه الموثَّق في admin.py (الدورة 53): نقطة دخول واحدة فقط لتغيير
الحالة، والفورمات هنا تغطي فقط البيانات المصاحبة لكل انتقال (سبب
الرفض، المعلومات الإضافية المطلوبة، إلخ)، بينما views.py (الملف
التالي) هو من يستدعي state_machine.transition() فعلياً بعد حفظ
بيانات الفورم المناسب.
"""
from django.utils.translation import gettext_lazy as _
from core.choice_labels import translated_choices

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from appointments.models import Appointment
from appointments.services import check_doctor_works_at, check_no_overlap_for_doctor
from .models import Referral


class ReferralCreateForm(forms.ModelForm):
    """
    إنشاء تحويل جديد (بحالة DRAFT ضمنياً — القيمة الافتراضية لحقل
    status في models.py، الدورة 51). referring_doctor وpatient
    وsource_visit تُعيَّن في views.py من السياق (المستخدم الحالي،
    رابط المريض/الزيارة)، وليس من هذا الفورم.
    """

    class Meta:
        model = Referral
        fields = ["target_specialty", "target_doctor", "reason", "priority", "clinical_details"]
        widgets = {
            "target_specialty": forms.Select(attrs={"class": "form-select"}),
            "target_doctor": forms.Select(attrs={"class": "form-select"}),
            "reason": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "priority": forms.Select(attrs={"class": "form-select"}),
            "clinical_details": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # target_doctor اختياري عمداً (قد يُحدَّد لاحقاً، وفق
        # help_text في models.py، الدورة 51)، فلا نجعله required
        # رغم أن ModelField نفسه blank=True أصلاً — هذا تأكيد صريح
        # ومتعمد للقراءة، وليس تكراراً زائداً بلا فائدة.
        self.fields["target_doctor"].required = False
        self.fields["priority"].choices = translated_choices(self.fields["priority"].choices)


class ReferralDeclineForm(forms.Form):
    """فورم منفصل خاص فقط ببيانات الرفض — يُستخدم في view الرفض قبل استدعاء transition()."""

    decline_reason = forms.CharField(
        label=_("سبب الرفض"),
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )


class ReferralNeedsInfoForm(forms.Form):
    additional_info_request = forms.CharField(
        label=_("ما هي المعلومات الإضافية المطلوبة؟"),
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )


class ReferralReturnReportForm(forms.Form):
    """يُستخدم عند إكمال التحويل (COMPLETED) لكتابة تقرير العودة للطبيب المحوِّل."""

    return_report = forms.CharField(
        label=_("تقرير العودة للطبيب المحوِّل"),
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 4}),
    )


class ReferralAppointmentForm(forms.ModelForm):
    """بيانات الموعد فقط؛ المريض والطبيب والتخصص تُؤخذ من التحويل المقبول."""

    class Meta:
        model = Appointment
        fields = ["clinic", "date", "start_time", "end_time"]
        widgets = {
            "clinic": forms.Select(attrs={"class": "form-select"}),
            "date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "start_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "end_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
        }

    def __init__(self, *args, doctor, **kwargs):
        super().__init__(*args, **kwargs)
        self.doctor = doctor
        self.fields["clinic"].queryset = doctor.clinics.filter(is_active=True)

    def clean(self):
        cleaned = super().clean()
        clinic = cleaned.get("clinic")
        date = cleaned.get("date")
        start_time = cleaned.get("start_time")
        end_time = cleaned.get("end_time")
        if clinic and not self.doctor.clinics.filter(pk=clinic.pk, is_active=True).exists():
            self.add_error("clinic", _("يجب اختيار عيادة مرتبطة بالطبيب المستقبِل ونشطة."))
        if date and date < timezone.localdate():
            self.add_error("date", _("لا يمكن جدولة موعد بتاريخ سابق."))
        if date and start_time and end_time:
            if end_time <= start_time:
                self.add_error("end_time", _("يجب أن يكون وقت النهاية بعد وقت البداية."))
            elif clinic and not self.errors:
                try:
                    check_doctor_works_at(self.doctor, date, start_time, end_time)
                    check_no_overlap_for_doctor(self.doctor, date, start_time, end_time)
                except ValidationError as exc:
                    raise ValidationError(exc.message)
        return cleaned
