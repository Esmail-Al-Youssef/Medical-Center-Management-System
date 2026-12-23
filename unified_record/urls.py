from django.urls import path

from . import views

app_name = "unified_record"

urlpatterns = [
    path("emergency-reviews/", views.EmergencyReviewListView.as_view(), name="emergency_reviews"),
    path("emergency-reviews/<int:event_pk>/review/", views.EmergencyReviewView.as_view(), name="emergency_review"),
    path("patient/<int:pk>/", views.RecordView.as_view(), name="record"),
    path("patient/<int:pk>/consent/", views.ConsentAddView.as_view(), name="consent_add"),
    path("patient/<int:pk>/consent/<int:consent_pk>/withdraw/", views.ConsentWithdrawView.as_view(), name="consent_withdraw"),
    path("patient/<int:pk>/entry/", views.EntryAddView.as_view(), name="entry_add"),
    path("patient/<int:pk>/entry/<int:entry_pk>/correct/", views.EntryCorrectView.as_view(), name="entry_correct"),
    path("patient/<int:pk>/break-glass/", views.BreakGlassView.as_view(), name="break_glass"),
    path("patient/<int:pk>/identity/link/", views.IdentityLinkView.as_view(), name="identity_link"),
    path("patient/<int:pk>/identity/unlink/", views.IdentityUnlinkView.as_view(), name="identity_unlink"),
]
