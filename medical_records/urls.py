from django.urls import path

from . import views

app_name = "medical_records"

urlpatterns = [
    path(
        "patients/<int:patient_pk>/visits/",
        views.PatientVisitListView.as_view(),
        name="visit_list",
    ),
    path(
        "patients/<int:patient_pk>/visits/add/",
        views.VisitCreateView.as_view(),
        name="visit_add",
    ),
    path("visits/<int:pk>/", views.VisitDetailView.as_view(), name="visit_detail"),
    path("visits/<int:visit_pk>/vital-signs/add/", views.NurseVitalSignsCreateView.as_view(), name="vital_signs_add"),
]
