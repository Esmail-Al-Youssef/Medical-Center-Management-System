from django.urls import path

from . import views

app_name = "billing"

urlpatterns = [
    path("", views.InvoiceListView.as_view(), name="invoice_list"),
    path("reports/financial/", views.FinancialReportView.as_view(), name="financial_report"),
    path("patients/<int:patient_pk>/add/", views.InvoiceCreateView.as_view(), name="invoice_add"),
    path("<int:pk>/", views.InvoiceDetailView.as_view(), name="invoice_detail"),
    path("<int:pk>/print/", views.InvoicePrintView.as_view(), name="invoice_print"),
    path("<int:invoice_pk>/items/add/", views.InvoiceAddItemView.as_view(), name="invoice_item_add"),
    path("<int:invoice_pk>/payments/add/", views.InvoiceAddPaymentView.as_view(), name="invoice_payment_add"),
    path("payments/<int:payment_pk>/void/", views.PaymentVoidView.as_view(), name="payment_void"),
]
