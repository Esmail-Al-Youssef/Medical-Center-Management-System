from django.urls import path

from . import views

app_name = "departments"

urlpatterns = [
    # التخصصات
    path("specialties/", views.SpecialtyListView.as_view(), name="specialty_list"),
    path("specialties/add/", views.SpecialtyCreateView.as_view(), name="specialty_add"),
    path("specialties/<int:pk>/edit/", views.SpecialtyUpdateView.as_view(), name="specialty_edit"),
    path("specialties/<int:pk>/delete/", views.SpecialtyDeleteView.as_view(), name="specialty_delete"),
    # العيادات
    path("clinics/", views.ClinicListView.as_view(), name="clinic_list"),
    path("clinics/add/", views.ClinicCreateView.as_view(), name="clinic_add"),
    path("clinics/<int:pk>/edit/", views.ClinicUpdateView.as_view(), name="clinic_edit"),
    # الأطباء
    path("doctors/", views.DoctorListView.as_view(), name="doctor_list"),
    path("doctors/add/", views.DoctorCreateView.as_view(), name="doctor_add"),
    path("doctors/<int:pk>/edit/", views.DoctorUpdateView.as_view(), name="doctor_edit"),
    # ملفات الممرضين
    path("nurses/", views.NurseListView.as_view(), name="nurse_list"),
    path("nurses/add/", views.NurseCreateView.as_view(), name="nurse_add"),
    path("nurses/<int:pk>/edit/", views.NurseUpdateView.as_view(), name="nurse_edit"),
    # جداول العمل
    path("work-schedules/add/", views.WorkScheduleCreateView.as_view(), name="workschedule_add"),
]
