from django.conf import settings
from django.core.validators import MinValueValidator
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.branches import catalog_manager
from core.models import TimeStampedModel


class Supplier(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="suppliers", verbose_name="الفرع"
    )
    name = models.CharField(max_length=180, verbose_name="اسم المورد")
    contact_person = models.CharField(max_length=160, blank=True, verbose_name="جهة الاتصال")
    phone = models.CharField(max_length=30, blank=True, verbose_name="الهاتف")
    email = models.EmailField(blank=True, verbose_name="البريد الإلكتروني")
    address = models.TextField(blank=True, verbose_name="العنوان")
    is_active = models.BooleanField(default=True, db_index=True, verbose_name="فعال")
    notes = models.TextField(blank=True, verbose_name="ملاحظات")

    class Meta:
        ordering = ["name"]
        verbose_name = "مورد"
        verbose_name_plural = "الموردون"
        constraints = [models.UniqueConstraint(fields=["branch", "name"], name="uniq_supplier_branch_name")]

    def __str__(self):
        return self.name


class Medication(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="medications", verbose_name="الفرع"
    )
    code = models.CharField(max_length=40, verbose_name="رمز الدواء")
    name = models.CharField(max_length=180, db_index=True, verbose_name="اسم الدواء")
    generic_name = models.CharField(max_length=180, blank=True, verbose_name="الاسم العلمي")
    dosage_form = models.CharField(max_length=80, blank=True, verbose_name="الشكل الصيدلاني")
    strength = models.CharField(max_length=80, blank=True, verbose_name="التركيز")
    unit = models.CharField(max_length=40, default="وحدة", verbose_name="وحدة الصرف")
    reorder_level = models.PositiveIntegerField(default=0, verbose_name="حد إعادة الطلب")
    sale_price = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)], verbose_name="سعر البيع للمريض")
    is_active = models.BooleanField(default=True, db_index=True, verbose_name="فعال")

    objects = catalog_manager()

    class Meta:
        ordering = ["name"]
        verbose_name = "دواء"
        verbose_name_plural = "دليل الأدوية"
        constraints = [models.UniqueConstraint(fields=["branch", "code"], name="uniq_medication_branch_code")]

    def __str__(self):
        return f"{self.name} {self.strength}".strip()

    @property
    def available_quantity(self):
        from core.branches import scope_current

        return scope_current(self.batches.filter(expiry_date__gt=timezone.localdate(), quantity__gt=0)).aggregate(
            total=models.Sum("quantity")
        )["total"] or 0

    @property
    def needs_reorder(self):
        return self.available_quantity <= self.reorder_level


class StockBatch(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="stock_batches", verbose_name="الفرع"
    )
    medication = models.ForeignKey(Medication, on_delete=models.PROTECT, related_name="batches", verbose_name="الدواء")
    batch_number = models.CharField(max_length=80, verbose_name="رقم التشغيلة")
    expiry_date = models.DateField(db_index=True, verbose_name="تاريخ الانتهاء")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(0)], verbose_name="الكمية المتبقية")
    purchase_unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0, validators=[MinValueValidator(0)], verbose_name="تكلفة الوحدة")
    supplier_name = models.CharField(max_length=180, blank=True, verbose_name="المورد")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, null=True, blank=True, related_name="stock_batches", verbose_name="المورد المسجل")

    class Meta:
        ordering = ["expiry_date", "id"]
        constraints = [models.UniqueConstraint(fields=["branch", "medication", "batch_number"], name="pharmacy_branch_med_batch_unique")]
        indexes = [models.Index(fields=["medication", "expiry_date"], name="pharm_med_exp_idx")]
        verbose_name = "تشغيلة مخزون"
        verbose_name_plural = "تشغيلات المخزون"

    def __str__(self):
        return f"{self.medication} - {self.batch_number}"


class PurchaseOrder(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="purchase_orders", verbose_name="الفرع"
    )
    class Status(models.TextChoices):
        DRAFT = "DRAFT", "مسودة"
        RECEIVED = "RECEIVED", "مستلمة بالكامل"
        CANCELLED = "CANCELLED", "ملغاة"

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_orders", verbose_name="المورد")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True, verbose_name="الحالة")
    notes = models.TextField(blank=True, verbose_name="ملاحظات")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pharmacy_purchase_orders", verbose_name="أنشأها")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="pharmacy_purchase_orders_received", verbose_name="استلمها")
    received_at = models.DateTimeField(null=True, blank=True, verbose_name="تاريخ الاستلام")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "طلب شراء صيدلي"
        verbose_name_plural = "طلبات الشراء الصيدلية"

    def __str__(self):
        return f"طلب شراء #{self.pk} - {self.supplier}"


class PurchaseOrderItem(TimeStampedModel):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="items", verbose_name="طلب الشراء")
    medication = models.ForeignKey(Medication, on_delete=models.PROTECT, related_name="purchase_order_items", verbose_name="الدواء")
    batch_number = models.CharField(max_length=80, verbose_name="رقم التشغيلة")
    expiry_date = models.DateField(verbose_name="تاريخ الانتهاء")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)], verbose_name="الكمية")
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)], verbose_name="تكلفة الوحدة")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "medication"], name="pharm_po_med_unique")]
        verbose_name = "بند طلب شراء"
        verbose_name_plural = "بنود طلب الشراء"

    @property
    def line_total(self):
        return self.quantity * self.unit_cost


class Prescription(TimeStampedModel):
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="prescriptions", verbose_name="الفرع"
    )
    class Status(models.TextChoices):
        OPEN = "OPEN", "قيد الصرف"
        PARTIAL = "PARTIAL", "مصروفة جزئياً"
        DISPENSED = "DISPENSED", "مصروفة بالكامل"
        CANCELLED = "CANCELLED", "ملغاة"

    patient = models.ForeignKey("patients.Patient", on_delete=models.PROTECT, related_name="prescriptions", verbose_name="المريض")
    visit = models.ForeignKey("medical_records.Visit", on_delete=models.PROTECT, related_name="prescriptions", null=True, blank=True, verbose_name="الزيارة")
    prescribed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="prescriptions_written", verbose_name="الطبيب الواصف")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN, db_index=True, verbose_name="الحالة")
    notes = models.TextField(blank=True, verbose_name="ملاحظات")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "وصفة طبية"
        verbose_name_plural = "الوصفات الطبية"

    def __str__(self):
        return f"وصفة #{self.pk} - {self.patient}"


class PrescriptionItem(TimeStampedModel):
    prescription = models.ForeignKey(Prescription, on_delete=models.PROTECT, related_name="items", verbose_name="الوصفة")
    medication = models.ForeignKey(Medication, on_delete=models.PROTECT, related_name="prescription_items", verbose_name="الدواء")
    dose = models.CharField(max_length=120, verbose_name="الجرعة")
    route = models.CharField(max_length=80, blank=True, verbose_name="طريقة الاستخدام")
    frequency = models.CharField(max_length=120, verbose_name="التكرار")
    duration = models.CharField(max_length=80, verbose_name="المدة")
    quantity_prescribed = models.PositiveIntegerField(validators=[MinValueValidator(1)], verbose_name="الكمية المطلوبة")
    quantity_dispensed = models.PositiveIntegerField(default=0, verbose_name="الكمية المصروفة")
    instructions = models.TextField(blank=True, verbose_name="تعليمات")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["prescription", "medication"], name="pharmacy_prescription_med_unique")]
        verbose_name = "بند وصفة"
        verbose_name_plural = "بنود الوصفة"

    @property
    def remaining_quantity(self):
        return self.quantity_prescribed - self.quantity_dispensed


class DispenseRecord(TimeStampedModel):
    prescription_item = models.ForeignKey(PrescriptionItem, on_delete=models.PROTECT, related_name="dispenses", verbose_name="بند الوصفة")
    batch = models.ForeignKey(StockBatch, on_delete=models.PROTECT, related_name="dispenses", verbose_name="التشغيلة")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)], verbose_name="الكمية المصروفة")
    dispensed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pharmacy_dispenses", verbose_name="الصيدلي")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "عملية صرف"
        verbose_name_plural = "عمليات الصرف"


class StockMovementQuerySet(models.QuerySet):
    """Block ordinary ORM mutation paths for the append-only stock ledger."""
    def update(self, **kwargs):
        raise ValidationError("سجل حركات المخزون غير قابل للتعديل؛ سجّل حركة تصحيحية معتمدة بدلاً من تغيير السجل.")

    def delete(self):
        raise ValidationError("سجل حركات المخزون غير قابل للحذف.")


class StockMovement(TimeStampedModel):
    """Append-only trace of stock quantities changed through pharmacy services."""
    objects = StockMovementQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if self.pk and type(self).objects.filter(pk=self.pk).exists():
            raise ValidationError("سجل حركات المخزون غير قابل للتعديل؛ أنشئ حركة تصحيحية بدلاً من ذلك.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("سجل حركات المخزون غير قابل للحذف.")
    class MovementType(models.TextChoices):
        OPENING = "OPENING", "رصيد افتتاحي عند تفعيل سجل الحركة"
        RECEIPT = "RECEIPT", "استلام مباشر"
        PURCHASE_RECEIPT = "PURCHASE_RECEIPT", "استلام طلب شراء"
        DISPENSE = "DISPENSE", "صرف دوائي"

    class Direction(models.TextChoices):
        IN = "IN", "إدخال"
        OUT = "OUT", "إخراج"

    batch = models.ForeignKey(StockBatch, on_delete=models.PROTECT, related_name="movements", verbose_name="التشغيلة")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices, verbose_name="نوع الحركة")
    direction = models.CharField(max_length=3, choices=Direction.choices, verbose_name="الاتجاه")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)], verbose_name="الكمية")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="pharmacy_stock_movements", verbose_name="سجلها")
    dispense_record = models.OneToOneField(DispenseRecord, on_delete=models.PROTECT, null=True, blank=True, related_name="stock_movement", verbose_name="عملية الصرف")
    purchase_order_item = models.OneToOneField(PurchaseOrderItem, on_delete=models.PROTECT, null=True, blank=True, related_name="stock_movement", verbose_name="بند طلب الشراء")

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "حركة مخزون"
        verbose_name_plural = "حركات المخزون"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(movement_type="DISPENSE", direction="OUT", dispense_record__isnull=False, purchase_order_item__isnull=True)
                    | models.Q(movement_type="PURCHASE_RECEIPT", direction="IN", dispense_record__isnull=True, purchase_order_item__isnull=False)
                    | models.Q(movement_type__in=["OPENING", "RECEIPT"], direction="IN", dispense_record__isnull=True, purchase_order_item__isnull=True)
                ),
                name="pharm_stock_move_valid_source",
            ),
        ]

    def __str__(self):
        return f"{self.get_direction_display()} {self.quantity} - {self.batch}"



class DrugInteraction(TimeStampedModel):
    """تداخل دوائي معروف بين مادتين فعّالتين (بالاسم العلمي، حروف صغيرة). قائمة مرجعية يراجعها الصيدلي وتُوسَّع من لوحة الإدارة."""

    class Severity(models.TextChoices):
        MAJOR = "MAJOR", "شديد"
        MODERATE = "MODERATE", "متوسط"
        MINOR = "MINOR", "خفيف"

    drug_a = models.CharField(max_length=120, verbose_name="المادة الأولى")
    drug_b = models.CharField(max_length=120, verbose_name="المادة الثانية")
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.MAJOR, verbose_name="الشدة")
    note = models.CharField(max_length=300, blank=True, verbose_name="الأثر والتوصية")

    class Meta:
        verbose_name = "تداخل دوائي"
        verbose_name_plural = "التداخلات الدوائية"
        constraints = [models.UniqueConstraint(fields=["drug_a", "drug_b"], name="drug_interaction_pair_unique")]

    def save(self, *args, **kwargs):
        a, b = sorted([self.drug_a.strip().lower(), self.drug_b.strip().lower()])
        self.drug_a, self.drug_b = a, b
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.drug_a} + {self.drug_b}"
