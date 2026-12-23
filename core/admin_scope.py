"""تحصين Django Admin (الوضع الآمن). لوحة Admin ليست بوابة بديلة: كل ما يخص مستشفى (مرضى، زيارات، فواتير، مخزون، تدقيق طبي…) محجوب
بالكامل عن كل حساب في Admin (مالك المنصة وغيره) على مستوى الخادم: لا عرض ولا تعديل ولا إضافة ولا حذف ولا إجراءات جماعية، ويُرفض الوصول
بالمعرّف المباشر لأن صلاحيات العرض نفسها مغلقة. المتاح فقط نماذج المنصة: Hospital (تعديل لا إنشاء؛ الإنشاء عبر معالج لوحة المنصة)، Plan/PlanPrice
(تعديل)، وبقية نماذج المنصة (اشتراكات ودفعات وأحداث وعضويات وفروع ومستخدمون) **للعرض فقط** كي لا تُتجاوز قواعد الخدمات.
وضع التوافق القديم (MCMS_LEGACY_COMPAT) يترك Admin كما كان."""
from django.contrib import admin

from .branches import legacy_compat

EDITABLE = {"subscriptions.plan", "subscriptions.planprice", "core.hospital"}
VIEW_ONLY = {
    "core.branch", "subscriptions.subscription", "subscriptions.subscriptionpayment", "subscriptions.subscriptionevent",
    "tenancy.hospitalmembership", "accounts.user", "accounts.manageraccess", "auth.group",
}


def _label(model):
    return f"{model._meta.app_label}.{model._meta.model_name}"


class ScopedAdminMixin:
    def _tier(self):
        label = _label(self.model)
        if label in EDITABLE:
            return "edit"
        if label in VIEW_ONLY:
            return "view"
        return "deny"

    def _platform_user(self, request):
        return bool(request.user.is_active and request.user.is_superuser)

    def has_module_permission(self, request):
        if legacy_compat():
            return super().has_module_permission(request)
        return self._tier() != "deny" and self._platform_user(request) and super().has_module_permission(request)

    def has_view_permission(self, request, obj=None):
        if legacy_compat():
            return super().has_view_permission(request, obj)
        return self._tier() != "deny" and self._platform_user(request) and super().has_view_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        if legacy_compat():
            return super().has_change_permission(request, obj)
        return self._tier() == "edit" and self._platform_user(request) and super().has_change_permission(request, obj)

    def has_add_permission(self, request):
        if legacy_compat():
            return super().has_add_permission(request)
        return self._tier() == "edit" and _label(self.model) != "core.hospital" and self._platform_user(request) and super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return legacy_compat() and super().has_delete_permission(request, obj)

    def get_actions(self, request):
        return super().get_actions(request) if legacy_compat() else {}  # لا عمليات جماعية (تتجاوز المسارات المُراقَبة)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs if legacy_compat() or self._tier() != "deny" else qs.none()


def harden_admin_site(site=None):
    """يُستدعى بعد تسجيل كل نماذج Admin: يغلّف كل ModelAdmin بالسياسة أعلاه (idempotent)."""
    site = site or admin.site
    for model, model_admin in list(site._registry.items()):
        cls = model_admin.__class__
        if issubclass(cls, ScopedAdminMixin):
            continue
        site.unregister(model)
        site.register(model, type(cls.__name__, (ScopedAdminMixin, cls), {}))
