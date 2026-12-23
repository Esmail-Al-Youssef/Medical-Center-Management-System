"""
التوجيه الرئيسي (Root URLConf) لمشروع نظام إدارة المركز الطبي.

يضم مسارات الإدارة ومسارات التطبيقات المحلية المكتملة. لكل تطبيق
مساحة أسماء مستقلة. لا تُقدَّم ملفات المرضى من مسار وسائط عام؛ بل عبر
مسارات تنزيل مصادق عليها تفحص صلاحيات الوصول.
"""
from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from core import health, views as core_views
from django.views.generic import TemplateView
from django.views.i18n import set_language

def _admin_permission(request):
    """لوحة Django Admin عابرة للمستشفيات (نماذج غير مقيَّدة كـ User/Hospital): لا يدخلها إلا superuser في الوضع الآمن.
    النماذج ذات النطاق (المرضى، الزيارات…) تُرجع فارغة لأن مديرها Fail Closed بلا سياق مستشفى."""
    from core.branches import legacy_compat

    user = request.user
    return bool(user.is_active and user.is_staff and (user.is_superuser or legacy_compat()))


admin.site.has_permission = _admin_permission

from core.admin_scope import harden_admin_site  # noqa: E402

harden_admin_site()

urlpatterns = [
    # نفس مسار django.conf.urls.i18n (/i18n/setlang/) لكن باسم صريح ليراه الفحص الساكن.
    path("clinic-logo/", core_views.clinic_logo, name="clinic_logo"),
    path("healthz/", health.healthz, name="healthz"),
    path("readyz/", health.readyz, name="readyz"),
    path("robots.txt", TemplateView.as_view(template_name="robots.txt", content_type="text/plain"), name="robots"),
    path(".well-known/security.txt", TemplateView.as_view(template_name="security.txt", content_type="text/plain"), name="security_txt"),
    path("i18n/setlang/", set_language, name="set_language"),
    path(settings.MCMS_ADMIN_URL, admin.site.urls),
    path("accounts/", include("accounts.urls", namespace="accounts")),
    path("departments/", include("departments.urls", namespace="departments")),
    path("patients/", include("patients.urls", namespace="patients")),
    path("appointments/", include("appointments.urls", namespace="appointments")),
    path("medical-records/", include("medical_records.urls", namespace="medical_records")),
    path("referrals/", include("referrals.urls", namespace="referrals")),
    path("followups/", include("followups.urls", namespace="followups")),
    path("billing/", include("billing.urls", namespace="billing")),
    path("accounting/", include("accounting.urls", namespace="accounting")),
    path("notifications/", include("notifications.urls", namespace="notifications")),
    path("portal/", include("portal.urls", namespace="portal")),
    path("api/v1/", include("integrations.urls")),
    path("subscription/", include("subscriptions.urls", namespace="subscriptions")),
    path("assistants/", include("tenancy.urls", namespace="tenancy")),
    path("platform/", include("platform_console.urls", namespace="platform_console")),
    path("unified-record/", include("unified_record.urls", namespace="unified_record")),
    path("laboratory/", include("laboratory.urls", namespace="laboratory")),
    path("pharmacy/", include("pharmacy.urls", namespace="pharmacy")),
    path("radiology/", include("radiology.urls", namespace="radiology")),
    path("reception/", include("reception.urls", namespace="reception")),
    # PWA: manifest ديناميكي (مسارات الأيقونات عبر {% static %}) كي يمكن تثبيت النظام على الهاتف؛ بلا service worker عمداً.
    path("manifest.webmanifest", TemplateView.as_view(template_name="manifest.webmanifest", content_type="application/manifest+json"), name="manifest"),
    path("", include("dashboard.urls", namespace="dashboard")),  # لوحة التحكم هي الصفحة الرئيسية
]

# لا تُقدَّم ملفات المرضى من مسار /media/ العام حتى في التطوير.
# تنزيل مرفقات الأشعة يتم عبر endpoint مصادق عليه ويفحص نطاق صلاحية المستخدم.

# قوالب 403.html و404.html و500.html موجودة في جذر templates.
# Django يستخدم أسماء هذه القوالب تلقائياً في وضع DEBUG=False؛ لا
# حاجة إلى ربط معالجات مخصصة ما دامت صفحات الخطأ ثابتة ولا تتطلب منطقاً إضافياً.

# Custom standalone error page; it receives only explicit language/CSRF context.
handler500 = "core.error_views.server_error"
