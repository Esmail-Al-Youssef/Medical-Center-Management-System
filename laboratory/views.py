from django.contrib import messages
from django.utils.translation import gettext as _
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from core.branches import scope_current

from accounts.models import UserRole
from medical_records.models import AuditLog
from .forms import LabOrderForm, LabResultForm, LabTestForm
from .models import LabOrder, LabOrderItem, LabTest
from .services import (
    cancel_lab_order, collect_lab_sample, record_lab_result, sync_order_invoice, verify_lab_result,
)


def _require(user, *roles):
    if not user.is_authenticated or user.role not in roles:
        raise PermissionDenied(_("لا تملك صلاحية تنفيذ هذه العملية."))


def _orders_for(user):
    qs = scope_current(LabOrder.objects.select_related("patient", "ordered_by__user", "created_by").prefetch_related("items__test"))
    if user.role == UserRole.ADMIN or user.is_superuser:
        return qs
    if user.role == UserRole.LAB_TECHNICIAN:
        return qs.exclude(status=LabOrder.Status.CANCELLED)
    if user.role == UserRole.DOCTOR:
        doctor = getattr(user, "doctor_profile", None)
        return qs.filter(ordered_by=doctor) if doctor else qs.none()
    return qs.none()


@login_required
def order_list(request):
    _require(request.user, UserRole.ADMIN, UserRole.DOCTOR, UserRole.LAB_TECHNICIAN)
    return render(request, "laboratory/order_list.html", {"orders": _orders_for(request.user)[:200]})


@login_required
def order_create(request):
    _require(request.user, UserRole.ADMIN, UserRole.DOCTOR)
    if request.method == "POST":
        form = LabOrderForm(request.POST, user=request.user)
        if form.is_valid():
            with transaction.atomic():
                order = form.save(commit=False)
                order.created_by = request.user
                if request.user.role == UserRole.DOCTOR:
                    order.ordered_by = getattr(request.user, "doctor_profile", None)
                    if not order.ordered_by:
                        raise PermissionDenied(_("حساب الطبيب غير مرتبط بملف طبيب."))
                order.save()
                for test in form.cleaned_data["tests"]:
                    LabOrderItem.objects.create(order=order, test=test)
                invoice = sync_order_invoice(order.pk)
                AuditLog.objects.create(
                    model_name="LabOrder", object_id=str(order.pk), action=AuditLog.Action.CREATE,
                    performed_by=request.user, details=_("إنشاء طلب مختبر وربطه بالفاتورة #%(invoice_id)s") % {"invoice_id": invoice.pk},
                )
            messages.success(request, _("تم إنشاء طلب التحاليل وربطه بالفاتورة رقم %(invoice_id)s دون تكرار التكاليف.") % {"invoice_id": invoice.pk})
            return redirect("laboratory:order_detail", pk=order.pk)
    else:
        form = LabOrderForm(user=request.user)
    return render(request, "laboratory/order_form.html", {"form": form})


@login_required
def order_detail(request, pk):
    order = get_object_or_404(_orders_for(request.user), pk=pk)
    return render(request, "laboratory/order_detail.html", {"order": order})


@login_required
def cancel_order(request, pk):
    _require(request.user, UserRole.ADMIN)
    if request.method != "POST":
        raise PermissionDenied(_("هذه العملية تتطلب POST."))
    order = get_object_or_404(scope_current(LabOrder.objects.select_related("invoice")), pk=pk)
    try:
        cancel_lab_order(
            order_id=order.pk,
            reason=request.POST.get("reason", ""),
            cancelled_by=request.user,
        )
    except ValidationError as exc:
        messages.error(request, _("تعذر إلغاء الطلب: %(details)s") % {"details": " ".join(exc.messages)})
    else:
        messages.success(request, _("تم إلغاء طلب المختبر والفاتورة غير المسددة إن وجدت."))
    return redirect("laboratory:order_detail", pk=pk)


@login_required
def collect_sample(request, pk):
    _require(request.user, UserRole.ADMIN, UserRole.LAB_TECHNICIAN)
    if request.method != "POST":
        raise PermissionDenied(_("هذه العملية تتطلب POST."))
    order = get_object_or_404(_orders_for(request.user), pk=pk)
    try:
        collect_lab_sample(order_id=order.pk, collected_by=request.user)
    except ValidationError as exc:
        messages.error(request, _("تعذر تسجيل سحب العينة: %(details)s") % {"details": " ".join(exc.messages)})
    else:
        messages.success(request, _("تم تسجيل سحب العينة."))
    return redirect("laboratory:order_detail", pk=pk)


@login_required
def enter_result(request, pk, item_pk):
    _require(request.user, UserRole.ADMIN, UserRole.LAB_TECHNICIAN)
    order = get_object_or_404(_orders_for(request.user), pk=pk)
    item = get_object_or_404(order.items.select_related("test"), pk=item_pk)
    if order.status == LabOrder.Status.CANCELLED:
        raise PermissionDenied(_("لا يمكن إدخال نتيجة لطلب ملغى."))
    if not order.collected_at or order.status == LabOrder.Status.ORDERED:
        raise PermissionDenied(_("يجب تسجيل سحب العينة قبل إدخال النتائج."))
    if item.status == LabOrderItem.Status.VERIFIED:
        raise PermissionDenied(_("النتيجة المعتمدة لا يمكن تعديلها من هذه الشاشة."))
    if request.method == "POST":
        form = LabResultForm(request.POST, instance=item)
        if form.is_valid():
            try:
                record_lab_result(
                    order_id=order.pk, item_id=item.pk,
                    result_value=form.cleaned_data["result_value"],
                    result_notes=form.cleaned_data["result_notes"], entered_by=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, _("تم حفظ نتيجة التحليل، وهي بانتظار الاعتماد."))
                return redirect("laboratory:order_detail", pk=pk)
    else:
        form = LabResultForm(instance=item)
    return render(request, "laboratory/result_form.html", {"form": form, "order": order, "item": item})


@login_required
def verify_result(request, pk, item_pk):
    _require(request.user, UserRole.ADMIN, UserRole.DOCTOR)
    if request.method != "POST":
        raise PermissionDenied(_("اعتماد النتيجة يتطلب POST."))
    order = get_object_or_404(_orders_for(request.user), pk=pk)
    try:
        verify_lab_result(order_id=order.pk, item_id=item_pk, verified_by=request.user)
    except ValidationError as exc:
        messages.error(request, _("تعذر اعتماد النتيجة: %(details)s") % {"details": " ".join(exc.messages)})
    else:
        messages.success(request, _("تم اعتماد النتيجة."))
    return redirect("laboratory:order_detail", pk=pk)


@login_required
def test_catalog(request):
    _require(request.user, UserRole.ADMIN, UserRole.DOCTOR, UserRole.LAB_TECHNICIAN)
    tests = LabTest.objects.all() if request.user.role in (UserRole.ADMIN, UserRole.LAB_TECHNICIAN) else LabTest.objects.filter(is_active=True)
    return render(request, "laboratory/test_catalog.html", {"tests": tests})


@login_required
def test_create(request):
    _require(request.user, UserRole.ADMIN)
    if request.method == "POST":
        form = LabTestForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, _("تمت إضافة التحليل إلى دليل المختبر."))
            return redirect("laboratory:test_catalog")
    else:
        form = LabTestForm()
    return render(request, "laboratory/test_form.html", {"form": form})


@login_required
def print_report(request, pk):
    """عرض تقرير مخبري منسق للطباعة، مع إظهار حالة الاعتماد بوضوح."""
    _require(request.user, UserRole.ADMIN, UserRole.DOCTOR, UserRole.LAB_TECHNICIAN)
    order = get_object_or_404(
        _orders_for(request.user).select_related("patient", "ordered_by__user", "visit"),
        pk=pk,
    )
    items = order.items.select_related("test", "entered_by", "verified_by").all()
    return render(request, "laboratory/print_report.html", {
        "order": order,
        "items": items,
        "is_final": bool(items) and all(
            item.status == LabOrderItem.Status.VERIFIED for item in items
        ),
    })
