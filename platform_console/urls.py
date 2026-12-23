from django.urls import path

from . import views

app_name = "platform_console"

urlpatterns = [
    path("", views.OverviewView.as_view(), name="overview"),
    path("wizard/<int:step>/", views.WizardView.as_view(), name="wizard"),
    path("hospital/<int:pk>/", views.HospitalDetailView.as_view(), name="hospital_detail"),
    path("hospital/<int:pk>/suspend/", views.SuspendView.as_view(), name="suspend"),
    path("hospital/<int:pk>/start-trial/", views.StartTrialView.as_view(), name="start_trial"),
    path("hospital/<int:pk>/switch/", views.SwitchHospitalView.as_view(), name="switch"),
    path("leave/", views.LeaveHospitalView.as_view(), name="leave"),
    path("payment/<int:pk>/<str:decision>/", views.PaymentDecisionView.as_view(), name="payment_decision"),
    path("plans/", views.PlanListView.as_view(), name="plan_list"),
    path("plans/add/", views.PlanSaveView.as_view(), name="plan_add"),
    path("plans/<int:pk>/", views.PlanSaveView.as_view(), name="plan_edit"),
]
