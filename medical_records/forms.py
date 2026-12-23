from django.utils.translation import gettext_lazy as _
from django import forms

from .models import Visit


class VisitForm(forms.ModelForm):
    """
    ملاحظة: patient وdoctor وappointment مستبعدة من هذا الفورم العام
    عمداً — في views.py لاحقاً، سيُعيَّن patient (من رابط ملف المريض)
    وdoctor (من request.user إن كان طبيباً) تلقائياً دون إدخال يدوي
    من مستخدم الفورم، تفادياً لتسجيل طبيب زيارة باسم طبيب آخر.
    """

    class Meta:
        model = Visit
        fields = [
            "chief_complaint",
            "relevant_history",
            "blood_pressure_systolic",
            "blood_pressure_diastolic",
            "heart_rate",
            "temperature_celsius",
            "weight_kg",
            "height_cm",
            "examination",
            "diagnosis",
            "treatment_plan",
            "prescription",
            "notes",
        ]
        widgets = {
            "chief_complaint": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "relevant_history": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "blood_pressure_systolic": forms.NumberInput(attrs={"class": "form-control"}),
            "blood_pressure_diastolic": forms.NumberInput(attrs={"class": "form-control"}),
            "heart_rate": forms.NumberInput(attrs={"class": "form-control"}),
            "temperature_celsius": forms.NumberInput(attrs={"class": "form-control", "step": "0.1"}),
            "weight_kg": forms.NumberInput(attrs={"class": "form-control", "step": "0.1"}),
            "height_cm": forms.NumberInput(attrs={"class": "form-control", "step": "0.1"}),
            "examination": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "diagnosis": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "treatment_plan": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "prescription": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def clean(self):
        """
        تحقق منطقي بسيط لكن مفيد فعلياً: إذا أُدخل أحد قيمتي ضغط الدم
        (انقباضي/انبساطي)، يجب إدخال الآخر أيضاً — قيمة واحدة بمفردها
        بلا الأخرى غير ذات معنى طبي فعلي.
        """
        cleaned_data = super().clean()
        systolic = cleaned_data.get("blood_pressure_systolic")
        diastolic = cleaned_data.get("blood_pressure_diastolic")
        if systolic and diastolic and systolic <= diastolic:
            raise forms.ValidationError(_("الضغط الانقباضي يجب أن يكون أكبر من الانبساطي."))
        temperature = cleaned_data.get("temperature_celsius")
        if temperature is not None and not (30 <= temperature <= 45):
            raise forms.ValidationError(_("درجة الحرارة خارج النطاق المنطقي (من 30 إلى 45 مئوية)."))
        heart_rate = cleaned_data.get("heart_rate")
        if heart_rate is not None and not (20 <= heart_rate <= 250):
            raise forms.ValidationError(_("معدل النبض خارج النطاق المنطقي."))
        weight = cleaned_data.get("weight_kg")
        if weight is not None and not (0 < weight <= 500):
            raise forms.ValidationError(_("الوزن خارج النطاق المنطقي."))
        if (systolic and not diastolic) or (diastolic and not systolic):
            raise forms.ValidationError(_("يجب إدخال كلا قيمتي ضغط الدم (الانقباضي والانبساطي) معاً."))
        return cleaned_data
