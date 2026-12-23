"""
صلاحيات الوحدات المخصصة لكل دور.

- الافتراضي (DEFAULT_ACCESS) يطابق سلوك النظام الأصلي؛ المدير يستطيع تجاوزه لكل (دور × وحدة) بـ: منح أو منع.
- المنع يُفرض بوسيط (ModuleAccessMiddleware) على كل صفحات الوحدة مهما كانت طريقة تحقق الصفحة من الدور.
- المنح يُطبَّق عبر RoleRequiredMixin وعلى الصفحات المشتركة بين دورين أو أكثر فقط؛ صفحات «المدير فقط» تبقى للمدير.
- المدير (ADMIN) والمريض (PATIENT) خارج التخصيص، ووحدات الإدارة (accounts, dashboard, departments...) غير قابلة للتفويض.
"""
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _

CACHE_KEY = "mcms-role-access"
CACHE_TTL = 300

ADMIN = "ADMIN"
PATIENT = "PATIENT"

# مفتاح الوحدة == اسم الـnamespace للروابط
MODULES = [
    ("patients", _("المرضى")),
    ("appointments", _("المواعيد")),
    ("reception", _("الاستقبال والانتظار")),
    ("followups", _("المتابعات")),
    ("referrals", _("التحويلات")),
    ("medical_records", _("السجلات الطبية والزيارات")),
    ("laboratory", _("المختبر")),
    ("radiology", _("الأشعة")),
    ("pharmacy", _("الصيدلية")),
    ("billing", _("الفواتير")),
    ("accounting", _("المحاسبة والصندوق")),
]
MODULE_KEYS = [key for key, _label in MODULES]

# الأدوار القابلة للتخصيص (بدون المدير والمريض)
CUSTOMIZABLE_ROLES = [
    ("RECEPTIONIST", _("موظف الاستقبال")),
    ("DOCTOR", _("الطبيب")),
    ("NURSE", _("الممرض")),
    ("FOLLOWUP_STAFF", _("موظف المتابعة")),
    ("ACCOUNTANT", _("المحاسب")),
    ("LAB_TECHNICIAN", _("فني المختبر")),
    ("PHARMACIST", _("الصيدلي")),
    ("RADIOLOGY_TECHNICIAN", _("فني الأشعة")),
]
ROLE_KEYS = [key for key, _label in CUSTOMIZABLE_ROLES]

# الوصول الافتراضي لكل (وحدة ← دور): "full" = كامل (تظهر في القائمة)، "partial" = صفحات محدودة فقط (لا تظهر في القائمة)
FULL, PARTIAL = "full", "partial"
DEFAULT_ACCESS = {
    "patients": {"RECEPTIONIST": FULL, "DOCTOR": PARTIAL},
    "appointments": {"RECEPTIONIST": FULL, "DOCTOR": FULL, "NURSE": FULL},
    "reception": {"RECEPTIONIST": FULL, "NURSE": FULL, "DOCTOR": FULL},
    "followups": {"RECEPTIONIST": FULL, "FOLLOWUP_STAFF": FULL},
    "referrals": {"DOCTOR": FULL},
    "medical_records": {"DOCTOR": FULL, "NURSE": PARTIAL},
    "laboratory": {"DOCTOR": FULL, "LAB_TECHNICIAN": FULL},
    "radiology": {"DOCTOR": FULL, "RADIOLOGY_TECHNICIAN": FULL},
    "pharmacy": {"PHARMACIST": FULL},
    "billing": {"ACCOUNTANT": FULL, "RECEPTIONIST": PARTIAL},
    "accounting": {"ACCOUNTANT": FULL},
}

# روابط تتبع وحدة غير وحدة الـnamespace الخاص بها
URL_MODULE_OVERRIDES = {
    ("pharmacy", "medication_pricing_list"): "billing",
    ("pharmacy", "medication_price_update"): "billing",
    ("pharmacy", "prescription_create"): "medical_records",
}


def module_for_url(namespace, url_name):
    """وحدة الرابط المطلوب، أو None إذا لم يكن ضمن الوحدات القابلة للتخصيص."""
    module = URL_MODULE_OVERRIDES.get((namespace, url_name), namespace)
    return module if module in MODULE_KEYS else None


def _current_branch_id():
    """فرع الطلب الحالي (صلاحيات الأدوار منفصلة لكل فرع). 0 = الفرع الرئيسي عند غياب الفرع."""
    from core.branches import get_stamp_branch

    branch = get_stamp_branch()
    return branch.pk if branch is not None else 0


def _load(branch_id):
    from core.models import RoleModuleAccess

    from django.db.models import Q

    from core.models import Branch

    is_main = (not branch_id) or Branch.objects.filter(pk=branch_id, is_main=True).exists()
    query = Q(branch_id=branch_id) if branch_id else Q(branch__is_main=True)
    if is_main:
        query |= Q(branch__isnull=True)  # صفوف قديمة بلا فرع = الفرع الرئيسي
    return {(r.role, r.module): r.allowed for r in RoleModuleAccess.objects.filter(query).order_by("-branch_id")}


def get_overrides(branch_id=None):
    branch_id = _current_branch_id() if branch_id is None else branch_id
    key = f"{CACHE_KEY}-{branch_id}"
    data = cache.get(key)
    if data is None:
        try:
            data = _load(branch_id)
        except Exception:  # قبل تنفيذ الهجرات
            return {}
        cache.set(key, data, CACHE_TTL)
    return data


def clear_cache(branch_id=None):
    """يمسح كاش فرع محدد (والرئيسي 0 لأنه قد يشير إليه)."""
    cache.delete(f"{CACHE_KEY}-0")
    if branch_id is not None:
        cache.delete(f"{CACHE_KEY}-{branch_id}")
        return
    try:
        from core.models import Branch

        for pk in Branch.objects.values_list("pk", flat=True):
            cache.delete(f"{CACHE_KEY}-{pk}")
    except Exception:  # قبل تنفيذ الهجرات
        pass


def override_for(role, module):
    """True=منح، False=منع، None=الافتراضي. المدير والمريض والوحدات غير المعرّفة: لا تخصيص."""
    if role in (ADMIN, PATIENT) or module not in MODULE_KEYS or role not in ROLE_KEYS:
        return None
    return get_overrides().get((role, module))


def default_level(role, module):
    return DEFAULT_ACCESS.get(module, {}).get(role)


# ميزات مدير الفرع: يمنحها أو يمنعها مدير النظام لكل مدير على حدة (الافتراضي: كلها مسموحة).
MANAGER_FEATURES = MODULES + [
    ("departments", _("الأطباء والعيادات والتمريض")),
    ("staff", _("إدارة موظفي الفرع")),
    ("passwords", _("كلمات مرور موظفي الفرع")),
    ("identity", _("هوية الفرع (الاسم والشعار)")),
    ("permissions", _("صلاحيات أدوار الفرع")),
    ("audit", _("سجل النشاط")),
    ("catalogs", _("الكتالوجات (تخصصات، تحاليل، أسعار، موردون)")),
    ("reports", _("التقارير")),
    ("search", _("البحث العام")),
]
MANAGER_FEATURE_KEYS = [key for key, _label in MANAGER_FEATURES]


def _manager_denials(user_id):
    key = f"mcms-mgr-access-{user_id}"
    data = cache.get(key)
    if data is None:
        try:
            from accounts.models import ManagerAccess

            data = sorted(ManagerAccess.objects.filter(user_id=user_id, allowed=False).values_list("feature", flat=True))
        except Exception:  # قبل تنفيذ الهجرات
            return []
        cache.set(key, data, CACHE_TTL)
    return data


def clear_manager_cache(user_id):
    cache.delete(f"mcms-mgr-access-{user_id}")
    cache.delete(f"mcms-mgr-grants-{user_id}")


def _manager_grants(user_id):
    key = f"mcms-mgr-grants-{user_id}"
    data = cache.get(key)
    if data is None:
        try:
            from accounts.models import ManagerAccess

            data = sorted(ManagerAccess.objects.filter(user_id=user_id, allowed=True).values_list("feature", flat=True))
        except Exception:  # قبل تنفيذ الهجرات
            return []
        cache.set(key, data, CACHE_TTL)
    return data


def is_assistant(user):
    """مدير مساعد في مستشفى: عضويته ASSISTANT. صلاحياته الإدارية بمنح صريح فقط (لا صف = ممنوع)."""
    try:
        from tenancy.models import HospitalMembership, MembershipRole

        return HospitalMembership.objects.filter(user_id=user.pk, role=MembershipRole.ASSISTANT).exists()
    except Exception:  # قبل تنفيذ الهجرات
        return False


def _membership_role(user):
    try:
        from tenancy.models import HospitalMembership

        return HospitalMembership.objects.filter(user_id=user.pk).values_list("role", flat=True).first()
    except Exception:  # قبل تنفيذ الهجرات
        return None


def manager_allows(user, feature):
    """مدير أساسي/مدير فرع قديم: مسموح إلا ما مُنع. مدير مساعد: ممنوع إلا ما مُنح صراحةً (أقل صلاحية)."""
    from core.branches import user_is_branch_manager

    if feature is None or not user_is_branch_manager(user):
        return True
    role = _membership_role(user)
    if role == "ASSISTANT":
        return feature in _manager_grants(user.pk)
    if role == "PRIMARY":
        return feature not in _manager_denials(user.pk)
    # عضوية غير مؤكَّدة (لا عضوية أو STAFF) لحساب مدير: لا صلاحيات افتراضية. القديم مسموح فقط في وضع التوافق.
    from core.branches import legacy_compat

    if legacy_compat():
        return feature not in _manager_denials(user.pk)
    return False


def manager_features(user):
    return {key: manager_allows(user, key) for key in MANAGER_FEATURE_KEYS}


def nav_access(user):
    """قاموس {وحدة: bool} للقائمة الجانبية: يظهر البند للوصول الكامل افتراضياً أو عند المنح الصريح."""
    from core.branches import user_is_branch_manager

    role = getattr(user, "role", None)
    result = {}
    if user_is_branch_manager(user):
        return {key: manager_allows(user, key) for key in MODULE_KEYS}
    for key in MODULE_KEYS:
        if role == ADMIN:
            result[key] = True
            continue
        override = override_for(role, key)
        result[key] = override if override is not None else default_level(role, key) == FULL
    return result
