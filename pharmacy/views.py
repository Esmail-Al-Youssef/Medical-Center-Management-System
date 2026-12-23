from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.contrib import messages
from django.utils.translation import gettext as _
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import FormView, ListView, TemplateView, View
from django.utils import timezone

from accounts.models import UserRole
from core.mixins import RoleRequiredMixin
from django.db.models import Sum, Q, F, Value
from django.db.models.functions import Coalesce
from core.branches import scope_current, current_scope_ids
from .models import Medication, Prescription, PrescriptionItem, StockBatch, PurchaseOrder
from .services import dispense_prescription_item, receive_stock, create_purchase_order, receive_purchase_order, cancel_purchase_order, set_medication_sale_price
from .forms import StockReceiveForm, PrescriptionHeaderForm, PrescriptionItemFormSet, PurchaseOrderHeaderForm, PurchaseOrderItemFormSet, MedicationSalePriceForm


def _stock_q():
    """شرط المخزون الصالح، مقيَّداً بفرع الطلب إن وُجد تقييد."""
    cond = Q(batches__expiry_date__gt=timezone.localdate())
    ids = current_scope_ids()
    if ids is not None:
        cond &= Q(batches__branch_id__in=ids)
    return cond


class PharmacyAccessMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN, UserRole.PHARMACIST]


class PharmacyDashboardView(PharmacyAccessMixin, TemplateView):
    template_name = "pharmacy/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({
            "medication_count": Medication.objects.filter(is_active=True).count(),
            "low_stock": Medication.objects.filter(is_active=True).annotate(stock_qty=Coalesce(Sum("batches__quantity", filter=_stock_q()), Value(0))).filter(stock_qty__lte=F("reorder_level")).order_by("name"),
            "expiring_batches": scope_current(StockBatch.objects.filter(expiry_date__gte=timezone.localdate())).order_by("expiry_date")[:10],
            "open_prescriptions": scope_current(Prescription.objects.filter(status__in=[Prescription.Status.OPEN, Prescription.Status.PARTIAL])).select_related("patient")[:20],
            "draft_purchase_orders": scope_current(PurchaseOrder.objects.filter(status=PurchaseOrder.Status.DRAFT)).select_related("supplier").order_by("-created_at")[:10],
        })
        return context


class MedicationListView(PharmacyAccessMixin, ListView):
    model = Medication
    template_name = "pharmacy/medication_list.html"
    context_object_name = "medications"
    paginate_by = 30

    def get_queryset(self):
        return Medication.objects.filter(is_active=True).annotate(stock_qty=Coalesce(Sum("batches__quantity", filter=_stock_q()), Value(0))).order_by("name")


class PrescriptionListView(PharmacyAccessMixin, ListView):
    model = Prescription
    template_name = "pharmacy/prescription_list.html"
    context_object_name = "prescriptions"
    paginate_by = 25

    def get_queryset(self):
        return scope_current(Prescription.objects.select_related("patient", "prescribed_by").prefetch_related("items__medication")).order_by("-created_at")


class PrescriptionCreateView(RoleRequiredMixin, LoginRequiredMixin, View):
    allowed_roles = [UserRole.ADMIN, UserRole.DOCTOR]
    template_name = "pharmacy/prescription_form.html"

    def get(self, request):
        from django.shortcuts import render
        return render(request, self.template_name, {
            "header_form": PrescriptionHeaderForm(user=request.user),
            "item_formset": PrescriptionItemFormSet(prefix="items"),
        })

    def post(self, request):
        from django.shortcuts import render
        header_form = PrescriptionHeaderForm(request.POST, user=request.user)
        item_formset = PrescriptionItemFormSet(request.POST, prefix="items")
        if header_form.is_valid() and item_formset.is_valid():
            rows = [{
                "medication_id": row["medication"].pk, "dose": row["dose"],
                "route": row.get("route", ""), "frequency": row["frequency"],
                "duration": row["duration"], "quantity_prescribed": row["quantity_prescribed"],
                "instructions": row.get("instructions", ""),
            } for row in item_formset.cleaned_data if row]
            from .safety import check_prescription
            from .services import create_prescription
            patient = header_form.cleaned_data["patient"]
            alerts = check_prescription(patient, [row["medication"] for row in item_formset.cleaned_data if row])
            if alerts and request.POST.get("ack_alerts") != "1":
                return render(request, self.template_name, {"header_form": header_form, "item_formset": item_formset, "alerts": alerts})
            notes = header_form.cleaned_data["notes"]
            try:
                prescription = create_prescription(
                    patient=patient, visit=header_form.cleaned_data["visit"],
                    prescribed_by=request.user, items=rows, notes=notes,
                )
            except ValidationError as exc:
                header_form.add_error(None, exc)
            else:
                if alerts:
                    from medical_records.models import AuditLog
                    AuditLog.objects.create(
                        model_name="Prescription", object_id=str(prescription.pk), action=AuditLog.Action.UPDATE,
                        performed_by=request.user,
                        details="تجاوز تنبيهات سريرية: " + " | ".join(a.message for a in alerts)[:900],
                    )
                messages.success(request, _("تم إنشاء الوصفة الطبية بنجاح."))
                return redirect("pharmacy:prescription_list")
        return render(request, self.template_name, {"header_form": header_form, "item_formset": item_formset})


class StockReceiveView(PharmacyAccessMixin, View):
    def get(self, request):
        from django.shortcuts import render
        return render(request, "pharmacy/stock_receive_form.html", {"form": StockReceiveForm()})

    def post(self, request):
        from django.shortcuts import render
        form = StockReceiveForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                receive_stock(
                    medication_id=data["medication"].pk, batch_number=data["batch_number"],
                    expiry_date=data["expiry_date"], quantity=data["quantity"],
                    purchase_unit_cost=data["purchase_unit_cost"], supplier_name=data["supplier_name"],
                    received_by=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, _("تم استلام المخزون وتوثيق العملية."))
                return redirect("pharmacy:medication_list")
        return render(request, "pharmacy/stock_receive_form.html", {"form": form})


class DispenseItemView(PharmacyAccessMixin, View):
    http_method_names = ["post"]

    def post(self, request, item_pk):
        item = get_object_or_404(PrescriptionItem.objects.filter(prescription__in=scope_current(Prescription.objects.all())), pk=item_pk)
        try:
            quantity = int(request.POST.get("quantity", "0"))
            dispense_prescription_item(prescription_item_id=item.pk, quantity=quantity, dispensed_by=request.user)
        except (ValueError, ValidationError) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, _("تم صرف الدواء وتحديث المخزون بنجاح."))
        return redirect("pharmacy:prescription_list")


class PurchaseOrderListView(PharmacyAccessMixin, ListView):
    model = PurchaseOrder
    template_name = "pharmacy/purchase_order_list.html"
    context_object_name = "orders"
    paginate_by = 25

    def get_queryset(self):
        return scope_current(PurchaseOrder.objects.select_related("supplier", "created_by", "received_by").prefetch_related("items__medication")).order_by("-created_at")


class PurchaseOrderCreateView(PharmacyAccessMixin, View):
    template_name = "pharmacy/purchase_order_form.html"

    def get(self, request):
        from django.shortcuts import render
        return render(request, self.template_name, {"header_form": PurchaseOrderHeaderForm(), "item_formset": PurchaseOrderItemFormSet(prefix="items")})

    def post(self, request):
        from django.shortcuts import render
        header_form = PurchaseOrderHeaderForm(request.POST)
        item_formset = PurchaseOrderItemFormSet(request.POST, prefix="items")
        if header_form.is_valid() and item_formset.is_valid():
            rows = [{"medication_id": row["medication"].pk, "batch_number": row["batch_number"], "expiry_date": row["expiry_date"], "quantity": row["quantity"], "unit_cost": row["unit_cost"]} for row in item_formset.cleaned_data if row]
            try:
                order = create_purchase_order(supplier_id=header_form.cleaned_data["supplier"].pk, created_by=request.user, items=rows, notes=header_form.cleaned_data["notes"])
            except ValidationError as exc:
                header_form.add_error(None, exc)
            else:
                messages.success(request, _("تم إنشاء طلب الشراء رقم %(order_id)s كمسودة. لم يتغير المخزون بعد.") % {"order_id": order.pk})
                return redirect("pharmacy:purchase_order_list")
        return render(request, self.template_name, {"header_form": header_form, "item_formset": item_formset})


class PurchaseOrderReceiveView(PharmacyAccessMixin, View):
    http_method_names = ["post"]

    def post(self, request, order_pk):
        get_object_or_404(scope_current(PurchaseOrder.objects.all()), pk=order_pk)
        try:
            batches = receive_purchase_order(order_id=order_pk, received_by=request.user)
        except (ValidationError, PurchaseOrder.DoesNotExist) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, _("تم استلام الطلب وإضافة %(batch_count)s تشغيلات إلى المخزون.") % {"batch_count": len(batches)})
        return redirect("pharmacy:purchase_order_list")


class PurchaseOrderCancelView(PharmacyAccessMixin, View):
    http_method_names = ["post"]

    def post(self, request, order_pk):
        get_object_or_404(scope_current(PurchaseOrder.objects.all()), pk=order_pk)
        try:
            cancel_purchase_order(order_id=order_pk, cancelled_by=request.user, reason=request.POST.get("reason", ""))
        except (ValidationError, PurchaseOrder.DoesNotExist) as exc:
            messages.error(request, " ".join(exc.messages) if hasattr(exc, "messages") else str(exc))
        else:
            messages.success(request, _("تم إلغاء طلب الشراء رقم %(order_id)s.") % {"order_id": order_pk})
        return redirect("pharmacy:purchase_order_list")


class MedicationPricingMixin(RoleRequiredMixin, LoginRequiredMixin):
    allowed_roles = [UserRole.ADMIN, UserRole.ACCOUNTANT]


class MedicationPricingListView(MedicationPricingMixin, ListView):
    model = Medication
    template_name = "pharmacy/medication_pricing_list.html"
    context_object_name = "medications"
    paginate_by = 40

    def get_queryset(self):
        return Medication.objects.filter(is_active=True).order_by("name")


class MedicationSalePriceUpdateView(MedicationPricingMixin, FormView):
    template_name = "pharmacy/medication_price_form.html"
    form_class = MedicationSalePriceForm

    def dispatch(self, request, *args, **kwargs):
        self.medication = get_object_or_404(Medication, pk=kwargs["pk"], is_active=True)
        return super().dispatch(request, *args, **kwargs)

    def get_initial(self):
        return {"sale_price": self.medication.sale_price}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["medication"] = self.medication
        return context

    def form_valid(self, form):
        try:
            set_medication_sale_price(
                medication_id=self.medication.pk, sale_price=form.cleaned_data["sale_price"],
                updated_by=self.request.user,
            )
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        messages.success(self.request, _("تم تحديث سعر الدواء وتسجيل التغيير في سجل التدقيق."))
        return redirect("pharmacy:medication_pricing_list")
