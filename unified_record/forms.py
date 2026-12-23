import datetime

from django import forms
from django.utils.translation import gettext_lazy as _

from core.choice_labels import translated_choices
from core.models import Hospital

from .models import ConsentMethod, EntryKind, Purpose, Scope


class ConsentForm(forms.Form):
    to_hospital = forms.ModelChoiceField(queryset=Hospital.objects.none(), label=_("المستشفى المستلم"), widget=forms.Select(attrs={"class": "form-select"}))
    scopes = forms.MultipleChoiceField(choices=(), label=_("المعلومات المسموح بمشاركتها"), widget=forms.CheckboxSelectMultiple)
    purpose = forms.ChoiceField(choices=(), label=_("الغرض"), widget=forms.Select(attrs={"class": "form-select"}))
    method = forms.ChoiceField(choices=(), label=_("طريقة أخذ الموافقة"), widget=forms.Select(attrs={"class": "form-select"}))
    guardian_name = forms.CharField(required=False, max_length=150, label=_("اسم ولي الأمر (للقاصر)"), widget=forms.TextInput(attrs={"class": "form-control"}))
    valid_to = forms.DateField(label=_("تنتهي الموافقة في"), widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}))

    def __init__(self, *args, hospital=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["to_hospital"].queryset = Hospital.objects.filter(is_active=True).exclude(pk=getattr(hospital, "pk", None))
        self.fields["scopes"].choices = translated_choices(Scope.choices)
        self.fields["purpose"].choices = translated_choices(Purpose.choices)
        self.fields["method"].choices = translated_choices(ConsentMethod.choices)
        self.initial.setdefault("valid_to", datetime.date.today() + datetime.timedelta(days=90))


class EntryForm(forms.Form):
    kind = forms.ChoiceField(choices=(), label=_("النوع"), widget=forms.Select(attrs={"class": "form-select"}))
    text = forms.CharField(max_length=255, label=_("الوصف"), widget=forms.TextInput(attrs={"class": "form-control"}))
    severity = forms.CharField(required=False, max_length=40, label=_("الشدة"), widget=forms.TextInput(attrs={"class": "form-control"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = translated_choices(EntryKind.choices)


class CorrectionForm(forms.Form):
    text = forms.CharField(max_length=255, label=_("الوصف الصحيح"), widget=forms.TextInput(attrs={"class": "form-control"}))
    severity = forms.CharField(required=False, max_length=40, label=_("الشدة"), widget=forms.TextInput(attrs={"class": "form-control"}))
    reason = forms.CharField(max_length=255, label=_("سبب التصحيح"), widget=forms.TextInput(attrs={"class": "form-control"}))


class BreakGlassForm(forms.Form):
    reason = forms.CharField(max_length=255, min_length=15, label=_("سبب الوصول الطارئ"), widget=forms.TextInput(attrs={"class": "form-control"}))


class IdentityLinkForm(forms.Form):
    identity_number = forms.CharField(max_length=20, label=_("رقم الهوية الموحّدة (يقدّمه المريض)"), widget=forms.TextInput(attrs={"class": "form-control", "dir": "ltr", "placeholder": "UID-00000000"}))
    basis = forms.ChoiceField(
        label=_("أساس التحقق من الهوية"), widget=forms.Select(attrs={"class": "form-select"}),
        choices=(("NATIONAL_ID", _("بطاقة شخصية / هوية وطنية")), ("PASSPORT", _("جواز سفر")), ("FAMILY_BOOK", _("دفتر العائلة")), ("OTHER_OFFICIAL", _("مستند رسمي آخر"))),
    )
    consent_method = forms.ChoiceField(
        label=_("طريقة توثيق موافقة المريض"), widget=forms.Select(attrs={"class": "form-select"}),
        choices=(("WRITTEN_FORM", _("نموذج موافقة ورقي موقّع")), ("E_SIGNATURE", _("توقيع إلكتروني موثّق"))),
    )
    consent_ref = forms.CharField(max_length=100, label=_("رقم نموذج/مرجع الموافقة"), widget=forms.TextInput(attrs={"class": "form-control"}))
    patient_present = forms.BooleanField(label=_("أؤكد أن المريض نفسه وافق على الربط بعد التحقق من هويته"))


class IdentityUnlinkForm(forms.Form):
    reason = forms.CharField(max_length=255, label=_("سبب فكّ الربط"), widget=forms.TextInput(attrs={"class": "form-control"}))
