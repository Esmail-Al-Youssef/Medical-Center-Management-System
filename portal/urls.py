from django.urls import path

from . import views

app_name = "portal"

urlpatterns = [
    path("", views.PortalHomeView.as_view(), name="home"),
    path("login/", views.PortalLoginView.as_view(), name="login"),
    path("activate/", views.PortalActivateView.as_view(), name="activate"),
    path("activate/sms/", views.PortalSmsRequestView.as_view(), name="activate_sms"),
    path("appointments/", views.PortalAppointmentsView.as_view(), name="appointments"),
    path("book/", views.PortalBookListView.as_view(), name="book"),
    path("book/<int:pk>/", views.PortalBookDoctorView.as_view(), name="book_doctor"),
    path("appointments/<int:pk>/cancel/", views.PortalCancelView.as_view(), name="cancel"),
    path("appointments/<int:pk>/rate/", views.PortalRateView.as_view(), name="rate"),
    path("lab/<int:pk>/report/", views.PortalLabReportView.as_view(), name="lab_report"),
    path("lab/", views.PortalLabView.as_view(), name="lab"),
    path("invoices/", views.PortalInvoicesView.as_view(), name="invoices"),
]
