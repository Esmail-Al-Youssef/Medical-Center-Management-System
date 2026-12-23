from django.urls import path
from . import views

app_name = "accounting"
urlpatterns = [
    path("", views.CashSessionListView.as_view(), name="session_list"),
    path("open/", views.CashSessionOpenView.as_view(), name="session_open"),
    path("<int:pk>/", views.CashSessionDetailView.as_view(), name="session_detail"),
    path("<int:pk>/close/", views.CashSessionCloseView.as_view(), name="session_close"),
    path("<int:session_pk>/expenses/add/", views.ExpenseCreateView.as_view(), name="expense_add"),
    path("supplier-bills/", views.SupplierBillListView.as_view(), name="supplier_bill_list"),
    path("supplier-bills/<int:pk>/", views.SupplierBillDetailView.as_view(), name="supplier_bill_detail"),
    path("supplier-bills/<int:bill_pk>/settle/", views.SupplierSettlementCreateView.as_view(), name="supplier_settlement_add"),
]
