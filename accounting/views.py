from django.contrib import messages
from django.utils.translation import gettext as _
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.utils.functional import cached_property
from django.views.generic import DetailView, FormView, ListView
from accounts.models import UserRole
from core.mixins import RoleRequiredMixin
from .forms import CashSessionOpenForm, CashSessionCloseForm, ExpenseForm, SupplierSettlementForm
from core.branches import scope, write_branch

from .models import CashSession, SupplierBill
from .services import open_cash_session, close_cash_session, record_expense, record_supplier_settlement


class AccountantOrAdminMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN, UserRole.ACCOUNTANT]


class CashSessionListView(AccountantOrAdminMixin, ListView):
    model = CashSession
    template_name = "accounting/session_list.html"
    context_object_name = "sessions"
    paginate_by = 25

    def get_queryset(self):
        return scope(CashSession.objects.select_related("opened_by", "closed_by").prefetch_related("movements", "expenses"), self.request)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["open_session"] = CashSession.objects.filter(status=CashSession.Status.OPEN, branch=write_branch(self.request)).first()
        return context


class CashSessionDetailView(AccountantOrAdminMixin, DetailView):
    model = CashSession
    template_name = "accounting/session_detail.html"
    context_object_name = "session"

    def get_queryset(self):
        return scope(CashSession.objects.select_related("opened_by", "closed_by").prefetch_related("movements__payment", "expenses", "movements__recorded_by"), self.request)


class CashSessionOpenView(AccountantOrAdminMixin, FormView):
    template_name = "accounting/session_open_form.html"
    form_class = CashSessionOpenForm

    def form_valid(self, form):
        try:
            session = open_cash_session(user=self.request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        messages.success(self.request, _("تم فتح وردية الصندوق بنجاح."))
        return redirect("accounting:session_detail", pk=session.pk)


class CashSessionCloseView(AccountantOrAdminMixin, FormView):
    template_name = "accounting/session_close_form.html"
    form_class = CashSessionCloseForm

    def dispatch(self, request, *args, **kwargs):
        self.session = get_object_or_404(scope(CashSession.objects, request), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["session"] = self.session
        context["expected_balance"] = self.session.expected_balance
        context["closing_difference"] = (self.session.closing_balance - self.session.expected_balance) if self.session.closing_balance is not None else None
        return context

    def form_valid(self, form):
        try:
            close_cash_session(session_id=self.session.pk, user=self.request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        messages.success(self.request, _("تم إغلاق وردية الصندوق وتسجيل الرصيد المعدود."))
        return redirect("accounting:session_detail", pk=self.session.pk)


class ExpenseCreateView(AccountantOrAdminMixin, FormView):
    template_name = "accounting/expense_form.html"
    form_class = ExpenseForm

    def dispatch(self, request, *args, **kwargs):
        self.session = get_object_or_404(scope(CashSession.objects, request), pk=kwargs["session_pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["session"] = self.session
        context["expected_balance"] = self.session.expected_balance
        return context

    def form_valid(self, form):
        try:
            expense = record_expense(session_id=self.session.pk, user=self.request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        messages.success(self.request, _("تم تسجيل المصروف #%(expense_id)s.") % {"expense_id": expense.pk})
        return redirect("accounting:session_detail", pk=self.session.pk)


class SupplierBillListView(AccountantOrAdminMixin, ListView):
    model = SupplierBill
    template_name = "accounting/supplier_bill_list.html"
    context_object_name = "bills"
    paginate_by = 30

    def get_queryset(self):
        return scope(SupplierBill.objects.select_related("purchase_order__supplier").prefetch_related("settlements"), self.request, field="purchase_order__branch").order_by("-created_at")


class SupplierBillDetailView(AccountantOrAdminMixin, DetailView):
    model = SupplierBill
    template_name = "accounting/supplier_bill_detail.html"
    context_object_name = "bill"

    def get_queryset(self):
        return scope(SupplierBill.objects.select_related("purchase_order__supplier").prefetch_related("settlements__recorded_by", "settlements__cash_movement__session"), self.request, field="purchase_order__branch")


class SupplierSettlementCreateView(AccountantOrAdminMixin, FormView):
    template_name = "accounting/supplier_settlement_form.html"
    form_class = SupplierSettlementForm

    @cached_property
    def bill(self):
        # يُحسب بعد فحص الدور (get/post) وضمن فرع الطلب فقط.
        queryset = scope(SupplierBill.objects.select_related("purchase_order__supplier"), self.request, field="purchase_order__branch")
        return get_object_or_404(queryset, pk=self.kwargs["bill_pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["bill"] = self.bill
        context["open_session"] = CashSession.objects.filter(status=CashSession.Status.OPEN, branch=write_branch(self.request)).first()
        context["cash_expected"] = context["open_session"].expected_balance if context["open_session"] else None
        return context

    def form_valid(self, form):
        try:
            settlement = record_supplier_settlement(bill_id=self.bill.pk, user=self.request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        messages.success(self.request, _("تم تسجيل التسوية #%(settlement_id)s بنجاح.") % {"settlement_id": settlement.pk})
        return redirect("accounting:supplier_bill_detail", pk=self.bill.pk)
