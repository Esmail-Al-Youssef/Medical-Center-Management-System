from django.urls import path

from . import views

app_name = "followups"

urlpatterns = [
    path("patients/<int:patient_pk>/journey/", views.patient_journey, name="patient_journey"),
    path("", views.FollowUpListView.as_view(), name="followup_list"),
    path(
        "patients/<int:patient_pk>/add/",
        views.FollowUpCreateView.as_view(),
        name="followup_add",
    ),
    path(
        "<int:pk>/outcome/",
        views.FollowUpOutcomeUpdateView.as_view(),
        name="followup_outcome",
    ),
]
