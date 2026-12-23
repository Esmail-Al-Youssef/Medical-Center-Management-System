from django.urls import path

from . import api

urlpatterns = [
    path("ping/", api.ping, name="api_ping"),
    path("appointments/", api.appointments, name="api_appointments"),
    path("patients/", api.patients, name="api_patients"),
]
