"""
نماذج تطبيق billing: الفواتير وعناصرها والمدفوعات.

قاعدة إلزامية مطبَّقة حرفياً في هذا الملف: **كل قيمة مالية هي
Decimal، ولا يوجد float في أي مكان**، تطبيقاً لمتطلب "استخدام حسابات
دقيقة للأموال، مثل Decimal، بدلاً من الأعداد العشرية الثنائية غير
المناسبة" (docs/ARCHITECTURE.md). استخدام float للمال يُنتج
أخطاء تقريب صامتة قد تتراكم بمرور الوقت، وهذا غير مقبول في نظام مالي
حتى لو كان لمشروع تخرج.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum

from core.models import TimeStampedModel
from medical_records.models import Visit
from patients.models import Patient


class InvoiceStatus(models.TextChoices):
    UNPAID = "UNPAID", "غير مدفوعة"
    PARTIALLY_PAID = "PARTIALLY_PAID", "مدفوعة جزئياً"
    PAID = "PAID", "مدفوعة بالكامل"
    CANCELLED = "CANCELLED", "ملغاة"


class Invoice(TimeStampedModel):
    patient = models.ForeignKey(
        Patient, on_delete=models.PROTECT, related_name="invoices", verbose_name="المريض"
    )
    visit = models.ForeignKey(
        Visit, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices", verbose_name="الزيارة ذات الصلة"
    )
    status = models.CharField(
        max_length=20, choices=InvoiceStatus.choices, default=InvoiceStatus.UNPAID, verbose_name="حالة الفاتورة"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="invoices_created", verbose_name="أنشأها"
    )
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="invoices", verbose_name="الفرع"
    )

    class Meta:
        verbose_name = "فاتورة"
        verbose_name_plural = "الفواتير"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["patient", "status"])]

    def __str__(self):
        return f"فاتورة #{self.pk} — {self.patient} — {self.get_status_display()}"

    @property
    def total_amount(self) -> Decimal:
        """
        **لا يُخزَّن كحقل منفصل** — يُحسَب دائماً من مجموع عناصر
        الفاتورة الفعليين، لضمان عدم تعارض قيمة مخزَّنة مع العناصر
        الفعلية (مثال: لو أُضيف عنصر لاحقاً ونُسي تحديث total_amount
        يدوياً). التكلفة الحسابية البسيطة هنا (SUM على عدد عناصر
        محدود لكل فاتورة) أقل أهمية من ضمان الاتساق الدائم للبيانات.
        """
        result = self.items.aggregate(total=Sum(models.F("quantity") * models.F("unit_price")))
        return result["total"] or Decimal("0.00")

    @property
    def total_paid(self) -> Decimal:
        """مجموع الدفعات غير الملغاة فقط (is_voided=False) — دفعة مُلغاة لا تُحتسب ضمن المدفوع فعلياً."""
        result = self.payments.filter(is_voided=False).aggregate(total=Sum("amount"))
        return result["total"] or Decimal("0.00")

    @property
    def balance_due(self) -> Decimal:
        return self.total_amount - self.total_paid

    def refresh_status(self):
        """
        يُعيد حساب status بناءً على total_amount وtotal_paid الفعليين
        الآن، ويحفظه. يُستدعى صراحة من billing/views.py بعد كل عملية
        تضيف عنصراً أو دفعة — وليس تلقائياً في save()، لتفادي استعلامات
        SUM إضافية غير ضرورية عند كل حفظ عادي للفاتورة نفسها (مثل
        تعديل ملاحظة لا علاقة لها بالمبالغ).
        """
        if self.status == InvoiceStatus.CANCELLED:
            return  # فاتورة ملغاة تبقى ملغاة، لا تُعاد حسابتها تلقائياً
        total = self.total_amount
        paid = self.total_paid
        if paid <= Decimal("0.00"):
            new_status = InvoiceStatus.UNPAID
        elif paid >= total:
            new_status = InvoiceStatus.PAID
        else:
            new_status = InvoiceStatus.PARTIALLY_PAID
        if new_status != self.status:
            self.status = new_status
            self.save(update_fields=["status", "updated_at"])


class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items", verbose_name="الفاتورة")
    description = models.CharField(max_length=255, verbose_name="الوصف")
    quantity = models.PositiveIntegerField(default=1, verbose_name="الكمية")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="سعر الوحدة")
    source_key = models.CharField(max_length=120, unique=True, null=True, blank=True, verbose_name="مفتاح مصدر آلي")

    class Meta:
        verbose_name = "عنصر فاتورة"
        verbose_name_plural = "عناصر الفاتورة"

    def __str__(self):
        return f"{self.description} × {self.quantity}"

    @property
    def subtotal(self) -> Decimal:
        return self.unit_price * self.quantity


class PaymentMethod(models.TextChoices):
    CASH = "CASH", "نقداً"
    CARD = "CARD", "بطاقة"
    BANK_TRANSFER = "BANK_TRANSFER", "تحويل بنكي"
    INSURANCE = "INSURANCE", "تأمين"


class Payment(models.Model):
    """
    **لا حذف فعلي لأي دفعة مسجَّلة أبداً** — تطبيقاً حرفياً لقاعدة
    "عدم حذف المدفوعات المسجلة بطريقة تؤدي إلى فقدان الأثر المالي"
    (انظر docs/ARCHITECTURE.md). بدل الحذف، يُستخدم is_voided
    (إلغاء/تصحيح موثَّق مع سبب)، فتبقى الدفعة الأصلية موجودة دوماً
    في قاعدة البيانات للمراجعة، حتى لو أُلغي أثرها المالي.

    قرار تسمية: لم أستخدم core.SoftDeleteModel (الدورة 13) هنا رغم
    التشابه الظاهري، لأن "الإلغاء المالي الموثَّق بسبب" (Payment) له
    دلالة مختلفة عن "الحذف المنطقي العام" (is_deleted) — دفعة مُلغاة
    تبقى مرئية دوماً في سجلات الفاتورة كدليل تدقيق، بخلاف حذف منطقي
    عام قد يُخفي السجل من العرض الاعتيادي.
    """

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments", verbose_name="الفاتورة")
    amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="المبلغ")
    method = models.CharField(max_length=20, choices=PaymentMethod.choices, verbose_name="طريقة الدفع")
    # مفتاح اختياري للتوافق مع الاستدعاءات الداخلية القديمة، ومُرسل إلزامياً من نموذج التحصيل.
    # UNIQUE يمنع إعادة إنشاء الدفعة عند إعادة إرسال الطلب نفسه.
    idempotency_key = models.UUIDField(null=True, blank=True, unique=True, verbose_name="مفتاح منع تكرار الطلب")
    paid_at = models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الدفع")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="payments_recorded", verbose_name="سجَّلها"
    )

    is_voided = models.BooleanField(default=False, verbose_name="مُلغاة")
    voided_at = models.DateTimeField(null=True, blank=True, verbose_name="تاريخ الإلغاء")
    void_reason = models.CharField(max_length=255, blank=True, verbose_name="سبب الإلغاء")

    class Meta:
        verbose_name = "دفعة"
        verbose_name_plural = "الدفعات"
        ordering = ["-paid_at"]

    def __str__(self):
        voided_marker = " (ملغاة)" if self.is_voided else ""
        return f"دفعة {self.amount} — {self.invoice}{voided_marker}"
