from django.utils.translation import gettext as _
from decimal import Decimal, InvalidOperation
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from medical_records.models import AuditLog
from .models import CashSession, CashMovement, Expense


def _validated_cash_amount(value, *, field_name, allow_zero=False):
    """Validate money at the service boundary before any database write."""
    if isinstance(value, bool):
        raise ValidationError(_("قيمة %(field_name)s غير صحيحة.") % {"field_name": field_name})
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(_("قيمة %(field_name)s غير صحيحة.") % {"field_name": field_name})
    minimum = Decimal("0.00") if allow_zero else Decimal("0.01")
    if not amount.is_finite() or amount < minimum:
        raise ValidationError(_("قيمة %(field_name)s يجب أن تكون موجبة وصالحة.") % {"field_name": field_name})
    # CashSession/CashMovement/Expense/SupplierSettlement use DecimalField(14, 2).
    if amount.as_tuple().exponent < -2 or amount >= Decimal("1000000000000"):
        raise ValidationError(_("قيمة %(field_name)s تتجاوز الدقة أو المجال المالي المسموح.") % {"field_name": field_name})
    return amount


def _authorized(user):
    if getattr(user, "role", None) not in {"ADMIN", "ACCOUNTANT"}:
        raise ValidationError(_("هذه العملية متاحة للمحاسب أو مدير النظام فقط."))


@transaction.atomic
def open_cash_session(*, user, opening_balance=Decimal("0.00"), notes="", branch=None):
    _authorized(user)
    from core.branches import get_stamp_branch, main_branch

    branch = branch or get_stamp_branch() or main_branch()
    amount = _validated_cash_amount(
        opening_balance, field_name=_("رصيد افتتاح الصندوق"), allow_zero=True
    )
    if CashSession.objects.select_for_update().filter(status=CashSession.Status.OPEN, branch=branch).exists():
        raise ValidationError(_("يوجد صندوق مفتوح حالياً؛ يجب إغلاقه قبل فتح وردية جديدة."))
    try:
        # القيد الفريد الجزئي هو خط الدفاع الحاسم عند سباق فتح ورديتين.
        # savepoint داخلي يسمح بتحويل تعارض القيد إلى رسالة مفهومة دون كسر المعاملة الخارجية.
        with transaction.atomic():
            session = CashSession.objects.create(opened_by=user, opening_balance=amount, notes=notes, branch=branch)
    except IntegrityError as exc:
        raise ValidationError(_("يوجد صندوق مفتوح حالياً؛ تعذر فتح وردية ثانية بالتزامن.")) from exc
    AuditLog.objects.create(model_name="CashSession", object_id=str(session.pk), action=AuditLog.Action.CREATE, performed_by=user, details="فتح وردية صندوق.")
    return session


@transaction.atomic
def close_cash_session(*, session_id, user, counted_balance):
    _authorized(user)
    session = CashSession.objects.select_for_update().get(pk=session_id)
    if session.status != CashSession.Status.OPEN:
        raise ValidationError(_("وردية الصندوق مغلقة مسبقاً."))
    counted = _validated_cash_amount(
        counted_balance, field_name=_("الرصيد المعدود"), allow_zero=True
    )
    expected = session.expected_balance
    session.status = CashSession.Status.CLOSED
    session.closed_by = user
    session.closed_at = timezone.now()
    session.closing_balance = counted
    session.save(update_fields=["status", "closed_by", "closed_at", "closing_balance", "updated_at"])
    AuditLog.objects.create(model_name="CashSession", object_id=str(session.pk), action=AuditLog.Action.UPDATE, performed_by=user, details=f"إغلاق وردية الصندوق. المتوقع: {expected}، المعدود: {counted}، الفرق: {counted-expected}.")
    return session


@transaction.atomic
def record_expense(*, session_id, user, category, description, amount):
    _authorized(user)
    session = CashSession.objects.select_for_update().get(pk=session_id)
    if session.status != CashSession.Status.OPEN:
        raise ValidationError(_("لا يمكن تسجيل مصروف على وردية مغلقة."))
    value = _validated_cash_amount(amount, field_name=_("قيمة المصروف"))
    if not isinstance(category, str) or not isinstance(description, str):
        raise ValidationError(_("تصنيف المصروف ووصفه مطلوبان بصيغة نصية."))
    category = category.strip()
    description = description.strip()
    if not category or len(category) > 100:
        raise ValidationError(_("تصنيف المصروف مطلوب ويجب ألا يتجاوز 100 حرف."))
    if not description or len(description) > 255:
        raise ValidationError(_("وصف المصروف مطلوب ويجب ألا يتجاوز 255 حرفاً."))
    if value > session.expected_balance:
        raise ValidationError(_("قيمة المصروف غير صحيحة أو تتجاوز رصيد الصندوق المتوقع."))
    expense = Expense.objects.create(session=session, recorded_by=user, category=category, description=description, amount=value)
    CashMovement.objects.create(session=session, direction=CashMovement.Direction.OUT, amount=value, description=_("مصروف: %(description)s") % {"description": description}, recorded_by=user)
    AuditLog.objects.create(model_name="Expense", object_id=str(expense.pk), action=AuditLog.Action.CREATE, performed_by=user, details=f"تسجيل مصروف بقيمة {value}: {description}.")
    return expense


@transaction.atomic
def record_payment_cash_movement(*, payment, user):
    """تسجيل النقد الفعلي فقط في الصندوق؛ وسائل الدفع غير النقدية تبقى في دفتر الفواتير."""
    # البطاقة والتحويل البنكي والتأمين ليست نقداً داخل درج الصندوق.
    # تسجيلها كحركة قبض كان يضخّم رصيد الوردية ويؤدي إلى فرق جرد غير حقيقي.
    from billing.models import PaymentMethod
    if payment.method != PaymentMethod.CASH:
        return None

    sessions = CashSession.objects.select_for_update().filter(status=CashSession.Status.OPEN)
    invoice_branch_id = getattr(payment.invoice, "branch_id", None)
    if invoice_branch_id is not None:
        sessions = sessions.filter(branch_id=invoice_branch_id)  # النقد يذهب لصندوق فرع الفاتورة
    session = sessions.first()
    if not session:
        return None
    movement, created = CashMovement.objects.get_or_create(payment=payment, defaults={
        "session": session, "direction": CashMovement.Direction.IN, "amount": payment.amount,
        "description": _("تحصيل فاتورة #%(invoice_id)s") % {"invoice_id": payment.invoice_id}, "recorded_by": user or payment.recorded_by,
    })
    if created:
        AuditLog.objects.create(
            model_name="CashMovement", object_id=str(movement.pk), action=AuditLog.Action.CREATE,
            performed_by=user or payment.recorded_by,
            details=f"تسجيل حركة قبض للدفعة #{payment.pk} ضمن وردية الصندوق #{session.pk}.",
        )
    return movement


@transaction.atomic
def create_supplier_bill_from_purchase_order(*, order_id, created_by):
    """إنشاء ذمة واحدة فقط لطلب شراء مستلم، دون دفتر مالي موازٍ."""
    from pharmacy.models import PurchaseOrder
    from .models import SupplierBill

    order = PurchaseOrder.objects.select_for_update().get(pk=order_id)
    if order.status != PurchaseOrder.Status.RECEIVED:
        raise ValidationError(_("لا يمكن إنشاء ذمة مورد قبل استلام طلب الشراء بالكامل."))
    total = sum((line.quantity * line.unit_cost for line in order.items.all()), Decimal("0.00"))
    if total <= 0:
        raise ValidationError(_("إجمالي طلب الشراء يجب أن يكون أكبر من صفر لإنشاء ذمة المورد."))
    bill, created = SupplierBill.objects.get_or_create(
        purchase_order=order, defaults={"total_amount": total}
    )
    if not created and bill.total_amount != total:
        raise ValidationError(_("إجمالي ذمة المورد لا يطابق طلب الشراء؛ يلزم فحص السجلات."))
    if created:
        AuditLog.objects.create(
            model_name="SupplierBill", object_id=str(bill.pk), action=AuditLog.Action.CREATE,
            performed_by=created_by,
            details=f"إنشاء ذمة مورد لطلب الشراء #{order.pk} بإجمالي {total}.",
        )
    return bill


@transaction.atomic
def record_supplier_settlement(*, bill_id, amount, user):
    """تسوية ذمة مورد من وردية صندوق مفتوحة مع قفل السجلات ومنع تجاوز الرصيد."""
    _authorized(user)
    from .models import SupplierBill, SupplierSettlement

    bill = SupplierBill.objects.select_for_update(of=("self",)).select_related("purchase_order__supplier").get(pk=bill_id)
    if bill.purchase_order.status != "RECEIVED":
        raise ValidationError(_("لا يمكن تسوية ذمة طلب شراء غير مستلم."))
    value = _validated_cash_amount(amount, field_name=_("مبلغ تسوية المورد"))
    from core.branches import get_stamp_branch, main_branch

    session = CashSession.objects.select_for_update().filter(status=CashSession.Status.OPEN, branch=get_stamp_branch() or main_branch()).first()
    if not session:
        raise ValidationError(_("يجب فتح وردية صندوق قبل تسوية ذمة المورد."))
    balance_due = bill.balance_due
    if value > balance_due:
        raise ValidationError(_("مبلغ التسوية يتجاوز المتبقي على المورد (%(balance_due)s).") % {"balance_due": balance_due})
    expected = session.expected_balance
    if value > expected:
        raise ValidationError(_("رصيد الصندوق غير كافٍ. الرصيد المتوقع: %(expected)s.") % {"expected": expected})
    movement = CashMovement.objects.create(
        session=session, direction=CashMovement.Direction.OUT, amount=value,
        description=_("تسوية مورد %(supplier_name)s لطلب الشراء #%(purchase_order_id)s") % {"supplier_name": bill.purchase_order.supplier.name, "purchase_order_id": bill.purchase_order_id},
        recorded_by=user,
    )
    settlement = SupplierSettlement.objects.create(
        bill=bill, cash_movement=movement, amount=value, recorded_by=user
    )
    bill.refresh_status()
    AuditLog.objects.create(
        model_name="SupplierSettlement", object_id=str(settlement.pk), action=AuditLog.Action.CREATE,
        performed_by=user,
        details=f"تسوية {value} من ذمة المورد #{bill.pk} عبر حركة الصندوق #{movement.pk}.",
    )
    return settlement
