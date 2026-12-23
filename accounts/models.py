"""
نموذج المستخدم المخصص (Custom User Model).

قرار معماري مهم (مسجَّل في docs/ARCHITECTURE.md): نستخدم
AbstractUser الممتد من Django (وليس AbstractBaseUser من الصفر)،
مع حقل role إضافي، لأن AbstractUser يوفّر فعلياً كل ما نحتاجه
(username، password، first_name، last_name، email، is_staff،
is_active، تاريخ الانضمام) دون إعادة اختراعه، بينما يبقى role
هو الإضافة الوحيدة الضرورية لتمييز الأدوار الوظيفية في النظام.

تحذير حرج (موثَّق أيضاً في docs/ARCHITECTURE.md المرحلة 3): هذا الملف
يجب أن يكون أول نموذج تُنشأ له migration في المشروع بالكامل، قبل
أي migration من أي تطبيق آخر، لأن AUTH_USER_MODEL = "accounts.User"
محدَّد مسبقاً في config/settings/base.py (الدورة 7). محاولة تشغيل
migrate قبل إنشاء migration هذا النموذج أولاً ستفشل فعلياً عند
التشغيل الحقيقي — وهذا سيُختبر فعلياً من قِبل المستخدم لاحقاً
(BLOCKED هنا لعدم توفر Django).
"""
import os
import uuid

from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db import models


class UserRole(models.TextChoices):
    """
    الأدوار الوظيفية المعتمدة في docs/ARCHITECTURE.md.
    استخدام TextChoices (وليس IntegerChoices) متعمد: القيم المخزَّنة
    في قاعدة البيانات نصية وقابلة للقراءة مباشرة عند فحص البيانات
    يدوياً (مثلاً عبر psql)، وهذا يسهّل التصحيح والمراجعة اليدوية
    في مشروع تخرج يحتاج شفافية أثناء التطوير.
    """

    ADMIN = "ADMIN", "مدير النظام"
    RECEPTIONIST = "RECEPTIONIST", "موظف الاستقبال"
    DOCTOR = "DOCTOR", "الطبيب"
    NURSE = "NURSE", "الممرض"
    FOLLOWUP_STAFF = "FOLLOWUP_STAFF", "موظف المتابعة"
    ACCOUNTANT = "ACCOUNTANT", "المحاسب"
    PATIENT = "PATIENT", "المريض"
    LAB_TECHNICIAN = "LAB_TECHNICIAN", "فني المختبر"
    PHARMACIST = "PHARMACIST", "الصيدلي"
    RADIOLOGY_TECHNICIAN = "RADIOLOGY_TECHNICIAN", "فني الأشعة"


def avatar_upload_path(instance, filename):
    """مسار حفظ الصورة الشخصية: اسم عشوائي فريد (يمنع التخمين وتعارض الكاش)، والامتداد مُتحقَّق منه في النموذج."""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    return f"avatars/u{instance.pk or 0}_{uuid.uuid4().hex}{ext}"


class MedicalCenterUserManager(DjangoUserManager):
    """User manager enforcing explicit staff roles and a safe admin role."""
    # Runtime-only behavior; do not serialize this manager into migration state.
    use_in_migrations = False

    def create_user(self, username, email=None, password=None, **extra_fields):
        role = extra_fields.get("role")
        if not role:
            raise ValueError("يجب تحديد role صراحةً عند إنشاء مستخدم عادي.")
        if role not in UserRole.values:
            raise ValueError(f"الدور الوظيفي غير صالح: {role}")

        # A normal account is never allowed to acquire Django administration
        # privileges through manager kwargs. Application role ADMIN is a
        # separate authorization concept and does not imply is_staff or
        # is_superuser. Callers attempting to elevate privileges fail closed.
        if bool(extra_fields.get("is_staff")):
            raise ValueError("لا يمكن إنشاء مستخدم عادي بصلاحية is_staff=True.")
        if bool(extra_fields.get("is_superuser")):
            raise ValueError("لا يمكن إنشاء مستخدم عادي بصلاحية is_superuser=True.")
        extra_fields["is_staff"] = False
        extra_fields["is_superuser"] = False
        return super().create_user(username, email=email, password=password, **extra_fields)

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        requested_role = extra_fields.get("role", UserRole.ADMIN)
        if requested_role != UserRole.ADMIN:
            raise ValueError("يجب أن يكون دور superuser هو ADMIN.")
        extra_fields["role"] = UserRole.ADMIN
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        extra_fields["is_active"] = True
        return super().create_superuser(username, email=email, password=password, **extra_fields)


class User(AbstractUser):
    """
    المستخدم المخصص لكل النظام. الربط الفعلي بسجل Doctor أو Patient
    (عند الحاجة لبيانات إضافية خاصة بكل دور) يتم عبر OneToOneField
    من نماذج departments.Doctor وpatients.Patient تُشير إلى هذا
    النموذج — وليس العكس، لتفادي اعتماد accounts على تطبيقات أعلى
    في سلسلة الاعتماديات (وفق قاعدة اتجاه الاعتماديات في
    docs/ARCHITECTURE.md).
    """

    objects = MedicalCenterUserManager()
    REQUIRED_FIELDS = ["email"]

    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        verbose_name="الدور الوظيفي",
        help_text="يحدد صلاحيات المستخدم ضمن النظام وفق مصفوفة الصلاحيات المعتمدة.",
    )

    # حقل هاتف اختياري موحّد؛ لا يُستخدم كاسم مستخدم (username يبقى
    # هو المعرِّف الأساسي لتسجيل الدخول، وفق إعدادات Django القياسية).
    phone_number = models.CharField(
        max_length=20,
        blank=True,
        verbose_name="رقم الهاتف",
    )

    # التحقق بخطوتين (TOTP) اختياري لكل مستخدم؛ يُفرض على أدوار محددة عبر MCMS_REQUIRE_2FA_ROLES. انظر accounts/totp.py.
    totp_secret = models.CharField(max_length=64, blank=True, verbose_name="مفتاح التحقق بخطوتين")
    totp_recovery = models.TextField(blank=True, verbose_name="رموز استرداد التحقق بخطوتين (مجزّأة)")
    totp_enabled = models.BooleanField(default=False, verbose_name="التحقق بخطوتين مفعّل")

    is_branch_manager = models.BooleanField(
        default=False,
        verbose_name="مدير فرع",
        help_text="مدير فرع: يرى بيانات فرعه فقط ويدير موظفيه، ولا يصل لإعدادات المركز العامة.",
    )

    # سلة المحذوفات: حذف ناعم (الحساب يُعطَّل ويُؤرشف) ولا يُحذف فعلياً إلا بقرار مالك المنصة.
    deleted_at = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name="تاريخ النقل للسلة")
    deleted_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", verbose_name="نُقل للسلة بواسطة"
    )

    branches = models.ManyToManyField(
        "core.Branch",
        blank=True,
        related_name="staff",
        verbose_name="الفروع المسموحة",
        help_text="الفروع المعيّنة صراحةً ضمن مستشفى المستخدم فقط. بلا تعيين لا يصل الموظف لأي فرع.",
    )

    # صورة شخصية اختيارية. لا تُقدَّم من /media/ العام؛ تُعرض عبر accounts:avatar (للمسجَّلين فقط).
    avatar = models.FileField(
        upload_to=avatar_upload_path,
        blank=True,
        verbose_name="الصورة الشخصية",
        help_text="صورة اختيارية تظهر في الشريط العلوي (JPG أو PNG أو WebP حتى 2 ميغابايت).",
    )

    # يُضبط من مدير النظام (accounts/password_admin.py)؛ يُمسح عند تغيير المستخدم كلمة مروره بنفسه.
    must_change_password = models.BooleanField(
        default=False,
        verbose_name="إلزام تغيير كلمة المرور",
        help_text="عند التفعيل يُحوَّل المستخدم إلى صفحة تغيير كلمة المرور ولا يستطيع استخدام النظام قبل تغييرها.",
    )

    class Meta:
        verbose_name = "مستخدم"
        verbose_name_plural = "المستخدمون"

    def __str__(self):
        full_name = self.get_full_name()
        return f"{full_name or self.username} ({self.get_role_display()})"

    def get_role_display(self):
        if self.role == UserRole.ADMIN and self.is_branch_manager:
            return "مدير فرع"
        try:
            return UserRole(self.role).label
        except ValueError:
            return self.role

    @property
    def is_doctor(self):
        return self.role == UserRole.DOCTOR

    @property
    def is_receptionist(self):
        return self.role == UserRole.RECEPTIONIST

    @property
    def is_patient_role(self):
        # اسم is_patient_role (وليس is_patient) لتفادي أي التباس
        # مستقبلي مع نموذج patients.Patient نفسه إن احتاج النظام
        # خاصية بنفس الاسم هناك.
        return self.role == UserRole.PATIENT



class PasswordResetOTP(models.Model):
    """One-time password-reset challenge; the OTP itself is never stored."""
    user = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="password_reset_otps"
    )
    code_hash = models.CharField(max_length=256)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    request_ip_hash = models.CharField(max_length=64, blank=True, db_index=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("user", "created_at"), name="accounts_otp_user_created_idx"),
            models.Index(fields=("request_ip_hash", "created_at"), name="accounts_otp_ip_created_idx"),
        ]

    def __str__(self):
        return f"Password reset challenge for user #{self.user_id}"


class PasswordAdminEvent(models.Model):
    """Append-only audit trail for administrator password operations.

    Never stores passwords, hashes, or generated secrets. Usernames are
    snapshotted so the trail stays readable if an account is later removed,
    and the same table backs the throttling of administrator re-authentication.
    """

    class Action(models.TextChoices):
        SET_PASSWORD = "SET_PASSWORD", "تعيين كلمة مرور"
        GENERATE_PASSWORD = "GENERATE_PASSWORD", "توليد كلمة مرور مؤقتة"
        FORCE_CHANGE_ON = "FORCE_CHANGE_ON", "إلزام تغيير كلمة المرور"
        FORCE_CHANGE_OFF = "FORCE_CHANGE_OFF", "إلغاء إلزام تغيير كلمة المرور"
        END_SESSIONS = "END_SESSIONS", "إنهاء جلسات المستخدم"
        REAUTH_FAILED = "REAUTH_FAILED", "فشل تأكيد كلمة مرور المدير"
        RATE_LIMITED = "RATE_LIMITED", "حجب مؤقت بسبب كثرة المحاولات"
        DENIED = "DENIED", "محاولة غير مصرّح بها"

    actor = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="password_admin_actions"
    )
    target = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="password_admin_events"
    )
    actor_username = models.CharField(max_length=150, blank=True)
    target_username = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=24, choices=Action.choices)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    details = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("actor", "action", "created_at"), name="accounts_pwevt_actor_idx"),
            models.Index(fields=("target", "created_at"), name="accounts_pwevt_target_idx"),
        ]

    def __str__(self):
        return f"{self.get_action_display()} — {self.target_username or '-'} ({self.created_at:%Y-%m-%d %H:%M})"


class ManagerAccess(models.Model):
    """ما يمنعه مدير النظام عن مدير فرع محدد (لا صف = مسموح). المفاتيح في core.permissions.MANAGER_FEATURES."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="feature_access")
    feature = models.CharField(max_length=30)
    allowed = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "feature"), name="uniq_manager_feature_access"),
        ]

    def __str__(self):
        return f"{self.user_id}:{self.feature}={'allow' if self.allowed else 'deny'}"
