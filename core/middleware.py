from django.conf import settings


class ArabicDefaultLanguageMiddleware:
    """Ignore Accept-Language unless a supported language cookie exists."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.supported = {code for code, _label in settings.LANGUAGES}

    def __call__(self, request):
        selected = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
        if selected not in self.supported:
            request.META["HTTP_ACCEPT_LANGUAGE"] = settings.LANGUAGE_CODE
        return self.get_response(request)


class ModuleAccessMiddleware:
    """يفرض «منع» المدير لدور عن وحدة كاملة، على كل صفحاتها مهما كانت طريقة تحقق الصفحة من الدور."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = getattr(request, "user", None)
        match = getattr(request, "resolver_match", None)
        if user is None or not user.is_authenticated or match is None:
            return None
        from core.permissions import module_for_url, override_for

        module = module_for_url(match.app_name, match.url_name)
        if module is None or override_for(getattr(user, "role", None), module) is not False:
            return None
        import logging
        from django.core.exceptions import PermissionDenied
        from django.utils.translation import gettext as _

        logging.getLogger("mcms.security").warning(
            "module_access_denied user=%s role=%s module=%s path=%s", user.pk, user.role, module, request.path
        )
        from core.audit import audit_denied

        audit_denied(request, "module_access", module)
        raise PermissionDenied(_("تم تقييد وصول دورك إلى هذه الوحدة من قِبل مدير النظام."))


class BranchManagerScopeMiddleware:
    """مدير الفرع: كل صفحات الإدارة متاحة لكن ببيانات فرعه فقط، بحسب ما يسمح به مدير النظام لهذا المدير.

    صفحات مدير النظام وحده (مثل إعداد صلاحيات مدراء الفروع) تبقى مرفوضة. الرفض 403 ويُسجَّل."""

    ALLOWED_APPS = {
        "patients", "appointments", "reception", "billing", "accounting", "accounts", "notifications",
        "departments", "laboratory", "radiology", "pharmacy", "referrals", "followups", "medical_records", "unified_record", "subscriptions",
        "tenancy",  # واجهة المديرين المساعدين: يقصرها PrimaryManagerMixin على المدير الأساسي
    }
    ALLOWED_PLAIN = {"clinic_logo", "healthz", "readyz", "robots", "security_txt", "set_language", "manifest"}
    DASHBOARD_FEATURES = {
        "home": None, "switch_branch": None,
        "reports": "reports", "report_print": "reports", "search": "search",
        "clinic_settings": "identity", "role_permissions": "permissions", "audit_log": "audit",
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    @staticmethod
    def feature_for(app, name):
        """مفتاح الميزة (core.permissions.MANAGER_FEATURES) للصفحة، أو None إن كانت مسموحة دائماً."""
        if app == "accounts":
            if name.startswith("password_admin"):
                return "passwords"
            return "staff" if name.startswith("staff") else None
        if app == "departments":
            return "catalogs" if name.startswith("specialty") else "departments"
        if app == "accounting" and name.startswith("supplier"):
            return "catalogs"
        if app == "pharmacy" and name.startswith(("medication_pricing", "medication_price")):
            return "catalogs"
        if app == "laboratory" and name.startswith("test_"):
            return "catalogs"
        if app == "dashboard":
            return BranchManagerScopeMiddleware.DASHBOARD_FEATURES.get(name)
        from core.permissions import MODULE_KEYS

        return app if app in MODULE_KEYS else None

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = getattr(request, "user", None)
        match = getattr(request, "resolver_match", None)
        if user is None or not user.is_authenticated or match is None:
            return None
        from core.branches import user_is_branch_manager

        if not user_is_branch_manager(user):
            return None
        from core.permissions import manager_allows

        app, name = match.app_name or "", match.url_name or ""
        allowed = (
            (not app and name in self.ALLOWED_PLAIN)
            or app in self.ALLOWED_APPS
            or (app == "dashboard" and name in self.DASHBOARD_FEATURES)
        )
        if allowed and not getattr(request, "allowed_branches", None) and app not in ("", "accounts") and name not in self.ALLOWED_PLAIN:
            allowed = app == "dashboard"
        if allowed and not manager_allows(user, self.feature_for(app, name)):
            allowed = False
        if allowed:
            return None
        import logging
        from django.core.exceptions import PermissionDenied
        from django.utils.translation import gettext as _

        logging.getLogger("mcms.security").warning(
            "branch_manager_denied user=%s app=%s name=%s path=%s", user.pk, app, name, request.path
        )
        from core.audit import audit_denied

        audit_denied(request, "branch_manager_scope", f"{app}:{name}")
        raise PermissionDenied(_("لا تملك صلاحية الوصول إلى هذه الصفحة."))


class BranchMiddleware:
    """يحدّد الفرع النشط للطلب (تعدد الفروع) ويمرّره لختم السجلات الجديدة."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from . import branches

        stamp = None
        branches.set_multi_hospital(None)
        branches.set_hospital(None)
        try:
            branches.set_multi_hospital(branches.multi_hospital())
            stamp = branches.resolve_context(request)
        except Exception:  # عطل قاعدة البيانات/قبل الهجرات: نرفض بيانات الفروع (Fail Closed) بدل كشفها
            import logging

            logging.getLogger("mcms.security").exception("tenant_context_resolution_failed path=%s", request.path)
            request.hospital, request.branch, request.branch_ids, request.allowed_branches = None, None, [], []
        branches.set_stamp_branch(stamp)
        branches.set_scope_ids(getattr(request, "branch_ids", None))
        try:
            return self.get_response(request)
        finally:
            branches.set_stamp_branch(None)
            branches.set_scope_ids(None)
            branches.set_hospital(None)
            branches.set_multi_hospital(None)


class PlatformOwnerScopeMiddleware:
    """مالك المنصة (V5): صلاحية كاملة داخل أي مستشفى يختاره، وبلا سياق مستشفى لا يرى بيانات أي مستشفى.

    - بلا مستشفى مختار: صفحات المستشفيات التشغيلية/السريرية تُحوِّل للوحة المنصة مع رسالة (لا بيانات، Fail Closed).
    - مع مستشفى مختار (من الجلسة، يُتحقق أنه فعّال في BranchMiddleware): يُسمح، وتُسجَّل كل عملية تعديل في سجل التدقيق.
    - عند تعدد فروع المستشفى: لا كتابة قبل اختيار فرع صريح (لا تخمين).
    معطّل فقط في وضع التوافق القديم (MCMS_LEGACY_COMPAT)."""

    DASHBOARD_ALLOWED = {"home", "hospital_list", "hospital_add", "hospital_edit", "switch_branch"}
    OPERATIONAL_APPS = {
        "departments",
        "patients", "appointments", "medical_records", "referrals", "followups", "billing", "accounting",
        "laboratory", "pharmacy", "radiology", "reception", "unified_record", "portal", "notifications",
    }
    BLOCKED_APPS = OPERATIONAL_APPS  # اسم قديم محفوظ للتوافق
    SAFE_METHODS = ("GET", "HEAD", "OPTIONS")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from . import branches

        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not branches.legacy_compat() and branches.user_is_branch_admin(user):
            response = self._handle_owner(request, branches)
            if response is not None:
                return response
        return self.get_response(request)

    def _handle_owner(self, request, branches):
        import logging

        from django.contrib import messages
        from django.shortcuts import redirect
        from django.urls import Resolver404, resolve
        from django.utils.translation import gettext as _

        try:
            match = resolve(request.path_info)
            app, name = match.app_name or "", match.url_name or ""
        except Resolver404:
            return None
        has_context = branches.owner_has_hospital_context(request)
        if app == "dashboard" and name == "home" and not has_context:
            return redirect("platform_console:overview")
        if app == "portal":  # بوابة المريض لحساب المريض نفسه فقط
            from django.core.exceptions import PermissionDenied

            from core.audit import audit_denied

            audit_denied(request, "platform_owner_portal")
            raise PermissionDenied(_("بوابة المريض مخصصة لحساب المريض نفسه."))
        operational = (app == "dashboard" and name not in self.DASHBOARD_ALLOWED) or app in self.OPERATIONAL_APPS
        if not operational:
            return None
        if not has_context:
            logging.getLogger("mcms.security").info("platform_owner_no_context user=%s path=%s", request.user.pk, request.path)
            messages.info(request, _("اختر مستشفى من لوحة المنصة أولاً لعرض بياناته وإدارتها."))
            return redirect("platform_console:overview")
        if request.method not in self.SAFE_METHODS:
            allowed = getattr(request, "allowed_branches", None) or []
            if len(allowed) > 1 and getattr(request, "branch", None) is None:
                messages.warning(request, _("اختر فرعاً محدداً من الشريط العلوي قبل إجراء أي تعديل."))
                return redirect("dashboard:home")
            from core.audit import audit

            audit(
                request, model_name="PlatformOwnerAction", object_id=request.path_info[:50], action="UPDATE",
                details=f"{request.method} {app}:{name}", hospital=request.hospital, branch=getattr(request, "branch", None),
            )
        return None


class RlsContextMiddleware:
    """عند MCMS_RLS_ENABLED: يلفّ الطلب بمعاملة ويضبط app.hospital_id بـ SET LOCAL (ينتهي بنهاية المعاملة).
    بلا مستشفى معروف يُضبط السياق فارغاً ⇒ لا صفوف سريرية (Fail Closed). يجب أن يأتي بعد BranchMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.db import transaction
        from . import rls

        if not rls.enabled():
            return self.get_response(request)
        hospital = getattr(request, "hospital", None)
        with transaction.atomic():
            rls.set_context(getattr(hospital, "pk", None))
            return self.get_response(request)
