import os

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from accounts.forms import _looks_like_image
from core.models import ClinicProfile, Hospital

LOGO_MAX_BYTES = 2 * 1024 * 1024


class ClinicProfileForm(forms.ModelForm):
    remove_logo = forms.BooleanField(required=False, label=_("إزالة الشعار الحالي"))

    class Meta:
        model = ClinicProfile
        fields = ["name", "name_en", "phone", "address", "footer_note", "logo"]
        widgets = {"logo": forms.FileInput(attrs={"accept": "image/png,image/jpeg,image/webp", "class": "form-control"})}

    def clean_logo(self):
        upload = self.cleaned_data.get("logo")
        if not upload or not hasattr(upload, "read") or getattr(upload, "_committed", False):
            return upload
        ext = os.path.splitext(upload.name)[1].lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            raise ValidationError(_("الصيغ المسموحة: PNG وJPG وWebP."))
        if upload.size > LOGO_MAX_BYTES:
            raise ValidationError(_("حجم الشعار يتجاوز 2 ميغابايت."))
        head = upload.read(16)
        upload.seek(0)
        if not _looks_like_image(ext, head):
            raise ValidationError(_("الملف ليس صورة صالحة."))
        return upload

    def save(self, commit=True):
        instance = super().save(commit=False)
        if self.cleaned_data.get("remove_logo") and not self.files.get("logo"):
            instance.logo = ""
        if commit:
            instance.save()
        return instance


class HospitalForm(forms.ModelForm):
    """مستشفى (مستأجر) ضمن محافظة. لكل مستشفى مدير أساسي واحد يُنشأ من إدارة المستخدمين."""

    class Meta:
        model = Hospital
        fields = ["governorate", "name", "name_en", "address", "phone", "is_active"]
        widgets = {
            "governorate": forms.Select(attrs={"class": "form-select"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "name_en": forms.TextInput(attrs={"class": "form-control"}),
            "address": forms.TextInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.choice_labels import translated_choices

        self.fields["governorate"].required = True
        self.fields["governorate"].choices = translated_choices(self.fields["governorate"].choices)

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        qs = Hospital.objects.filter(name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError(_("يوجد مشفى بهذا الاسم."))
        return name
