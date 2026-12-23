"""
الاشتراكات (المرحلة 5).

- الحالة تُشتق من التواريخ (لا مهمة مجدولة): تجربة 14 يوماً مرة واحدة لكل مستشفى، ثم فعّال حتى نهاية المدة،
  ثم سماح 7 أيام، ثم قراءة فقط (البيانات محفوظة، الكتابة ممنوعة).
- الدفع يدوي: معلّق ← مؤكَّد/مرفوض، يؤكده مالك المنصة فقط، ولا يمدّد الاشتراك مرتين.
- الأسعار بالدولار والليرة السورية كلٌّ بسعره المستقل، بلا تحويل تلقائي. لا حدود تجارية مضمَّنة في الكود.
- سجل الأحداث للإضافة فقط.
"""
import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from core.models import TimeStampedModel

TRIAL_DAYS = 14
GRACE_DAYS = 7


class PlanPeriod(models.TextChoices):
    MONTHLY = "MONTHLY", "شهري"
    YEARLY = "YEARLY", "سنوي"


class Currency(models.TextChoices):
    USD = "USD", "دولار أمريكي"
    SYP = "SYP", "ليرة سورية"


class Plan(TimeStampedModel):
    name = models.CharField(max_length=120, verbose_name="اسم الباقة")
    period = models.CharField(max_length=10, choices=PlanPeriod.choices, verbose_name="دورة الاشتراك")
    description = models.CharField(max_length=255, blank=True, verbose_name="الوصف")
    is_active = models.BooleanField(default=True, verbose_name="فعّالة")

    class Meta:
        ordering = ["name"]
        verbose_name = "باقة"
        verbose_name_plural = "الباقات"

    def __str__(self):
        return self.name

    @property
    def days(self):
        """مدة الباقة بالأيام من التهيئة (MCMS_PLAN_DAYS_*). لا قيمة افتراضية: السياسة التجارية غير معتمدة؛ None = غير معرّفة."""
        key = "MCMS_PLAN_DAYS_YEARLY" if self.period == PlanPeriod.YEARLY else "MCMS_PLAN_DAYS_MONTHLY"
        value = getattr(settings, key, None)
        try:
            value = int(value) if value not in (None, "") else None
        except (TypeError, ValueError):
            value = None
        return value if value and value > 0 else None


class PlanPrice(TimeStampedModel):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="prices", verbose_name="الباقة")
    currency = models.CharField(max_length=3, choices=Currency.choices, verbose_name="العملة")
    amount = models.DecimalField(max_digits=14, decimal_places=2, verbose_name="السعر")

    class Meta:
        verbose_name = "سعر باقة"
        verbose_name_plural = "أسعار الباقات"
        constraints = [
            models.UniqueConstraint(fields=["plan", "currency"], name="subscriptions_one_price_per_currency"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="subscriptions_price_non_negative"),
        ]

    def __str__(self):
        return f"{self.plan} — {self.amount} {self.currency}"


class State:
    TRIAL = "TRIAL"
    ACTIVE = "ACTIVE"
    GRACE = "GRACE"
    READ_ONLY = "READ_ONLY"

    LABELS = {TRIAL: "تجربة مجانية", ACTIVE: "فعّال", GRACE: "فترة سماح", READ_ONLY: "قراءة فقط"}


class Subscription(TimeStampedModel):
    hospital = models.OneToOneField("core.Hospital", on_delete=models.PROTECT, related_name="subscription", verbose_name="المستشفى")
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT, related_name="subscriptions", verbose_name="الباقة")
    trial_started_at = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="بداية التجربة")
    paid_until = models.DateTimeField(null=True, blank=True, verbose_name="مدفوع حتى")
    suspended = models.BooleanField(default=False, verbose_name="موقوف يدوياً")
    needs_review = models.BooleanField(default=False, verbose_name="بحاجة لمراجعة المالك")

    class Meta:
        verbose_name = "اشتراك"
        verbose_name_plural = "الاشتراكات"

    def __str__(self):
        return f"{self.hospital} — {self.state()}"

    @property
    def trial_ends_at(self):
        return self.trial_started_at + datetime.timedelta(days=TRIAL_DAYS) if self.trial_started_at else None

    def state(self, now=None):
        now = now or timezone.now()
        if self.suspended:
            return State.READ_ONLY
        if self.needs_review:  # أولوية صريحة: لا تجربة ولا مدفوع ولا سماح حتى يتصرف المالك صراحةً
            return State.READ_ONLY
        if self.paid_until and now <= self.paid_until:
            return State.ACTIVE
        if self.paid_until and now <= self.paid_until + datetime.timedelta(days=GRACE_DAYS):
            return State.GRACE
        if not self.paid_until and self.trial_ends_at and now <= self.trial_ends_at:
            return State.TRIAL
        if self.paid_until is None and self.trial_ends_at and now <= self.trial_ends_at + datetime.timedelta(days=GRACE_DAYS):
            return State.GRACE
        return State.READ_ONLY

    def is_read_only(self, now=None):
        return self.state(now) == State.READ_ONLY

    def start_trial(self, actor=None):
        """تجربة واحدة فقط لكل مستشفى؛ أي محاولة ثانية مرفوضة."""
        with transaction.atomic():
            locked = Subscription.objects.select_for_update().get(pk=self.pk)
            if locked.trial_started_at is not None:
                raise ValidationError("استُخدمت التجربة المجانية لهذا المستشفى من قبل.")
            locked.trial_started_at = timezone.now()
            locked.needs_review = False
            locked.save(update_fields=["trial_started_at", "needs_review", "updated_at"])
            SubscriptionEvent.record(locked.hospital, "TRIAL_STARTED", actor, f"{TRIAL_DAYS} يوماً")
            self.trial_started_at = locked.trial_started_at
        return self


class PaymentStatus(models.TextChoices):
    PENDING = "PENDING", "معلّقة"
    CONFIRMED = "CONFIRMED", "مؤكَّدة"
    REJECTED = "REJECTED", "مرفوضة"


class SubscriptionPayment(TimeStampedModel):
    subscription = models.ForeignKey(Subscription, on_delete=models.PROTECT, related_name="payments", verbose_name="الاشتراك")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="payments", verbose_name="الباقة")
    currency = models.CharField(max_length=3, choices=Currency.choices, verbose_name="العملة")
    amount = models.DecimalField(max_digits=14, decimal_places=2, verbose_name="المبلغ")
    reference = models.CharField(max_length=120, blank=True, verbose_name="مرجع الدفع")
    note = models.CharField(max_length=255, blank=True, verbose_name="ملاحظة")
    status = models.CharField(max_length=10, choices=PaymentStatus.choices, default=PaymentStatus.PENDING, verbose_name="الحالة")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False)
    decided_at = models.DateTimeField(null=True, blank=True, editable=False)
    extended_to = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="مُدِّد حتى")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "دفعة اشتراك"
        verbose_name_plural = "دفعات الاشتراكات"
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="subscriptions_payment_positive")]

    def __str__(self):
        return f"{self.subscription.hospital} {self.amount} {self.currency} ({self.status})"

    def confirm(self, actor, days=None):
        """تأكيد من مالك المنصة فقط، مرة واحدة: يُمدَّد الاشتراك من نهاية المدة الحالية (أو الآن إن انتهت).
        المدة: عدد أيام يدخله المالك صراحةً، وإلا القيمة المهيّأة للباقة؛ ولا قيمة افتراضية: بدونهما يُرفض التأكيد."""
        from core.branches import user_is_branch_admin

        if not user_is_branch_admin(actor):
            raise PermissionError("تأكيد الدفعات لمالك المنصة فقط.")
        with transaction.atomic():
            payment = SubscriptionPayment.objects.select_for_update().select_related("subscription", "plan").get(pk=self.pk)
            if payment.status != PaymentStatus.PENDING:
                raise ValidationError("هذه الدفعة سُوِّيت من قبل ولا يمكن تأكيدها مجدداً.")
            source = "مدخلة من المالك"
            if days in (None, ""):
                days, source = payment.plan.days, "مهيّأة للباقة"
            try:
                days = int(days)
            except (TypeError, ValueError):
                days = 0
            if days <= 0 or days > 3660:
                raise ValidationError("مدة الاشتراك غير معتمدة: أدخل عدد الأيام صراحةً (1–3660) أو هيّئ مدة الباقة.")
            sub = Subscription.objects.select_for_update().get(pk=payment.subscription_id)
            now = timezone.now()
            base = sub.paid_until if sub.paid_until and sub.paid_until > now else now
            sub.paid_until = base + datetime.timedelta(days=days)
            sub.plan = payment.plan
            sub.needs_review = False
            sub.save(update_fields=["paid_until", "plan", "needs_review", "updated_at"])
            payment.status = PaymentStatus.CONFIRMED
            payment.decided_by, payment.decided_at, payment.extended_to = actor, now, sub.paid_until
            payment.save(update_fields=["status", "decided_by", "decided_at", "extended_to", "updated_at"])
            SubscriptionEvent.record(sub.hospital, "PAYMENT_CONFIRMED", actor, f"#{payment.pk} حتى {sub.paid_until:%Y-%m-%d} ({days} يوماً، {source})")
        self.refresh_from_db()
        return self

    def reject(self, actor, note=""):
        from core.branches import user_is_branch_admin

        if not user_is_branch_admin(actor):
            raise PermissionError("رفض الدفعات لمالك المنصة فقط.")
        with transaction.atomic():
            payment = SubscriptionPayment.objects.select_for_update().get(pk=self.pk)
            if payment.status != PaymentStatus.PENDING:
                raise ValidationError("هذه الدفعة سُوِّيت من قبل.")
            payment.status = PaymentStatus.REJECTED
            payment.decided_by, payment.decided_at = actor, timezone.now()
            if note:
                payment.note = note[:255]
            payment.save(update_fields=["status", "decided_by", "decided_at", "note", "updated_at"])
            SubscriptionEvent.record(payment.subscription.hospital, "PAYMENT_REJECTED", actor, f"#{payment.pk}")
        self.refresh_from_db()
        return self


class SubscriptionEvent(models.Model):
    """سجل أحداث الاشتراك: للإضافة فقط (لا تعديل ولا حذف)."""

    hospital = models.ForeignKey("core.Hospital", on_delete=models.PROTECT, related_name="subscription_events")
    event = models.CharField(max_length=30)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    details = models.CharField(max_length=255, blank=True)
    at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ["-at", "-id"]

    @classmethod
    def record(cls, hospital, event, actor=None, details=""):
        return cls.objects.create(hospital=hospital, event=event, actor=actor, details=details[:255])

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("سجل الأحداث للإضافة فقط.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("سجل الأحداث للإضافة فقط.")
