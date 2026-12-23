"""
نماذج (Forms) تطبيق accounts: تسجيل الدخول، إنشاء مستخدم من قِبل
المدير (وليس تسجيلاً ذاتياً عاماً — هذا نظام داخلي لمركز طبي، لا
يوجد "إنشاء حساب" عام لأي زائر، وفق منطق العمل الطبيعي لهذا النوع
من الأنظمة)، وتغيير كلمة المرور.
"""
import os

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, SetPasswordForm, UserCreationForm
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from core.choice_labels import translated_choices

from django.utils.translation import gettext

from .models import User, UserRole

# حسابات طاقم المركز فقط؛ حسابات المرضى لا تُنشأ من شاشة إدارة الموظفين.
STAFF_ROLE_CHOICES = tuple(choice for choice in UserRole.choices if choice[0] != UserRole.PATIENT)


class LoginForm(AuthenticationForm):
    """
    نموذج تسجيل الدخول. نرث من AuthenticationForm الأصلي لـDjango
    للاحتفاظ بكل التحقق الأمني المدمج (مقارنة كلمة المرور المشفَّرة،
    التحقق من is_active، إلخ)، مع تخصيص واجهة الحقول فقط لتناسب
    Bootstrap 5 وتبدو بالعربية.
    """

    username = forms.CharField(
        label=_("اسم المستخدم"),
        widget=forms.TextInput(attrs={"class": "form-control", "autofocus": True, "placeholder": _("أدخل اسم المستخدم"), "autocomplete": "username"}),
    )
    password = forms.CharField(
        label=_("كلمة المرور"),
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": _("أدخل كلمة المرور"), "autocomplete": "current-password"}),
    )

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": _("اسم المستخدم أو كلمة المرور غير صحيحة."),
        "inactive": _("هذا الحساب غير مفعَّل. راجع مدير النظام."),
    }


class ClearForcedPasswordChangeMixin:
    """بعد أن يعيّن المستخدم كلمة مروره بنفسه يزول إلزام التغيير الذي فرضه المدير."""

    def save(self, commit=True):
        self.user.must_change_password = False
        return super().save(commit=commit)


class StaffSetPasswordForm(ClearForcedPasswordChangeMixin, SetPasswordForm):
    """نموذج تعيين كلمة مرور جديدة بعد التحقق من رمز الاستعادة، بنفس تنسيق باقي نماذج accounts."""

    new_password1 = forms.CharField(
        label=_("كلمة المرور الجديدة"),
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": _("كلمة المرور الجديدة"), "autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label=_("تأكيد كلمة المرور الجديدة"),
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": _("أعد كتابة كلمة المرور"), "autocomplete": "new-password"}),
    )


class StaffPasswordChangeForm(ClearForcedPasswordChangeMixin, PasswordChangeForm):
    """تغيير كلمة المرور لمستخدم مسجَّل دخوله ويعرف كلمة مروره الحالية، بتنسيق عربي وBootstrap 5."""

    old_password = forms.CharField(
        label=_("كلمة المرور الحالية"),
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": _("كلمة المرور الحالية"), "autocomplete": "current-password", "autofocus": True}),
    )
    new_password1 = forms.CharField(
        label=_("كلمة المرور الجديدة"),
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": _("كلمة المرور الجديدة"), "autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label=_("تأكيد كلمة المرور الجديدة"),
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": _("أعد كتابة كلمة المرور"), "autocomplete": "new-password"}),
    )

    def clean(self):
        cleaned = super().clean()
        old, new = cleaned.get("old_password"), cleaned.get("new_password1")
        if getattr(self.user, "must_change_password", False) and old and new and old == new:
            self.add_error("new_password1", _("يجب أن تختلف كلمة المرور الجديدة عن كلمة المرور المؤقتة."))
        return cleaned


def _setup_branches_field(form):
    """حقل الفروع المسموحة: يظهر فقط عند وجود أكثر من فرع نشط."""
    from core.models import Branch

    if "branches" not in form.fields:
        return
    actor = getattr(form, "actor", None)
    if actor is not None and _is_branch_manager(actor):
        # المدير (أساسي/مساعد) يعيّن موظفيه على فروع من فروعه هو فقط، باختيار صريح (لا «كل الفروع» تلقائياً).
        field = form.fields["branches"]
        field.widget = forms.CheckboxSelectMultiple()
        field.queryset = actor.branches.filter(is_active=True)
        field.required = False
        return
    active = Branch.objects.filter(is_active=True)
    if active.count() <= 1:
        del form.fields["branches"]
        return
    field = form.fields["branches"]
    # الأداة أولاً ثم queryset: تعيين queryset هو الذي يملأ خيارات الأداة، وتبديل الأداة بعده كان يفرّغ القائمة.
    field.widget = forms.CheckboxSelectMultiple()
    field.queryset = active
    field.required = False


BRANCH_MANAGER_CHOICE = "BRANCH_MANAGER"
ASSISTANT_MANAGER_CHOICE = "ASSISTANT_MANAGER"


class HospitalSelect(forms.Select):
    """قائمة المشافي مع وسم المحافظة على كل خيار ليفلترها mc-hospital-picker.js."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        instance = getattr(value, "instance", None)
        if instance is not None:
            option["attrs"]["data-gov"] = instance.governorate
        return option


def _is_system_admin(user):
    """مدير النظام الأساسي (وليس مدير فرع)."""
    if user is None:
        return False
    if getattr(user, "is_superuser", False):
        return True
    return getattr(user, "role", None) == UserRole.ADMIN and not getattr(user, "is_branch_manager", False)


def _is_primary_manager(user):
    """المدير الأساسي لمستشفى (عضويته PRIMARY)."""
    if not _is_branch_manager(user):
        return False
    from tenancy.models import HospitalMembership, MembershipRole

    return HospitalMembership.objects.filter(user=user, role=MembershipRole.PRIMARY).exists()


def _is_branch_manager(user):
    return bool(user is not None and getattr(user, "role", None) == UserRole.ADMIN and getattr(user, "is_branch_manager", False) and not getattr(user, "is_superuser", False))


class UniquePhoneMixin:
    """رقم الهاتف يجب ألا يتكرر بين الحسابات لأنه وسيلة الاستعادة عبر SMS."""

    def clean_phone_number(self):
        from .phone import phone_in_use

        phone = (self.cleaned_data.get("phone_number") or "").strip()
        if phone and phone_in_use(phone, exclude_pk=getattr(self.instance, "pk", None)):
            raise ValidationError(_("رقم الهاتف مستخدم لحساب آخر."))
        return phone


class BranchStaffMixin:
    """دور «مدير فرع» (للمدير الأساسي فقط) وإسناد الفروع: مدير الفرع ينشئ موظفين لفرعه حصراً."""

    _branch_manager_selected = False
    _assistant_selected = False

    def _prepare_roles(self, actor):
        from core.models import Branch

        choices = list(STAFF_ROLE_CHOICES)
        # مدير نظام واحد فقط: لا يظهر خيار «مدير النظام» لأحد (يبقى فقط لحساب قديم موجود أصلاً).
        legacy_admin = bool(
            self.instance and self.instance.pk and self.instance.role == UserRole.ADMIN and not self.instance.is_branch_manager
        )
        if not legacy_admin:
            choices = [c for c in choices if c[0] != UserRole.ADMIN]
        if _is_system_admin(actor) or actor is None:
            choices.insert(1, (BRANCH_MANAGER_CHOICE, "مدير فرع"))
        # المديرون المساعدون يُنشَؤون من واجهتهم المخصصة للمدير الأساسي (tenancy:assistant_*) بفروع وصلاحيات صريحة، لا من نموذج الموظفين.
        if self.instance and self.instance.pk and getattr(self.instance, "is_superuser", False):
            choices = [c for c in choices if c[0] not in (BRANCH_MANAGER_CHOICE, ASSISTANT_MANAGER_CHOICE)]  # المالك لا يتحول لمدير فرع
        self.fields["role"].choices = translated_choices(tuple(choices))
        if self.instance and self.instance.pk and getattr(self.instance, "is_branch_manager", False) and self.instance.role == UserRole.ADMIN:
            self.initial["role"] = BRANCH_MANAGER_CHOICE
        fixed = bool(self.instance and self.instance.pk and (self.instance.is_superuser or self.instance.is_branch_manager))
        if (_is_system_admin(actor) or actor is None) and not (self.instance and self.instance.pk):
            from core.models import SYRIA_GOVERNORATES

            self.fields["governorate"] = forms.ChoiceField(
                required=False, label=_("المحافظة"),
                choices=[("", "---------")] + [(k, gettext(v)) for k, v in SYRIA_GOVERNORATES],
                help_text=_("لمدير المستشفى فقط: اختر المحافظة ثم المستشفى (تُضاف المستشفيات من صفحة «المشافي والمحافظات»)."),
                widget=forms.Select(attrs={"class": "form-select"}),
            )
            self.fields["hospital"] = forms.ModelChoiceField(
                required=False, label=_("المشفى"), queryset=self._free_hospitals(),
                widget=HospitalSelect(attrs={"class": "form-select"}),
            )
        # مدير النظام ومدير الفرع حسابان ثابتان: لا يتغير دورهما ولا مشفاهما.
        if fixed:
            for name in ("role", "branches"):
                self.fields.pop(name, None)
        # لا أحد يغيّر دوره أو تفعيله أو فروعه بنفسه من هذه الصفحة.
        if actor is not None and self.instance and self.instance.pk == getattr(actor, "pk", None):
            for name in ("role", "is_active", "branches"):
                self.fields.pop(name, None)

    @staticmethod
    def _free_hospitals():
        """المستشفيات النشطة التي لا يوجد لها مدير أساسي بعد (لكل مستشفى مدير أساسي واحد فقط)."""
        from core.models import Hospital

        return Hospital.objects.filter(is_active=True).exclude(memberships__role="PRIMARY").order_by("governorate", "name")

    def _role_value(self, role):
        """يحوّل الاختيار الشكلي «مدير فرع» إلى ADMIN مع العلم، بعد التحقق من صلاحية المنفّذ."""
        self._branch_manager_selected = False
        self._assistant_selected = False
        if role == ASSISTANT_MANAGER_CHOICE:
            if not _is_primary_manager(self.actor):
                raise ValidationError(_("لا تملك صلاحية إنشاء مدير مساعد."))
            if self.instance and self.instance.pk:
                raise ValidationError(_("لا يمكن تحويل حساب موجود إلى مدير مساعد؛ أنشئ حساباً جديداً."))
            self._branch_manager_selected = True
            self._assistant_selected = True
            return UserRole.ADMIN
        if role == BRANCH_MANAGER_CHOICE:
            if not _is_system_admin(self.actor):
                raise ValidationError(_("لا تملك صلاحية إنشاء مدير فرع."))
            if self.instance and self.instance.pk:
                raise ValidationError(_("لا يمكن تحويل حساب موجود إلى مدير فرع؛ أنشئ حساب مدير فرع جديداً."))
            self._branch_manager_selected = True
            return UserRole.ADMIN
        return role

    def clean(self):
        cleaned = super().clean()
        hospital = cleaned.get("hospital")
        if self._branch_manager_selected and not self._assistant_selected:
            if not hospital:
                self.add_error("hospital", _("اختر المستشفى الذي سيديره المدير الأساسي."))
        elif hospital:
            self.add_error("hospital", _("المستشفى يُحدَّد مع دور مدير مستشفى فقط."))
        branches = cleaned.get("branches")
        if "branches" in self.fields and not branches and cleaned.get("role") != UserRole.ADMIN:
            self.add_error("branches", _("اختر فرعاً واحداً على الأقل للموظف."))
        if branches and len({b.hospital_id for b in branches}) > 1:
            self.add_error("branches", _("لا يمكن تعيين موظف على فروع تتبع مستشفيات مختلفة."))
        return cleaned

    def _reject_second_system_admin(self, role):
        """يمنع إنشاء مدير نظام ثانٍ: ADMIN الحقيقي يبقى لحساب واحد فقط."""
        if role == UserRole.ADMIN and not self._branch_manager_selected:
            keeps = bool(
                self.instance and self.instance.pk and self.instance.role == UserRole.ADMIN and not self.instance.is_branch_manager
            )
            if not keeps:
                raise ValidationError(_("لا يمكن إنشاء مدير نظام ثانٍ: يوجد مدير نظام واحد فقط."))

    def _apply_branch_flags(self, user):
        if "role" not in self.fields:
            return  # تعديل الشخص لحسابه: لا يتغير الدور ولا علامة مدير الفرع
        user.is_branch_manager = bool(
            self._branch_manager_selected and user.role == UserRole.ADMIN and not user.is_superuser
        )

    def _ensure_membership(self, user):
        """يُنشئ عضوية المستشفى **قبل** تعيين الفروع: حارس قاعدة البيانات يرفض أي فرع لمستخدم بلا عضوية
        (في الوضع الآمن لا تُنشأ العضوية تلقائياً، فكان الحفظ يفشل بـ 500 ويترك حساباً ناقصاً)."""
        from core.branches import main_branch
        from tenancy.models import HospitalMembership, MembershipRole

        self._fallback_branch = None
        hospital = getattr(self, "cleaned_data", {}).get("hospital")
        chosen = list(self.cleaned_data.get("branches") or [])
        if _is_branch_manager(self.actor):
            own = HospitalMembership.objects.filter(user=self.actor).select_related("hospital").first()
            if own is None:
                return
            if self._assistant_selected:
                raise ValidationError(_("المدير المساعد يُنشأ من واجهة المديرين المساعدين."))
            HospitalMembership.objects.update_or_create(user=user, defaults={"hospital": own.hospital, "role": MembershipRole.STAFF})
        elif user.is_branch_manager and hospital:
            HospitalMembership.objects.update_or_create(user=user, defaults={"hospital": hospital, "role": MembershipRole.PRIMARY})
        elif "role" in self.fields and not user.is_branch_manager:
            target = chosen[0].hospital if chosen else None
            if target is None and "branches" not in self.fields:
                self._fallback_branch = main_branch()  # يرفع NoMainBranch إن لم يوجد: لا إنشاء ولا تخمين
                target = self._fallback_branch.hospital
            if target is not None:
                HospitalMembership.objects.update_or_create(user=user, defaults={"hospital": target, "role": MembershipRole.STAFF})

    def _finish_branches(self, user):
        """بعد وجود العضوية: يضبط الفروع النهائية (اختيار صريح لمدير الفرع؛ كل فروع المستشفى لمديره الأساسي)."""
        from core.models import Branch
        from tenancy.models import HospitalMembership

        hospital = getattr(self, "cleaned_data", {}).get("hospital")
        if _is_branch_manager(self.actor):
            own = HospitalMembership.objects.filter(user=self.actor).select_related("hospital").first()
            if own is None:
                return
            chosen = [b for b in (self.cleaned_data.get("branches") or []) if b.hospital_id == own.hospital_id]
            user.branches.set(chosen)  # اختيار صريح من فروع المدير فقط؛ لا منح تلقائي لكل الفروع
        elif user.is_branch_manager and hospital:
            user.branches.set(Branch.objects.filter(hospital=hospital, is_active=True))
        elif self._fallback_branch is not None:
            user.branches.set([self._fallback_branch])

    def save(self, commit=True):
        from django.db import transaction

        user = super().save(commit=False)
        self._apply_branch_flags(user)
        if commit:
            with transaction.atomic():  # لا حساب نصف منشأ إن فشل أي خطوة
                user.save()
                self._ensure_membership(user)
                self._save_m2m()
                self._finish_branches(user)
        else:
            original = self.save_m2m

            def save_m2m():
                with transaction.atomic():
                    self._ensure_membership(user)
                    original()
                    self._finish_branches(user)

            self.save_m2m = save_m2m
        return user


class StaffCreationForm(UniquePhoneMixin, BranchStaffMixin, UserCreationForm):
    """
    نموذج إنشاء مستخدم جديد (موظف/طبيب/إلخ) من قِبل مدير النظام فقط
    (التحقق من أن منشئ الطلب هو ADMIN يتم في views.py عبر
    core.mixins.RoleRequiredMixin، وليس هنا في الفورم — فصل واضح بين
    التحقق من المدخلات والتحقق من الصلاحيات).
    """

    def __init__(self, *args, actor=None, **kwargs):
        self.actor = actor
        super().__init__(*args, **kwargs)
        _setup_branches_field(self)
        self._prepare_roles(actor)

    role = forms.ChoiceField(
        choices=translated_choices(STAFF_ROLE_CHOICES),
        label=_("الدور الوظيفي"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone_number", "role", "branches")
        labels = {
            "username": _("اسم المستخدم"),
            "first_name": _("الاسم الأول"),
            "last_name": _("اسم العائلة"),
            "email": _("البريد الإلكتروني"),
            "phone_number": _("رقم الهاتف"),
            "role": _("الدور الوظيفي"),
            "is_active": _("نشط"),
        }
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone_number": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean_role(self):
        role = self._role_value(self.cleaned_data["role"])
        self._reject_second_system_admin(role)
        valid_roles = {choice[0] for choice in STAFF_ROLE_CHOICES}
        if role not in valid_roles:
            raise ValidationError(_("الدور الوظيفي المحدَّد غير صالح."))
        if role == UserRole.ADMIN and not (
            self.actor is not None and (
                _is_system_admin(self.actor)
            )
        ):
            raise ValidationError(_("لا تملك صلاحية إنشاء حساب بدور مدير النظام."))
        return role


class StaffUpdateForm(UniquePhoneMixin, BranchStaffMixin, forms.ModelForm):
    """تعديل بيانات الموظف دون إعادة تعيين كلمة المرور أو تغييرها."""
    def __init__(self, *args, actor=None, **kwargs):
        self.actor = actor
        super().__init__(*args, **kwargs)
        _setup_branches_field(self)
        self._prepare_roles(actor)

    role = forms.ChoiceField(
        choices=translated_choices(STAFF_ROLE_CHOICES),
        label=_("الدور الوظيفي"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone_number", "role", "is_active", "branches")
        labels = {
            "username": _("اسم المستخدم"),
            "first_name": _("الاسم الأول"),
            "last_name": _("اسم العائلة"),
            "email": _("البريد الإلكتروني"),
            "phone_number": _("رقم الهاتف"),
            "role": _("الدور الوظيفي"),
            "is_active": _("نشط"),
        }
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "phone_number": forms.TextInput(attrs={"class": "form-control"}),
            "is_active": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def clean_role(self):
        role = self._role_value(self.cleaned_data["role"])
        self._reject_second_system_admin(role)
        if role not in {choice[0] for choice in STAFF_ROLE_CHOICES}:
            raise ValidationError(_("الدور الوظيفي المحدد غير صالح."))
        if role == UserRole.ADMIN and not (
            self.actor is not None and (
                _is_system_admin(self.actor)
            )
        ):
            raise ValidationError(_("لا تملك صلاحية منح دور مدير النظام."))
        return role



class PasswordResetOTPRequestForm(forms.Form):
    phone = forms.CharField(
        label=_("رقم الهاتف"),
        max_length=20,
        widget=forms.TextInput(attrs={
            "class": "form-control", "placeholder": _("رقم الهاتف المسجّل لحسابك"), "dir": "ltr",
            "autocomplete": "tel", "inputmode": "tel", "autofocus": True,
        }),
    )


class PasswordResetOTPVerifyForm(forms.Form):
    code = forms.RegexField(
        regex=r"^\d{6}$",
        label=_("رمز التحقق"),
        error_messages={"invalid": _("أدخل رمز التحقق المكوّن من 6 أرقام.")},
        widget=forms.TextInput(attrs={
            "class": "form-control", "inputmode": "numeric", "autocomplete": "one-time-code",
            "maxlength": "6", "pattern": "[0-9]{6}", "placeholder": "••••••",
        }),
    )


class AdminReauthForm(forms.Form):
    """تأكيد هوية المدير بكلمة مروره الحالية قبل أي إجراء على كلمة مرور غيره."""

    admin_password = forms.CharField(
        label=_("كلمة مرور المدير الحالية"),
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "current-password"}),
    )

    def __init__(self, *args, actor=None, **kwargs):
        self.actor = actor
        self.reauth_failed = False
        super().__init__(*args, **kwargs)

    def clean_admin_password(self):
        raw = self.cleaned_data["admin_password"]
        if self.actor is None or not self.actor.check_password(raw):
            self.reauth_failed = True
            raise ValidationError(_("كلمة مرور المدير غير صحيحة."), code="reauth_failed")
        return raw


class AdminSetPasswordForm(AdminReauthForm):
    """تعيين كلمة مرور جديدة لمستخدم؛ تُطبَّق عليها مدققات AUTH_PASSWORD_VALIDATORS."""

    field_order = ("new_password1", "new_password2", "must_change", "admin_password")

    new_password1 = forms.CharField(
        label=_("كلمة المرور الجديدة"),
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
    )
    new_password2 = forms.CharField(
        label=_("تأكيد كلمة المرور الجديدة"),
        strip=False,
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
    )
    must_change = forms.BooleanField(
        required=False,
        initial=True,
        label=_("إلزام المستخدم بتغييرها عند أول دخول"),
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    def __init__(self, *args, target=None, **kwargs):
        self.target = target
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        first, second = cleaned.get("new_password1"), cleaned.get("new_password2")
        if first and second:
            if first != second:
                self.add_error("new_password2", _("كلمتا المرور غير متطابقتين."))
            else:
                try:
                    password_validation.validate_password(first, self.target)
                except ValidationError as error:
                    self.add_error("new_password1", error)
        return cleaned


AVATAR_MAX_BYTES = 2 * 1024 * 1024
AVATAR_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")


def _looks_like_image(ext, head):
    """فحص بصمة الملف (لا Pillow): يمنع رفع ملف بامتداد صورة ومحتوى آخر."""
    if ext in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return False


class AvatarForm(forms.Form):
    """رفع الصورة الشخصية أو إزالتها (اختيارية). JPG/PNG/WebP فقط وحتى 2 ميغابايت؛ لا SVG."""

    avatar = forms.FileField(
        required=False,
        label=_("الصورة الشخصية"),
        widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp", "class": "form-control"}),
    )
    remove = forms.BooleanField(required=False, label=_("إزالة الصورة الحالية"))

    def clean_avatar(self):
        upload = self.cleaned_data.get("avatar")
        if not upload:
            return None
        ext = os.path.splitext(upload.name)[1].lower()
        if ext not in AVATAR_EXTENSIONS:
            raise ValidationError(_("امتداد الملف غير مدعوم. المسموح: JPG أو PNG أو WebP."))
        if upload.size > AVATAR_MAX_BYTES:
            raise ValidationError(_("حجم الصورة كبير. الحد الأقصى 2 ميغابايت."))
        head = upload.read(16)
        upload.seek(0)
        if not _looks_like_image(ext, head):
            raise ValidationError(_("الملف ليس صورة صالحة."))
        return upload

    def clean(self):
        cleaned = super().clean()
        if not self.errors and not cleaned.get("avatar") and not cleaned.get("remove"):
            raise ValidationError(_("اختر صورة أولاً أو فعّل إزالة الصورة الحالية."))
        return cleaned
