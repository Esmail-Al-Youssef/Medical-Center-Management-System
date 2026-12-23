from django.urls import path
from . import views

app_name = "pharmacy"
urlpatterns = [
    path("", views.PharmacyDashboardView.as_view(), name="dashboard"),
    path("medications/", views.MedicationListView.as_view(), name="medication_list"),
    path("pricing/", views.MedicationPricingListView.as_view(), name="medication_pricing_list"),
    path("pricing/<int:pk>/", views.MedicationSalePriceUpdateView.as_view(), name="medication_price_update"),
    path("prescriptions/", views.PrescriptionListView.as_view(), name="prescription_list"),
    path("prescriptions/new/", views.PrescriptionCreateView.as_view(), name="prescription_create"),
    path("stock/receive/", views.StockReceiveView.as_view(), name="stock_receive"),
    path("prescriptions/items/<int:item_pk>/dispense/", views.DispenseItemView.as_view(), name="dispense_item"),
    path("purchases/", views.PurchaseOrderListView.as_view(), name="purchase_order_list"),
    path("purchases/new/", views.PurchaseOrderCreateView.as_view(), name="purchase_order_create"),
    path("purchases/<int:order_pk>/cancel/", views.PurchaseOrderCancelView.as_view(), name="purchase_order_cancel"),
    path("purchases/<int:order_pk>/receive/", views.PurchaseOrderReceiveView.as_view(), name="purchase_order_receive"),
]
