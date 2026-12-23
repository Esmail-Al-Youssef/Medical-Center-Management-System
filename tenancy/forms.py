from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from core import permissions as perms
from core.models import Branch

User = get_user_model()


class AssistantForm(forms.Form):
    """مدير مساعد: فروع من مستشفى المدير الأساسي فقط، وصلاحيات إدارية بمنح صريح (لا شيء مفعّل افتراضياً)."""

    username = forms.CharField(label=_("اسم المستخدم"), max_length=150)
    first_name = forms.CharField(label=_("الاسم"), max_length=150)
    last_name = forms.CharField(label=_("الكنية"), max_length=150, required=False)
    email = forms.EmailField(label=_("البريد الإلكتروني"), required=False)
    password1 = forms.CharField(label=_("كلمة المرور المؤقتة"), widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}), required=False)
    password2 = forms.CharField(label=_("تأكيد كلمة المرور"), widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}), required=False)
    branches = forms.ModelMultipleChoiceField(label=_("الفروع المسموحة"), queryset=Branch.objects.none(), widget=forms.CheckboxSelectMultiple)
    features = forms.MultipleChoiceField(
        label=_("الصلاحيات الإدارية الممنوحة"), required=False, widget=forms.CheckboxSelectMultiple,
        choices=[], help_text=_("لا شيء مفعّل افتراضياً: امنح فقط ما يلزم."),
    )

    def __init__(self, *args, hospital, instance=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.hospital, self.instance = hospital, instance
        self.fields["branches"].queryset = Branch.objects.filter(hospital=hospital, is_active=True).order_by("-is_main", "name")
        self.fields["features"].choices = [(key, label) for key, label in perms.MANAGER_FEATURES]
        if instance is not None:
            self.fields["username"].disabled = True
            self.fields["password1"].help_text = _("اتركها فارغة للإبقاء على كلمة المرور الحالية.")
            self.initial.update(
                username=instance.username, first_name=instance.first_name, last_name=instance.last_name, email=instance.email,
                branches=list(instance.branches.filter(hospital=hospital).values_list("pk", flat=True)),
                features=list(instance.feature_access.filter(allowed=True).values_list("feature", flat=True)),
            )

    def clean_username(self):
        name = self.cleaned_data["username"].strip()
        if self.instance is None and User.objects.filter(username__iexact=name).exists():
            raise ValidationError(_("اسم المستخدم مستخدم مسبقاً."))
        return name

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if self.instance is None and not p1:
            self.add_error("password1", _("كلمة المرور مطلوبة."))
        if p1 or p2:
            if p1 != p2:
                self.add_error("password2", _("كلمتا المرور غير متطابقتين."))
            elif p1:
                try:
                    password_validation.validate_password(p1, self.instance)
                except ValidationError as error:
                    self.add_error("password1", error)
        return data
