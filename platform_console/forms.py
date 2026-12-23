from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from accounts.phone import phone_in_use
from core.models import Hospital
from subscriptions.models import Currency, Plan, PlanPeriod

User = get_user_model()


class HospitalStepForm(forms.Form):
    name = forms.CharField(max_length=150, label=_("اسم المستشفى"), widget=forms.TextInput(attrs={"class": "form-control"}))
    name_en = forms.CharField(required=False, max_length=150, label=_("الاسم بالإنجليزية"), widget=forms.TextInput(attrs={"class": "form-control"}))
    governorate = forms.ChoiceField(choices=(), label=_("المحافظة"), widget=forms.Select(attrs={"class": "form-select"}))
    address = forms.CharField(required=False, max_length=255, label=_("العنوان"), widget=forms.TextInput(attrs={"class": "form-control"}))
    phone = forms.CharField(required=False, max_length=40, label=_("الهاتف"), widget=forms.TextInput(attrs={"class": "form-control"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.choice_labels import translated_choices
        from core.models import SYRIA_GOVERNORATES

        self.fields["governorate"].choices = translated_choices(tuple(SYRIA_GOVERNORATES))

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if Hospital.objects.filter(name__iexact=name).exists():
            raise ValidationError(_("يوجد مستشفى بهذا الاسم."))
        return name


class ManagerStepForm(forms.Form):
    username = forms.CharField(max_length=150, label=_("اسم المستخدم"), widget=forms.TextInput(attrs={"class": "form-control", "dir": "ltr"}))
    first_name = forms.CharField(max_length=150, label=_("الاسم الأول"), widget=forms.TextInput(attrs={"class": "form-control"}))
    last_name = forms.CharField(max_length=150, label=_("اسم العائلة"), widget=forms.TextInput(attrs={"class": "form-control"}))
    phone_number = forms.CharField(max_length=20, label=_("رقم الهاتف"), widget=forms.TextInput(attrs={"class": "form-control", "dir": "ltr"}))
    password1 = forms.CharField(label=_("كلمة المرور المؤقتة"), strip=False, widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}))
    password2 = forms.CharField(label=_("تأكيد كلمة المرور"), strip=False, widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}))

    def clean_username(self):
        value = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=value).exists():
            raise ValidationError(_("اسم المستخدم مستخدم من قبل."))
        return value

    def clean_phone_number(self):
        phone = self.cleaned_data["phone_number"].strip()
        if phone_in_use(phone):
            raise ValidationError(_("رقم الهاتف مستخدم لحساب آخر."))
        return phone

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", _("كلمتا المرور غير متطابقتين."))
        elif p1:
            candidate = User(username=cleaned.get("username", ""), first_name=cleaned.get("first_name", ""), last_name=cleaned.get("last_name", ""))
            try:
                password_validation.validate_password(p1, candidate)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned


class BranchStepForm(forms.Form):
    branch_name = forms.CharField(max_length=120, label=_("اسم الفرع الرئيسي"), widget=forms.TextInput(attrs={"class": "form-control"}))

    def clean_branch_name(self):
        return self.cleaned_data["branch_name"].strip()  # مستشفى جديد: لا فروع قائمة للتعارض معها


class PlanStepForm(forms.Form):
    plan = forms.ModelChoiceField(queryset=Plan.objects.none(), required=False, label=_("الباقة (اختياري؛ تبدأ تجربة 14 يوماً في كل الأحوال)"), widget=forms.Select(attrs={"class": "form-select"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["plan"].queryset = Plan.objects.filter(is_active=True)


class PlanForm(forms.ModelForm):
    price_usd = forms.DecimalField(required=False, min_value=0, decimal_places=2, max_digits=14, label=_("السعر بالدولار"), widget=forms.NumberInput(attrs={"class": "form-control"}))
    price_syp = forms.DecimalField(required=False, min_value=0, decimal_places=2, max_digits=14, label=_("السعر بالليرة السورية"), widget=forms.NumberInput(attrs={"class": "form-control"}))

    class Meta:
        model = Plan
        fields = ["name", "period", "description", "is_active"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "period": forms.Select(attrs={"class": "form-select"}),
            "description": forms.TextInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.choice_labels import translated_choices

        self.fields["period"].choices = translated_choices(PlanPeriod.choices)
        if self.instance.pk:
            for cur, field in (("USD", "price_usd"), ("SYP", "price_syp")):
                price = self.instance.prices.filter(currency=cur).first()
                if price:
                    self.initial[field] = price.amount

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("price_usd") and not cleaned.get("price_syp"):
            raise ValidationError(_("حدّد سعراً واحداً على الأقل (دولار أو ليرة)."))
        return cleaned

    def save(self, commit=True):
        plan = super().save(commit)
        from subscriptions.models import PlanPrice

        for cur, field in (("USD", "price_usd"), ("SYP", "price_syp")):
            value = self.cleaned_data.get(field)
            if value:
                PlanPrice.objects.update_or_create(plan=plan, currency=cur, defaults={"amount": value})
            else:
                PlanPrice.objects.filter(plan=plan, currency=cur).delete()
        return plan


class PaymentRequestForm(forms.Form):
    plan = forms.ModelChoiceField(queryset=Plan.objects.none(), label=_("الباقة"), widget=forms.Select(attrs={"class": "form-select"}))
    currency = forms.ChoiceField(choices=(), label=_("عملة الدفع"), widget=forms.Select(attrs={"class": "form-select"}))
    reference = forms.CharField(max_length=120, label=_("مرجع الدفع/الحوالة"), widget=forms.TextInput(attrs={"class": "form-control"}))
    note = forms.CharField(required=False, max_length=255, label=_("ملاحظة"), widget=forms.TextInput(attrs={"class": "form-control"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.choice_labels import translated_choices

        self.fields["plan"].queryset = Plan.objects.filter(is_active=True)
        self.fields["currency"].choices = translated_choices(Currency.choices)

    def clean(self):
        cleaned = super().clean()
        plan, cur = cleaned.get("plan"), cleaned.get("currency")
        if plan and cur and not plan.prices.filter(currency=cur).exists():
            self.add_error("currency", _("لا يوجد سعر لهذه الباقة بهذه العملة."))
        return cleaned
