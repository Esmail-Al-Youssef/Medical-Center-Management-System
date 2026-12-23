from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.DashboardHomeView.as_view(), name="home"),
    path("search/", views.GlobalSearchView.as_view(), name="search"),
    path("reports/", views.ReportsView.as_view(), name="reports"),
    path("reports/print/", views.PrintReportView.as_view(), name="report_print"),
    path("clinic/", views.ClinicSettingsView.as_view(), name="clinic_settings"),
    path("permissions/", views.RolePermissionsView.as_view(), name="role_permissions"),
    path("branches/switch/", views.SwitchBranchView.as_view(), name="switch_branch"),
    path("audit/", views.AuditLogView.as_view(), name="audit_log"),
    path("hospitals/", views.HospitalListView.as_view(), name="hospital_list"),
    path("hospitals/add/", views.HospitalSaveView.as_view(), name="hospital_add"),
    path("hospitals/<int:pk>/", views.HospitalSaveView.as_view(), name="hospital_edit"),
]
