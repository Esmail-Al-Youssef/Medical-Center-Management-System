from django.urls import path
from . import views
app_name = "radiology"
urlpatterns = [path("", views.RadiologyOrderListView.as_view(), name="order_list"), path("<int:pk>/file/", views.RadiologyFileDownloadView.as_view(), name="file_download"), path("new/", views.RadiologyOrderCreateView.as_view(), name="order_create"), path("<int:pk>/<str:action>/", views.RadiologyOrderActionView.as_view(), name="order_action")]
