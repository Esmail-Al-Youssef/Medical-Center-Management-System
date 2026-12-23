from decimal import Decimal
from django import forms
from django.utils.translation import gettext_lazy as _


class CashSessionOpenForm(forms.Form):
    opening_balance = forms.DecimalField(label=_("الرصيد الافتتاحي"), min_value=Decimal("0.00"), decimal_places=2, max_digits=14, initial=Decimal("0.00"), widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}))
    notes = forms.CharField(label=_("ملاحظات"), required=False, widget=forms.Textarea(attrs={"class": "form-control", "rows": 2}))


class CashSessionCloseForm(forms.Form):
    counted_balance = forms.DecimalField(label=_("الرصيد المعدود فعلياً"), min_value=Decimal("0.00"), decimal_places=2, max_digits=14, widget=forms.NumberInput(attrs={"class": "form-control", "min": "0", "step": "0.01"}))


class ExpenseForm(forms.Form):
    category = forms.CharField(label=_("تصنيف المصروف"), max_length=100, widget=forms.TextInput(attrs={"class": "form-control"}))
    description = forms.CharField(label=_("وصف المصروف"), max_length=255, widget=forms.TextInput(attrs={"class": "form-control"}))
    amount = forms.DecimalField(label=_("المبلغ"), min_value=Decimal("0.01"), decimal_places=2, max_digits=14, widget=forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"}))


class SupplierSettlementForm(forms.Form):
    amount = forms.DecimalField(
        label=_("مبلغ التسوية"), min_value=Decimal("0.01"), decimal_places=2,
        max_digits=14, widget=forms.NumberInput(attrs={"class": "form-control", "min": "0.01", "step": "0.01"})
    )
