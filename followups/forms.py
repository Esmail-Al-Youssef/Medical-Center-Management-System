"""
نماذج تطبيق followups: فصل بين "جدولة متابعة" و"تسجيل نتيجتها" في
فورمين منفصلين (وليس فورم واحد بكل الحقول)، لأن هذين فعلين مختلفين
زمنياً يقوم بهما غالباً أشخاص مختلفون (موظف المتابعة يجدول، ثم
الطبيب/موظف المتابعة يسجِّل النتيجة لاحقاً بعد حدوث المتابعة فعلياً).
"""
from django.utils.translation import gettext_lazy as _
from django import forms

from .models import FollowUp, FollowUpStatus


class FollowUpScheduleForm(forms.ModelForm):
    class Meta:
        model = FollowUp
        fields = ["visit", "scheduled_date", "treatment_plan_reference"]
        widgets = {
            "visit": forms.Select(attrs={"class": "form-select"}),
            "scheduled_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "treatment_plan_reference": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, patient=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["visit"].required = False
        self.fields["visit"].queryset = (
            self.fields["visit"].queryset.filter(patient=patient).order_by("-created_at")
            if patient is not None else self.fields["visit"].queryset.none()
        )


class FollowUpOutcomeForm(forms.ModelForm):
    """
    يُستخدم لتسجيل نتيجة متابعة بعد حدوثها (أو عدم حضورها). status
    هنا محدود لثلاث قيم فقط (DONE/MISSED/LATE) — وليس PENDING، لأن
    PENDING هي الحالة الافتراضية قبل التسجيل، ولا معنى لإعادة
    تعيينها يدوياً من هذا الفورم.
    """

    status = forms.ChoiceField(
        choices=[
            (FollowUpStatus.DONE, _(FollowUpStatus.DONE.label)),
            (FollowUpStatus.MISSED, _(FollowUpStatus.MISSED.label)),
            (FollowUpStatus.LATE, _(FollowUpStatus.LATE.label)),
        ],
        widget=forms.Select(attrs={"class": "form-select"}),
        label=_("نتيجة المتابعة"),
    )

    class Meta:
        model = FollowUp
        fields = ["status", "outcome", "adherence_note", "no_show_reason"]
        widgets = {
            "outcome": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "adherence_note": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "no_show_reason": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean(self):
        """
        تحقق منطقي: إذا كانت النتيجة MISSED، يجب تسجيل سبب عدم
        الحضور فعلياً (وليس تركه فارغاً) — تطبيق مباشر لمتطلب
        "تسجيل سبب عدم الحضور عند الحاجة" (docs/ARCHITECTURE.md).
        """
        cleaned_data = super().clean()
        status = cleaned_data.get("status")
        no_show_reason = cleaned_data.get("no_show_reason")
        if status == FollowUpStatus.MISSED and not no_show_reason:
            raise forms.ValidationError(_("يجب تسجيل سبب عدم الحضور عند اعتبار المتابعة فائتة."))
        return cleaned_data
