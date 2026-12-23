from django.urls import path

from . import views

app_name = "patients"

urlpatterns = [
    path("", views.PatientListView.as_view(), name="patient_list"),
    path("add/", views.PatientCreateView.as_view(), name="patient_add"),
    path("<int:pk>/", views.PatientDetailView.as_view(), name="patient_detail"),
    path("<int:pk>/timeline/", views.PatientTimelineView.as_view(), name="patient_timeline"),
    path("<int:pk>/portal/", views.PatientPortalAccountView.as_view(), name="portal_account"),
    path("lookup/", views.PatientLookupView.as_view(), name="patient_lookup"),
    path("<int:pk>/share/", views.PatientShareView.as_view(), name="patient_share"),
    path("<int:pk>/edit/", views.PatientUpdateView.as_view(), name="patient_edit"),
]
