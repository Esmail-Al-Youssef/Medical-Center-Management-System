from django.urls import path

from . import views

app_name = "tenancy"
urlpatterns = [
    path("", views.AssistantListView.as_view(), name="assistant_list"),
    path("add/", views.AssistantSaveView.as_view(), name="assistant_add"),
    path("<int:pk>/edit/", views.AssistantSaveView.as_view(), name="assistant_edit"),
    path("<int:pk>/toggle/", views.AssistantToggleView.as_view(), name="assistant_toggle"),
]
