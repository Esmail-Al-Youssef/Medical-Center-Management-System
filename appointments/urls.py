from django.urls import path

from . import views

app_name = "appointments"

urlpatterns = [
    path("", views.AppointmentListView.as_view(), name="appointment_list"),
    path("add/", views.AppointmentCreateView.as_view(), name="appointment_add"),
    path("<int:pk>/edit/", views.AppointmentUpdateView.as_view(), name="appointment_edit"),
    path("<int:pk>/cancel/", views.AppointmentCancelView.as_view(), name="appointment_cancel"),
]
