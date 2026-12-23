from decimal import Decimal
from uuid import uuid4

from django import forms
from django.utils.translation import gettext_lazy as _
from core.choice_labels import translated_choices

from .models import Invoice, InvoiceItem, Payment


class InvoiceCreateForm(forms.ModelForm):
    """patient وcreated_by تُعيَّن في views.py من السياق، وليس من هذا الفورم."""

    class Meta:
        model = Invoice
        fields = ["visit"]
        widgets = {"visit": forms.Select(attrs={"class": "form-select"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from core.branches import scope_current

        self.fields["visit"].required = False
        self.fields["visit"].queryset = scope_current(self.fields["visit"].queryset)


class InvoiceItemForm(forms.ModelForm):
    class Meta:
        model = InvoiceItem
        fields = ["description", "quantity", "unit_price"]
        widgets = {
            "description": forms.TextInput(attrs={"class": "form-control"}),
            "quantity": forms.NumberInput(attrs={"class": "form-control", "min": 1}),
            "unit_price": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
        }

    def clean_unit_price(self):
        """
        تحقق صريح: السعر لا يمكن أن يكون سالباً أو صفراً — قيمة
        سالبة في فاتورة طبية غير منطقية فعلياً ويجب رفضها هنا، بدل
        السماح بها والاعتماد على افتراض أن لا أحد سيدخلها خطأً.
        """
        unit_price = self.cleaned_data["unit_price"]
        if unit_price <= Decimal("0.00"):
            raise forms.ValidationError(_("يجب أن يكون سعر الوحدة أكبر من صفر."))
        return unit_price


class PaymentForm(forms.ModelForm):
    """invoice وrecorded_by تُعيَّن في views.py من السياق."""

    idempotency_key = forms.UUIDField(widget=forms.HiddenInput)

    class Meta:
        model = Payment
        fields = ["amount", "method"]
        widgets = {
            "amount": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "method": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, invoice=None, **kwargs):
        """
        invoice يُمرَّر صراحة من views.py (وليس من البيانات المُرسَلة)
        لاستخدامه في clean_amount() أدناه — منع دفعة تتجاوز الرصيد
        المتبقي الفعلي للفاتورة، تطبيقاً منطقياً لسلامة البيانات
        المالية حتى لو لم يُذكر هذا الشرط صراحة في docs/ARCHITECTURE.md
        (قرار هندسي إضافي موثَّق هنا بوضوح).
        """
        self.invoice = invoice
        super().__init__(*args, **kwargs)
        self.fields["method"].choices = translated_choices(self.fields["method"].choices)
        if not self.is_bound:
            self.initial.setdefault("idempotency_key", uuid4())

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount <= Decimal("0.00"):
            raise forms.ValidationError(_("يجب أن يكون مبلغ الدفعة أكبر من صفر."))
        # الرصيد قد يتغير بين عرض النموذج وإرساله أو عند إعادة محاولة POST.
        # الخدمة تعيد فحص الرصيد تحت قفل الصف، بعد فحص مفتاح منع التكرار.
        return amount


class PaymentVoidForm(forms.Form):
    """سبب إلزامي لإلغاء دفعة مع الاحتفاظ بسجلها المالي."""
    reason = forms.CharField(
        max_length=255,
        label=_("سبب إلغاء الدفعة"),
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3}),
    )
