"""
عروض تطبيق billing.

وفق مصفوفة الصلاحيات (docs/ARCHITECTURE.md): إنشاء فاتورة
متاح لـADMIN وRECEPTIONIST، بينما إدارة كاملة (إضافة عناصر، تسجيل
دفعات، تقارير مالية) محصورة بـADMIN وACCOUNTANT فقط.
"""
from decimal import Decimal

from django.contrib import messages
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy

from core.exports import CsvExportMixin
from core.branches import scope
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.utils.functional import cached_property
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.urls import reverse
from django.views.generic import DetailView, FormView, ListView

from accounts.models import UserRole
from core.mixins import RoleRequiredMixin
from patients.models import Patient

from .forms import InvoiceCreateForm, InvoiceItemForm, PaymentForm, PaymentVoidForm
from .models import Invoice, InvoiceItem, InvoiceStatus, Payment
from .services import add_invoice_item, record_payment, void_payment


class AccountantOrAdminMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN, UserRole.ACCOUNTANT]


class InvoiceListView(CsvExportMixin, AccountantOrAdminMixin, ListView):
    export_filename = "invoices"
    export_model_name = "Invoice"
    export_select_related = ("patient",)
    export_columns = (
        (_lazy("رقم الفاتورة"), lambda i: i.pk),
        (_lazy("المريض"), lambda i: i.patient.full_name),
        (_lazy("الحالة"), lambda i: i.get_status_display()),
        (_lazy("الإجمالي"), lambda i: i.total_amount),
        (_lazy("المدفوع"), lambda i: i.total_paid),
        (_lazy("المتبقي"), lambda i: i.balance_due),
        (_lazy("التاريخ"), lambda i: i.created_at.date()),
    )
    model = Invoice
    template_name = "billing/invoice_list.html"
    context_object_name = "invoices"
    paginate_by = 25

    def get_queryset(self):
        return scope(super().get_queryset(), self.request)


class InvoiceDetailView(RoleRequiredMixin, LoginRequiredMixin, DetailView):
    """تفاصيل الفاتورة متاحة للمدير والمحاسب والاستقبال فقط.

    يرى الاستقبال بيانات الخدمة اللازمة لمتابعة المريض، بينما تُحجب
    الإجماليات والدفعات عنه في القالب. التقارير والعمليات المالية
    التفصيلية تبقى للمدير والمحاسب.
    """
    allowed_roles = [UserRole.ADMIN, UserRole.ACCOUNTANT, UserRole.RECEPTIONIST]
    model = Invoice
    template_name = "billing/invoice_detail.html"
    context_object_name = "invoice"

    def get_queryset(self):
        return scope(super().get_queryset(), self.request)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["can_view_financial_details"] = self.request.user.role in [UserRole.ADMIN, UserRole.ACCOUNTANT]
        return context


class FinancialReportView(AccountantOrAdminMixin, ListView):
    """ملخص مالي للفواتير والتحصيل، محمي للمدير والمحاسب فقط."""
    model = Invoice
    template_name = "billing/financial_report.html"
    context_object_name = "invoices"
    paginate_by = 20

    def get_queryset(self):
        return scope(Invoice.objects.select_related("patient"), self.request).order_by("-created_at")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        month_start = today.replace(day=1)
        valid_payments = scope(Payment.objects, self.request, "invoice__branch").filter(is_voided=False, invoice__status__in=[InvoiceStatus.UNPAID, InvoiceStatus.PARTIALLY_PAID, InvoiceStatus.PAID])
        item_total_expression = ExpressionWrapper(
            F("quantity") * F("unit_price"),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )
        billed_amount = scope(InvoiceItem.objects, self.request, "invoice__branch").filter(
            invoice__status__in=[InvoiceStatus.UNPAID, InvoiceStatus.PARTIALLY_PAID, InvoiceStatus.PAID]
        ).aggregate(total=Sum(item_total_expression))["total"] or Decimal("0.00")
        collected_total = valid_payments.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        context.update({
            "invoice_count": scope(Invoice.objects, self.request).count(),
            "unpaid_count": scope(Invoice.objects, self.request).filter(status=InvoiceStatus.UNPAID).count(),
            "partial_count": scope(Invoice.objects, self.request).filter(status=InvoiceStatus.PARTIALLY_PAID).count(),
            "paid_count": scope(Invoice.objects, self.request).filter(status=InvoiceStatus.PAID).count(),
            "report_cards": [
                (_("عدد الفواتير"), scope(Invoice.objects, self.request).count()),
                (_("غير مدفوعة"), scope(Invoice.objects, self.request).filter(status=InvoiceStatus.UNPAID).count()),
                (_("مدفوعة جزئياً"), scope(Invoice.objects, self.request).filter(status=InvoiceStatus.PARTIALLY_PAID).count()),
                (_("مدفوعة بالكامل"), scope(Invoice.objects, self.request).filter(status=InvoiceStatus.PAID).count()),
            ],
            "billed_total": billed_amount,
            "outstanding_balance": billed_amount - collected_total,
            "collected_total": collected_total,
            "voided_payments_count": scope(Payment.objects, self.request, "invoice__branch").filter(is_voided=True).count(),
            "collected_today": valid_payments.filter(paid_at__date=today).aggregate(total=Sum("amount"))["total"] or Decimal("0.00"),
            "collected_this_month": valid_payments.filter(paid_at__date__gte=month_start, paid_at__date__lte=today).aggregate(total=Sum("amount"))["total"] or Decimal("0.00"),
        })
        return context


class InvoiceCreateView(RoleRequiredMixin, LoginRequiredMixin, FormView):
    """ADMIN وRECEPTIONIST يُنشئان فواتير (وليس ACCOUNTANT فقط) — مطابقاً لمصفوفة الصلاحيات."""

    allowed_roles = [UserRole.ADMIN, UserRole.RECEPTIONIST]
    form_class = InvoiceCreateForm
    template_name = "billing/invoice_form.html"

    @cached_property
    def patient(self):
        # بعد فحص الدور، وضمن مرضى فرع الطلب فقط.
        from core.branches import scope_patients_current

        return get_object_or_404(scope_patients_current(Patient.objects.all()), pk=self.kwargs["patient_pk"])

    def form_valid(self, form):
        form.instance.patient = self.patient
        form.instance.created_by = self.request.user
        self.invoice = form.save()
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("billing:invoice_detail", kwargs={"pk": self.invoice.pk})

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["patient"] = self.patient
        return context


class InvoiceAddItemView(AccountantOrAdminMixin, FormView):
    """
    يستدعي invoice.refresh_status() فعلياً بعد الحفظ — تحقيق الوعد
    الموثَّق في billing/models.py (الدورة 67) وbilling/forms.py
    (الدورة 69)، وليس تجاهله.
    """

    form_class = InvoiceItemForm
    template_name = "billing/invoice_item_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.invoice = get_object_or_404(scope(Invoice.objects, request), pk=kwargs["invoice_pk"])
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            add_invoice_item(
                invoice_id=self.invoice.pk,
                description=form.cleaned_data["description"],
                quantity=form.cleaned_data["quantity"],
                unit_price=form.cleaned_data["unit_price"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        messages.success(self.request, _("تمت إضافة العنصر إلى الفاتورة."))
        return redirect("billing:invoice_detail", pk=self.invoice.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["invoice"] = self.invoice
        return context


class InvoiceAddPaymentView(AccountantOrAdminMixin, FormView):
    """يُمرِّر invoice= فعلياً لـPaymentForm (الدورة 69)، ويستدعي refresh_status() بعد الحفظ."""

    form_class = PaymentForm
    template_name = "billing/payment_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.invoice = get_object_or_404(scope(Invoice.objects, request), pk=kwargs["invoice_pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["invoice"] = self.invoice
        return kwargs

    def form_valid(self, form):
        try:
            record_payment(
                invoice_id=self.invoice.pk,
                amount=form.cleaned_data["amount"],
                method=form.cleaned_data["method"],
                recorded_by=self.request.user,
                idempotency_key=form.cleaned_data["idempotency_key"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        messages.success(self.request, _("تم تسجيل الدفعة بنجاح."))
        return redirect("billing:invoice_detail", pk=self.invoice.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["invoice"] = self.invoice
        return context


class PaymentVoidView(AccountantOrAdminMixin, FormView):
    """إلغاء دفعة بصلاحية محاسب/مدير مع سبب إلزامي وأثر مالي محفوظ."""
    form_class = PaymentVoidForm
    template_name = "billing/payment_void_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.payment = get_object_or_404(
            scope(Payment.objects.select_related("invoice", "invoice__patient"), request, "invoice__branch"), pk=kwargs["payment_pk"]
        )
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            void_payment(
                payment_id=self.payment.pk,
                reason=form.cleaned_data["reason"],
                voided_by=self.request.user,
            )
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        messages.success(self.request, _("تم إلغاء الدفعة مع الاحتفاظ بسجلها المالي."))
        return redirect("billing:invoice_detail", pk=self.payment.invoice_id)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["payment"] = self.payment
        return context



class InvoicePrintView(RoleRequiredMixin, LoginRequiredMixin, DetailView):
    """فاتورة قابلة للطباعة بهوية المركز (مدير/محاسب)."""

    allowed_roles = [UserRole.ADMIN, UserRole.ACCOUNTANT]
    model = Invoice
    template_name = "billing/invoice_print.html"
    context_object_name = "invoice"

    def get_queryset(self):
        return scope(super().get_queryset(), self.request).select_related("patient").prefetch_related("items", "payments")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        invoice = self.object
        context["rows"] = [(item, item.quantity * item.unit_price) for item in invoice.items.all()]
        context["payments"] = [p for p in invoice.payments.all() if not p.is_voided]
        context["total"], context["paid"], context["due"] = invoice.total_amount, invoice.total_paid, invoice.balance_due
        return context
