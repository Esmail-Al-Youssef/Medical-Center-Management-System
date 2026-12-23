"""
نموذج تطبيق patients: ملف المريض.

يعتمد فقط على core (TimeStampedModel) وaccounts (settings.AUTH_USER_MODEL
لحقل created_by)، تماشياً مع سلسلة الاعتماديات في docs/ARCHITECTURE.md.
لا يستورد من departments أو appointments أو ما بعدهما.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from core.models import TimeStampedModel


class PatientIdentity(TimeStampedModel):
    """
    هوية الشخص عبر المستشفيات (المرحلة 4). ملف المريض (Patient) يبقى ملكاً لمستشفاه، والهوية هي الرابط
    الاختياري بين ملفاته في مستشفيات مختلفة. لا دمج تلقائي بالتشابه أبداً: الربط فعل صريح مسجَّل.
    مريض بلا رقم وطني (طفل/وثائق ناقصة) تبقى له هوية بلا رقم وطني.
    """

    identity_number = models.CharField(max_length=20, unique=True, blank=True, editable=False, verbose_name="رقم الهوية الموحّدة")
    full_name = models.CharField(max_length=150, verbose_name="الاسم الكامل")
    mother_name = models.CharField(max_length=150, blank=True, verbose_name="اسم الأم")
    birth_date = models.DateField(verbose_name="تاريخ الميلاد")
    gender = models.CharField(max_length=10, verbose_name="الجنس")
    national_id = models.CharField(max_length=15, null=True, blank=True, verbose_name="الرقم الوطني")

    class Meta:
        verbose_name = "هوية مريض"
        verbose_name_plural = "هويات المرضى"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} ({self.identity_number or '—'})"

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        if not self.national_id:
            self.national_id = None
        super().save(*args, **kwargs)
        if is_new and not self.identity_number:
            self.identity_number = f"UID-{self.pk:08d}"
            super().save(update_fields=["identity_number"])


class Patient(TimeStampedModel):
    """
    ملف المريض. medical_number يُولَّد تلقائياً وبشكل فريد عند أول
    حفظ، ولا يُدخله المستخدم يدوياً (تفادياً لتكرار بشري محتمل).

    آلية التوليد (موثَّقة هنا بوضوح لأنها قرار تقني مهم): نعتمد على
    المفتاح الأساسي (pk) الذي تضمنه قاعدة البيانات نفسها بشكل فريد
    وذري (atomic) عبر تسلسل (sequence) داخلي، بدل توليد رقم عشوائي
    قد يتصادم نادراً، أو عدّاد يدوي عرضة لحالات السباق (race
    conditions) عند الحجز المتزامن. الحفظ يتم على خطوتين: حفظ أولي
    للحصول على pk، ثم تحديث medical_number استناداً إليه وحفظ ثانٍ
    محصور بهذا الحقل فقط (update_fields) لتفادي إعادة كتابة بقية
    الحقول دون داع.
    """

    class Gender(models.TextChoices):
        MALE = "MALE", "ذكر"
        FEMALE = "FEMALE", "أنثى"

    medical_number = models.CharField(
        max_length=20,
        unique=True,
        blank=True,  # يُولَّد تلقائياً في save()، فارغ مسموح به مؤقتاً فقط قبل الحفظ الأول
        verbose_name="الرقم الطبي",
        help_text="يُولَّد تلقائياً عند إنشاء المريض ولا يمكن تعديله يدوياً.",
    )
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="patients", verbose_name="الفرع"
    )
    known_branches = models.ManyToManyField(
        "core.Branch", blank=True, related_name="known_patients", verbose_name="فروع أخرى تتابع المريض"
    )
    hospital = models.ForeignKey(
        "core.Hospital", on_delete=models.PROTECT, null=True, blank=True, related_name="patients", verbose_name="المستشفى"
    )
    identity = models.ForeignKey(
        PatientIdentity, on_delete=models.PROTECT, null=True, blank=True, related_name="patient_files",
        verbose_name="الهوية الموحّدة",
    )
    national_id = models.CharField(
        max_length=15,
        null=True,
        blank=True,
        verbose_name="الرقم الوطني",
        help_text="فريد على مستوى كل الفروع؛ يمنع تسجيل المريض مرتين.",
    )
    full_name = models.CharField(max_length=150, verbose_name="الاسم الكامل")
    mother_name = models.CharField(max_length=150, blank=True, verbose_name="اسم الأم")
    birth_date = models.DateField(verbose_name="تاريخ الميلاد")
    gender = models.CharField(max_length=10, choices=Gender.choices, verbose_name="الجنس")
    phone = models.CharField(max_length=20, verbose_name="رقم الهاتف")
    address = models.TextField(blank=True, verbose_name="العنوان")
    allergies = models.TextField(blank=True, verbose_name="الحساسية الدوائية والغذائية")
    chronic_conditions = models.TextField(blank=True, verbose_name="الأمراض المزمنة")

    emergency_contact_name = models.CharField(
        max_length=150, blank=True, verbose_name="اسم جهة اتصال الطوارئ"
    )
    emergency_contact_phone = models.CharField(
        max_length=20, blank=True, verbose_name="هاتف جهة اتصال الطوارئ"
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="patient_profile",
        verbose_name="حساب بوابة المريض",
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="patients_registered",
        verbose_name="سجَّله",
        help_text="المستخدم (غالباً موظف الاستقبال) الذي سجَّل هذا المريض في النظام.",
    )

    class Meta:
        verbose_name = "مريض"
        verbose_name_plural = "المرضى"
        ordering = ["-created_at"]
        indexes = [
            # فهرس على full_name وphone لتسريع البحث الشائع (متطلب
            # صريح: "البحث والتصفية" في docs/ARCHITECTURE.md
            # المرحلة الخامسة)، دون الاعتماد فقط على تفرد medical_number.
            models.Index(fields=["full_name"]),
            models.Index(fields=["phone"]),
        ]
        constraints = [
            # الرقم الوطني فريد داخل المستشفى الواحد (كان فريداً على مستوى القاعدة قبل تعدد المستشفيات).
            models.UniqueConstraint(
                fields=["hospital", "national_id"], condition=models.Q(national_id__isnull=False),
                name="patients_national_id_unique_per_hospital",
            ),
            models.CheckConstraint(condition=models.Q(hospital__isnull=False), name="patients_patient_hospital_required"),
        ]

    def __str__(self):
        return f"{self.full_name} ({self.medical_number or 'بدون رقم بعد'})"

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        if not self.national_id:
            self.national_id = None  # الفراغ يُخزَّن NULL كي لا يتعارض مع التفرد
        if self.hospital_id is None:
            if self.branch_id is None:
                from core.branches import stamp_branch

                stamp_branch(Patient, self)  # نفس منطق الختم، لنعرف المستشفى قبل الحفظ
            if self.branch_id is not None:
                self.hospital_id = self.branch.hospital_id
        if self.hospital_id is None:
            raise ValidationError("لا يُحفظ مريض بلا مستشفى (لا يُخمَّن المستشفى).")
        if self.branch_id is not None and self.branch.hospital_id != self.hospital_id:
            raise ValidationError("فرع المريض يجب أن يتبع مستشفاه.")
        super().save(*args, **kwargs)
        if is_new and not self.medical_number:
            # تنسيق الرقم الطبي: MC- + السنة الحالية + pk مبطَّن بالأصفار
            # إلى 6 خانات، مثال: MC-2026-000042. الاعتماد على self.pk
            # (الذي صار متاحاً الآن بعد الحفظ الأول) يضمن التفرد فعلياً
            # لأن pk نفسه فريد وذري من قاعدة البيانات.
            self.medical_number = f"MC-{self.created_at.year}-{self.pk:06d}"
            super().save(update_fields=["medical_number"])
        if is_new and self.identity_id is None:
            # هوية مستقلة لكل ملف جديد؛ لا ربط بهوية موجودة إلا بفعل صريح (services.link_identity).
            identity = PatientIdentity.objects.create(
                full_name=self.full_name, mother_name=self.mother_name, birth_date=self.birth_date,
                gender=self.gender, national_id=self.national_id,
            )
            self.identity = identity
            super().save(update_fields=["identity"])

    @classmethod
    def find_possible_duplicates(cls, full_name, birth_date, phone=None, mother_name=None, hospital=None):
        """
        يبحث عن مرضى محتملين مكررين بناءً على تطابق الاسم الكامل
        وتاريخ الميلاد (وربما الهاتف)، لاستخدامه في forms.py/views.py
        لاحقاً عند تسجيل مريض جديد — تطبيق لمتطلب "منع التكرار غير
        المقصود للمرضى" (docs/ARCHITECTURE.md).
        هذه دالة مساعدة فقط؛ القرار النهائي (رفض أم تحذير أم سماح)
        يُترك لمنطق العرض (view) الذي يستخدمها.
        """
        base = cls.objects.filter(hospital=hospital) if hospital is not None else cls.objects.all()
        queryset = base.filter(full_name__iexact=full_name, birth_date=birth_date)
        if phone:
            queryset = queryset | base.filter(phone=phone)
        if mother_name:
            queryset = queryset | base.filter(full_name__iexact=full_name, mother_name__iexact=mother_name)
        return queryset.distinct()
