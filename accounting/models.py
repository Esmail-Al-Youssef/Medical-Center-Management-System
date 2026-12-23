from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone
from core.models import TimeStampedModel


class CashSession(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "OPEN", "مفتوح"
        CLOSED = "CLOSED", "مغلق"

    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_sessions_opened")
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="cash_sessions_closed")
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    opening_balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(0)])
    closing_balance = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN, db_index=True)
    notes = models.TextField(blank=True)
    branch = models.ForeignKey(
        "core.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="cash_sessions", verbose_name="الفرع"
    )

    class Meta:
        ordering = ["-opened_at"]
        constraints = [models.UniqueConstraint(fields=["branch"], condition=models.Q(status="OPEN"), name="accounting_one_open_cash_session_per_branch")]
        verbose_name = "وردية صندوق"
        verbose_name_plural = "ورديات الصندوق"

    @property
    def expected_balance(self):
        incoming = self.movements.filter(direction=CashMovement.Direction.IN, is_voided=False).aggregate(v=Sum("amount"))["v"] or Decimal("0.00")
        outgoing = self.movements.filter(direction=CashMovement.Direction.OUT, is_voided=False).aggregate(v=Sum("amount"))["v"] or Decimal("0.00")
        return self.opening_balance + incoming - outgoing


class CashMovement(TimeStampedModel):
    class Direction(models.TextChoices):
        IN = "IN", "قبض"
        OUT = "OUT", "صرف"

    session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name="movements")
    direction = models.CharField(max_length=3, choices=Direction.choices)
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    description = models.CharField(max_length=255)
    payment = models.OneToOneField("billing.Payment", on_delete=models.PROTECT, null=True, blank=True, related_name="cash_movement")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_movements_recorded")
    is_voided = models.BooleanField(default=False)
    void_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "حركة صندوق"
        verbose_name_plural = "حركات الصندوق"


class Expense(TimeStampedModel):
    category = models.CharField(max_length=100)
    description = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    spent_at = models.DateTimeField(default=timezone.now, db_index=True)
    session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name="expenses")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="expenses_recorded")
    is_voided = models.BooleanField(default=False)
    void_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-spent_at"]
        verbose_name = "مصروف"
        verbose_name_plural = "المصروفات"


class SupplierBill(TimeStampedModel):
    """ذمة مورد تنشأ مرة واحدة عند استلام طلب شراء صيدلي."""
    class Status(models.TextChoices):
        OPEN = "OPEN", "غير مسددة"
        PARTIAL = "PARTIAL", "مسددة جزئياً"
        PAID = "PAID", "مسددة بالكامل"

    purchase_order = models.OneToOneField(
        "pharmacy.PurchaseOrder", on_delete=models.PROTECT,
        related_name="supplier_bill", verbose_name="طلب الشراء"
    )
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.OPEN, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "ذمة مورد"
        verbose_name_plural = "ذمم الموردين"

    @property
    def total_settled(self):
        value = self.settlements.aggregate(total=Sum("amount"))["total"]
        return value or Decimal("0.00")

    @property
    def balance_due(self):
        return self.total_amount - self.total_settled

    def refresh_status(self):
        settled = self.total_settled
        if settled >= self.total_amount:
            status = self.Status.PAID
        elif settled > 0:
            status = self.Status.PARTIAL
        else:
            status = self.Status.OPEN
        if status != self.status:
            self.status = status
            self.save(update_fields=["status", "updated_at"])


class SupplierSettlement(TimeStampedModel):
    """دفعة تسوية مرتبطة بحركة صرف فعلية في وردية الصندوق."""
    bill = models.ForeignKey(SupplierBill, on_delete=models.PROTECT, related_name="settlements", verbose_name="ذمة المورد")
    cash_movement = models.OneToOneField(CashMovement, on_delete=models.PROTECT, related_name="supplier_settlement", verbose_name="حركة الصندوق")
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="supplier_settlements_recorded")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "تسوية ذمة مورد"
        verbose_name_plural = "تسويات ذمم الموردين"
