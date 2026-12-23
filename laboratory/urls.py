from django.urls import path
from . import views

app_name = "laboratory"
urlpatterns = [
    path("tests/", views.test_catalog, name="test_catalog"),
    path("tests/new/", views.test_create, name="test_create"),
    path("orders/", views.order_list, name="order_list"),
    path("orders/new/", views.order_create, name="order_create"),
    path("orders/<int:pk>/", views.order_detail, name="order_detail"),
    path("orders/<int:pk>/report/", views.print_report, name="print_report"),
    path("orders/<int:pk>/collect/", views.collect_sample, name="collect_sample"),
    path("orders/<int:pk>/cancel/", views.cancel_order, name="cancel_order"),
    path("orders/<int:pk>/items/<int:item_pk>/result/", views.enter_result, name="enter_result"),
    path("orders/<int:pk>/items/<int:item_pk>/verify/", views.verify_result, name="verify_result"),
]
