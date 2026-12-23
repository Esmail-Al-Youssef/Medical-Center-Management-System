from django.urls import path
from . import views
app_name = "reception"
urlpatterns = [path("", views.QueueView.as_view(), name="queue"), path("new/", views.CheckInCreateView.as_view(), name="checkin_create"), path("<int:pk>/<str:action>/", views.CheckInActionView.as_view(), name="checkin_action")]
