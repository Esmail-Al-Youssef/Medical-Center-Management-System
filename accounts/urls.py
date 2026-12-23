"""
مسارات تطبيق accounts.

app_name = "accounts" إلزامي هنا ليطابق namespace="accounts" المستخدم
فعلياً في config/urls.py (الدورة 10)، ولتفعيل الإشارة إلى هذه المسارات
بصيغة "accounts:login" في كل مكان آخر من المشروع (مثل LOGIN_URL في
config/settings/base.py من الدورة 7، وreverse_lazy في accounts/views.py
من الدورة 17).
"""
from django.urls import path

from . import password_admin_views as pav
from . import trash, two_factor_views, views

app_name = "accounts"

urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    # استعادة كلمة المرور عبر رمز SMS يصل إلى رقم الهاتف المسجّل.
    path("password-reset/", views.PasswordResetOTPRequestView.as_view(), name="password_reset"),
    path("password-reset/done/", views.PasswordResetOTPDoneView.as_view(), name="password_reset_done"),
    path("password-reset/verify/", views.PasswordResetVerifyView.as_view(), name="password_reset_verify"),
    path("password-reset/new-password/", views.PasswordResetNewPasswordView.as_view(), name="password_reset_new_password"),
    path("password-reset/complete/", views.PasswordResetOTPCompleteView.as_view(), name="password_reset_otp_complete"),
    # تغيير كلمة المرور من مستخدم مسجَّل دخوله ويعرف كلمة مروره الحالية.
    path("password-change/", views.PasswordChangeView.as_view(), name="password_change"),
    path("password-change/done/", views.PasswordChangeDoneView.as_view(), name="password_change_done"),
    # الملف الشخصي والصورة الشخصية (اختيارية؛ تُقدَّم للمسجَّلين فقط).
    path("profile/", views.ProfileView.as_view(), name="profile"),
    path("2fa/", two_factor_views.TwoFactorSetupView.as_view(), name="two_factor_setup"),
    path("2fa/verify/", two_factor_views.TwoFactorVerifyView.as_view(), name="two_factor_verify"),
    path("avatar/<int:pk>/", views.AvatarView.as_view(), name="avatar"),
    path("staff/", views.StaffListView.as_view(), name="staff_list"),
    path("staff/create/", views.StaffCreateView.as_view(), name="staff_create"),
    path("staff/<int:pk>/edit/", views.StaffUpdateView.as_view(), name="staff_update"),
    path("staff/<int:pk>/toggle-active/", views.StaffToggleActiveView.as_view(), name="staff_toggle_active"),
    path("staff/<int:pk>/delete/", trash.StaffDeleteView.as_view(), name="staff_delete"),
    path("staff/trash/", trash.StaffTrashListView.as_view(), name="staff_trash"),
    path("staff/trash/<int:pk>/restore/", trash.StaffRestoreView.as_view(), name="staff_restore"),
    path("staff/trash/<int:pk>/purge/", trash.StaffPurgeView.as_view(), name="staff_purge"),
    # إدارة كلمات المرور (ADMIN فقط)
    path("passwords/", pav.PasswordAdminListView.as_view(), name="password_admin_list"),
    path("passwords/<int:pk>/", pav.PasswordAdminDetailView.as_view(), name="password_admin_detail"),
    path("passwords/<int:pk>/set/", pav.PasswordAdminActionView.as_view(action="set"), name="password_admin_set"),
    path("passwords/<int:pk>/generate/", pav.PasswordAdminActionView.as_view(action="generate"), name="password_admin_generate"),
    path("passwords/<int:pk>/force/", pav.PasswordAdminActionView.as_view(action="force_on"), name="password_admin_force_on"),
    path("passwords/<int:pk>/unforce/", pav.PasswordAdminActionView.as_view(action="force_off"), name="password_admin_force_off"),
    path("passwords/<int:pk>/end-sessions/", pav.PasswordAdminActionView.as_view(action="sessions"), name="password_admin_sessions"),
]
