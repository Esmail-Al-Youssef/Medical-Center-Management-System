from django.db import models


class TimeStampedModel(models.Model):
    """
    نموذج مجرد (Abstract Model) يوفّر حقلي created_at وupdated_at
    لكل نموذج يرثه في التطبيقات الأخرى، تفادياً لتكرار نفس الحقلين
    في كل نموذج (وفق سياسة جودة الكود: "تجنب التكرار").

    هذا النموذج abstract=True، أي أنه لا يُنشئ جدولاً خاصاً به في
    قاعدة البيانات؛ فقط يضيف الحقلين لأي نموذج يرثه.
    """

    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإنشاء")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="تاريخ آخر تعديل")

    class Meta:
        abstract = True


class SoftDeleteModel(models.Model):
    """
    نموذج مجرد اختياري للحذف الناعم (Soft Delete)، يُستخدم فقط من
    قِبل نماذج تتطلب صراحةً عدم الحذف الفعلي من قاعدة البيانات
    (وفق قاعدة سلامة البيانات: "عدم فقدان السجلات الطبية أو المالية
    الحساسة دون سياسة واضحة" في docs/ARCHITECTURE.md).
    لا يُستخدم تلقائياً من كل النماذج؛ كل تطبيق يقرر صراحة استخدامه
    من عدمه حسب حساسية بياناته، ويُسجَّل ذلك القرار في docs/ARCHITECTURE.md
    عند استخدامه فعلياً لأول مرة.
    """

    is_deleted = models.BooleanField(default=False, verbose_name="محذوف منطقياً")
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name="تاريخ الحذف المنطقي")

    class Meta:
        abstract = True



def clinic_logo_path(instance, filename):
    import os
    import uuid
    ext = os.path.splitext(filename)[1].lower()
    return f"branding/logo_{uuid.uuid4().hex}{ext}"


class ClinicProfile(models.Model):
    """هوية المركز (سجل وحيد pk=1): الاسم والشعار والتواصل. تُعدَّل من لوحة المدير وتظهر في الواجهة والمطبوعات."""

    name = models.CharField(max_length=120, blank=True, verbose_name="اسم المركز")
    name_en = models.CharField(max_length=120, blank=True, verbose_name="اسم المركز بالإنجليزية")
    phone = models.CharField(max_length=40, blank=True, verbose_name="هاتف المركز")
    address = models.CharField(max_length=250, blank=True, verbose_name="عنوان المركز")
    footer_note = models.CharField(max_length=250, blank=True, verbose_name="ملاحظة أسفل المطبوعات")
    logo = models.FileField(upload_to=clinic_logo_path, blank=True, verbose_name="الشعار")
    branch = models.OneToOneField(
        "core.Branch", null=True, blank=True, on_delete=models.CASCADE, related_name="profile", verbose_name="الفرع"
    )

    class Meta:
        verbose_name = "هوية المركز"
        verbose_name_plural = "هوية المركز"

    def __str__(self):
        return self.name or "Clinic"

    @classmethod
    def load(cls, branch=None):
        """هوية فرع محدد (الرئيسي افتراضياً). تُنشأ عند أول طلب باسم الفرع."""
        from .branches import main_branch

        branch = branch or main_branch()
        obj = cls.objects.filter(branch=branch).first()
        if obj:
            return obj
        if branch.is_main:
            legacy = cls.objects.filter(branch__isnull=True).order_by("pk").first()
            if legacy:
                legacy.branch = branch
                legacy.save()
                return legacy
            return cls.objects.create(branch=branch)
        return cls.objects.create(branch=branch, name=branch.name, name_en=branch.name_en, phone=branch.phone, address=branch.address)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        from django.core.cache import cache
        cache.delete(f"mcms-clinic-profile-{self.branch_id or 0}")


class RoleModuleAccess(TimeStampedModel):
    """تخصيص وصول دور وظيفي إلى وحدة (يتجاوز الافتراضي): allowed=True منح، False منع. لا صف = السلوك الافتراضي."""

    role = models.CharField(max_length=30, verbose_name="الدور")
    module = models.CharField(max_length=30, verbose_name="الوحدة")
    allowed = models.BooleanField(verbose_name="مسموح")
    branch = models.ForeignKey(
        "core.Branch", null=True, blank=True, on_delete=models.CASCADE, related_name="module_access", verbose_name="الفرع"
    )

    class Meta:
        verbose_name = "صلاحية وحدة لدور"
        verbose_name_plural = "صلاحيات الوحدات"
        constraints = [
            models.UniqueConstraint(fields=["branch", "role", "module"], name="uniq_branch_role_module_access"),
        ]

    def __str__(self):
        return f"{self.role}:{self.module}={'allow' if self.allowed else 'deny'}"


SYRIA_GOVERNORATES = [
    ("DAMASCUS", "دمشق"),
    ("RIF_DIMASHQ", "ريف دمشق"),
    ("ALEPPO", "حلب"),
    ("HOMS", "حمص"),
    ("HAMA", "حماة"),
    ("LATAKIA", "اللاذقية"),
    ("TARTUS", "طرطوس"),
    ("IDLIB", "إدلب"),
    ("DARAA", "درعا"),
    ("SUWAYDA", "السويداء"),
    ("QUNEITRA", "القنيطرة"),
    ("DEIR_EZZOR", "دير الزور"),
    ("RAQQA", "الرقة"),
    ("HASAKAH", "الحسكة"),
]


class Hospital(TimeStampedModel):
    """
    المستشفى = المستأجر (Tenant) في المنصة. يملك فروعاً داخلية (Branch) فقط، والعزل الصارم
    يكون بين المستشفيات. المرحلة 1: الكيان وربط الفروع به؛ الإلزام (NOT NULL) والعزل لاحقاً.
    """

    name = models.CharField(max_length=150, unique=True, verbose_name="اسم المستشفى")
    name_en = models.CharField(max_length=150, blank=True, verbose_name="الاسم بالإنجليزية")
    governorate = models.CharField(max_length=20, blank=True, choices=SYRIA_GOVERNORATES, verbose_name="المحافظة")
    address = models.CharField(max_length=255, blank=True, verbose_name="العنوان")
    phone = models.CharField(max_length=40, blank=True, verbose_name="الهاتف")
    is_active = models.BooleanField(default=True, verbose_name="نشط")

    class Meta:
        ordering = ["name"]
        verbose_name = "مستشفى"
        verbose_name_plural = "المستشفيات"

    def __str__(self):
        from django.utils import translation

        if self.name_en and translation.get_language() and translation.get_language().startswith("en"):
            return self.name_en
        return self.name


class Branch(TimeStampedModel):
    """فرع من فروع المركز. فرع رئيسي واحد دائماً؛ التعطيل بدل الحذف للحفاظ على سجلات الفرع."""

    name = models.CharField(max_length=120, verbose_name="اسم الفرع")
    name_en = models.CharField(max_length=120, blank=True, verbose_name="الاسم بالإنجليزية")
    governorate = models.CharField(max_length=20, blank=True, choices=SYRIA_GOVERNORATES, verbose_name="المحافظة")
    address = models.CharField(max_length=255, blank=True, verbose_name="العنوان")
    phone = models.CharField(max_length=40, blank=True, verbose_name="الهاتف")
    is_active = models.BooleanField(default=True, verbose_name="نشط")
    is_main = models.BooleanField(default=False, verbose_name="الفرع الرئيسي")
    hospital = models.ForeignKey(
        "core.Hospital",
        on_delete=models.PROTECT,
        related_name="branches",
        verbose_name="المستشفى",
    )

    class Meta:
        ordering = ["-is_main", "name"]
        verbose_name = "فرع"
        verbose_name_plural = "الفروع"
        constraints = [
            # فرع رئيسي واحد لكل مستشفى (كان واحداً على مستوى القاعدة كلها قبل تعدد المستشفيات).
            models.UniqueConstraint(fields=["hospital"], condition=models.Q(is_main=True), name="core_single_main_branch_per_hospital"),
            # اسم الفرع فريد داخل المستشفى (لا عالمياً: لكل مستشفى فرعه الرئيسي باسمه).
            models.UniqueConstraint(fields=["hospital", "name"], name="core_branch_unique_name_per_hospital"),
        ]

    def __str__(self):
        from django.utils import translation

        if self.name_en and translation.get_language() and translation.get_language().startswith("en"):
            return self.name_en
        return self.name

    def save(self, *args, **kwargs):
        # لا ربط تخميني: المستشفى يُحدَّد صراحةً دائماً (القيد NOT NULL يرفض الغياب على مستوى القاعدة أيضاً).
        if self.hospital_id is None:
            raise ValueError("لا يمكن حفظ فرع بلا مستشفى: حدّد المستشفى صراحةً.")
        super().save(*args, **kwargs)
