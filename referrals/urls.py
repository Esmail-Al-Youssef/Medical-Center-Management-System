from django.urls import path

from . import views

app_name = "referrals"

urlpatterns = [
    path("", views.ReferralListView.as_view(), name="referral_list"),
    path("patients/<int:patient_pk>/add/", views.ReferralCreateView.as_view(), name="referral_add"),
    path("<int:pk>/", views.ReferralDetailView.as_view(), name="referral_detail"),
    path("<int:pk>/send/", views.ReferralSendView.as_view(), name="referral_send"),
    path("<int:pk>/accept/", views.ReferralAcceptView.as_view(), name="referral_accept"),
    path("<int:pk>/decline/", views.ReferralDeclineView.as_view(), name="referral_decline"),
    path("<int:pk>/needs-info/", views.ReferralNeedsInfoView.as_view(), name="referral_needs_info"),
    path("<int:pk>/resend/", views.ReferralResendView.as_view(), name="referral_resend"),
    path("<int:pk>/schedule/", views.ReferralScheduleView.as_view(), name="referral_schedule"),
    path("<int:pk>/start/", views.ReferralStartView.as_view(), name="referral_start"),
    path("<int:pk>/complete/", views.ReferralCompleteView.as_view(), name="referral_complete"),
    path("<int:pk>/close/", views.ReferralCloseView.as_view(), name="referral_close"),
    path("<int:pk>/cancel/", views.ReferralCancelView.as_view(), name="referral_cancel"),
]
