"""
نموذج تسجيل/تعديل مريض.

ملاحظة تصميم مهمة: التحقق من التكرار المحتمل هنا يُنفَّذ كـ"تحذير"
وليس "رفض صارم" (raise ValidationError يمنع الحفظ كلياً) — لأن وجود
مريضين بنفس الاسم وتاريخ الميلاد (حتى لو كان نادراً) ممكن فعلياً،
ومنعه كلياً قد يعيق تسجيل مريض حقيقي بالخطأ. القرار النهائي (المتابعة
رغم التحذير أم لا) يُترك لموظف الاستقبال عبر خطوة تأكيد في الواجهة
(تُبنى في views.py/templates لاحقاً)، وليس فرضاً آلياً من الفورم.
هذا قرار تقني مسجَّل هنا صراحة لتبريره عند المراجعة لاحقاً.
"""
import re

from core.choice_labels import translated_choices
from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Patient


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def normalize_national_id(value):
    """أرقام لاتينية فقط وبلا فراغات أو شرطات."""
    return re.sub(r"[\s\-]", "", (value or "").translate(_DIGITS))


class PatientForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["gender"].choices = translated_choices(self.fields["gender"].choices)

    class Meta:
        model = Patient
        # medical_number وcreated_by مستبعدان عمداً: الأول يُولَّد
        # تلقائياً (الدورة 28)، والثاني يُعيَّن في views.py من
        # request.user وليس من إدخال المستخدم في الفورم (تفادياً لأي
        # محاولة تلاعب بقيمة created_by عبر تعديل الفورم يدوياً).
        fields = [
            "national_id",
            "full_name",
            "mother_name",
            "birth_date",
            "gender",
            "phone",
            "address",
            "emergency_contact_name",
            "emergency_contact_phone",
            "allergies",
            "chronic_conditions",
        ]
        widgets = {
            "national_id": forms.TextInput(attrs={"class": "form-control", "dir": "ltr", "inputmode": "numeric", "autocomplete": "off"}),
            "mother_name": forms.TextInput(attrs={"class": "form-control"}),
            "full_name": forms.TextInput(attrs={"class": "form-control"}),
            "birth_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "gender": forms.Select(attrs={"class": "form-select"}),
            "phone": forms.TextInput(attrs={"class": "form-control", "dir": "ltr"}),
            "address": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "emergency_contact_name": forms.TextInput(attrs={"class": "form-control"}),
            "emergency_contact_phone": forms.TextInput(attrs={"class": "form-control", "dir": "ltr"}),
            "allergies": forms.Textarea(attrs={"class": "form-control", "rows": 2, "placeholder": "مثال: بنسلين، أسبرين، سلفا"}),
            "chronic_conditions": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def _hospital(self):
        """مستشفى الملف: من الملف نفسه عند التعديل، وإلا من سياق الطلب، وإلا المستشفى الوحيد."""
        if self.instance and self.instance.pk and self.instance.hospital_id:
            return self.instance.hospital
        from core.branches import get_hospital, sole_hospital

        return get_hospital() or sole_hospital()

    def clean_national_id(self):
        value = normalize_national_id(self.cleaned_data.get("national_id"))
        if not value:
            return None
        if not re.fullmatch(r"\d{8,15}", value):
            raise forms.ValidationError(_("الرقم الوطني يجب أن يتكون من 8 إلى 15 رقماً."))
        clash = Patient.objects.filter(national_id=value)
        hospital = self._hospital()
        if hospital is not None:
            clash = clash.filter(hospital=hospital)  # التفرد داخل المستشفى فقط
        if self.instance and self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError(_("هذا الرقم الوطني مسجّل مسبقاً لمريض آخر. ابحث عنه بالرقم الوطني بدل تسجيله من جديد."))
        return value

    def get_possible_duplicates(self):
        """
        تُستدعى من views.py بعد is_valid() للحصول على قائمة المرضى
        المشابهين محتملاً (باستثناء السجل الحالي نفسه عند التعديل)،
        باستخدام Patient.find_possible_duplicates() من models.py
        (الدورة 28). لا تُستدعى تلقائياً من clean() لأنها تحذير وليست
        رفضاً — وفق القرار الموثَّق أعلى هذا الملف.
        """
        full_name = self.cleaned_data.get("full_name")
        birth_date = self.cleaned_data.get("birth_date")
        phone = self.cleaned_data.get("phone")
        if not full_name or not birth_date:
            return Patient.objects.none()

        duplicates = Patient.find_possible_duplicates(full_name, birth_date, phone, self.cleaned_data.get("mother_name"), hospital=self._hospital())
        if self.instance and self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        return duplicates
