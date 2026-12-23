"""
نماذج إدخال (Forms) تطبيق departments.

كل الفورمات هنا هي ModelForm قياسية مع تخصيص widgets لـBootstrap 5
فقط؛ لا منطق صلاحيات هنا (يتم في views.py عبر core.mixins)، ولا
منطق تعارض مواعيد (ذلك في appointments لاحقاً) — فصل واضح للمسؤوليات
وفق قاعدة "افصل منطق الأعمال عن القوالب قدر الإمكان" وتجنّب تكرار
منطق الأعمال بين التطبيقات.
"""
from django.utils.translation import gettext_lazy as _
from django import forms
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from accounts.models import UserRole

from core.branches import BranchUniqueFormMixin, CatalogScopeMixin
from .models import Clinic, Doctor, Nurse, Specialty, WorkSchedule


class SpecialtyForm(BranchUniqueFormMixin, forms.ModelForm):
    branch_unique = (("name", _("يوجد تخصص بهذا الاسم في هذا الفرع.")),)

    class Meta:
        model = Specialty
        fields = ["name", "description", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class ClinicForm(BranchUniqueFormMixin, forms.ModelForm):
    branch_unique = (("name", _("توجد عيادة بهذا الاسم في هذا الفرع.")),)

    class Meta:
        model = Clinic
        fields = ["name", "location", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "location": forms.TextInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }


class DoctorForm(CatalogScopeMixin, forms.ModelForm):
    user = forms.ModelChoiceField(queryset=get_user_model().objects.none(), label=_("حساب الطبيب"), widget=forms.Select(attrs={"class": "form-select"}))

    class Meta:
        model = Doctor
        fields = ["user", "specialties", "clinics", "license_number", "default_appointment_duration_minutes"]
        widgets = {
            "specialties": forms.CheckboxSelectMultiple(),
            "clinics": forms.CheckboxSelectMultiple(),
            "license_number": forms.TextInput(attrs={"class": "form-control"}),
            "default_appointment_duration_minutes": forms.NumberInput(attrs={"class": "form-control", "min": 5, "max": 240}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        User = get_user_model()
        users = User.objects.filter(role=UserRole.DOCTOR, is_active=True)
        if self.instance.pk:
            users = users.filter(pk=self.instance.user_id)
        else:
            users = users.filter(doctor_profile__isnull=True)
        self.fields["user"].queryset = users.order_by("first_name", "last_name", "username")
        if self.instance.pk:
            self.fields["user"].initial = self.instance.user_id

    def clean_specialties(self):
        specialties = self.cleaned_data["specialties"]
        if not specialties:
            raise ValidationError(_("يجب اختيار تخصص واحد على الأقل للطبيب."))
        return specialties

    def clean_user(self):
        user = self.cleaned_data["user"]
        if user.role != UserRole.DOCTOR:
            raise ValidationError(_("يجب اختيار حساب مصنف بدور الطبيب."))
        existing = Doctor.objects.filter(user=user)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise ValidationError(_("هذا الحساب مرتبط مسبقاً بملف طبيب آخر."))
        return user


class NurseForm(CatalogScopeMixin, forms.ModelForm):
    user = forms.ModelChoiceField(queryset=get_user_model().objects.none(), label=_("حساب الممرض"), widget=forms.Select(attrs={"class": "form-select"}))

    class Meta:
        model = Nurse
        fields = ["user", "clinics"]
        widgets = {"clinics": forms.CheckboxSelectMultiple()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        User = get_user_model()
        users = User.objects.filter(role=UserRole.NURSE, is_active=True)
        if self.instance.pk:
            users = users.filter(pk=self.instance.user_id)
        else:
            users = users.filter(nurse_profile__isnull=True)
        self.fields["user"].queryset = users.order_by("first_name", "last_name", "username")
        if self.instance.pk:
            self.fields["user"].initial = self.instance.user_id

    def clean_user(self):
        user = self.cleaned_data["user"]
        if user.role != UserRole.NURSE:
            raise ValidationError(_("يجب اختيار حساب مصنف بدور ممرض."))
        existing = Nurse.objects.filter(user=user)
        if self.instance.pk:
            existing = existing.exclude(pk=self.instance.pk)
        if existing.exists():
            raise ValidationError(_("هذا الحساب مرتبط مسبقاً بملف تمريض آخر."))
        return user


class WorkScheduleForm(CatalogScopeMixin, forms.ModelForm):
    class Meta:
        model = WorkSchedule
        fields = ["doctor", "clinic", "weekday", "start_time", "end_time"]
        widgets = {
            "doctor": forms.Select(attrs={"class": "form-select"}),
            "clinic": forms.Select(attrs={"class": "form-select"}),
            "weekday": forms.Select(attrs={"class": "form-select"}),
            "start_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "end_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
        }

    def clean(self):
        """
        تحقق مزدوج (Defense in Depth): نفس شرط CheckConstraint المعرَّف
        في departments/models.py (الدورة 21) على مستوى قاعدة البيانات،
        لكن هنا أيضاً على مستوى الفورم — لإظهار رسالة خطأ عربية واضحة
        للمستخدم قبل محاولة الحفظ، بدل الاعتماد فقط على خطأ قاعدة
        البيانات الأقل وضوحاً عند فشله.
        """
        cleaned_data = super().clean()
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")
        if start_time and end_time and end_time <= start_time:
            raise ValidationError(_("يجب أن يكون وقت النهاية بعد وقت البداية."))
        return cleaned_data
