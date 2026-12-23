"""سياق التنقل الموحد للواجهة الداخلية."""
from django.urls import reverse, NoReverseMatch
from django.utils.translation import gettext_lazy as _


APP_ROOTS = {
    "dashboard": (_("لوحة التحكم"), "dashboard:home"),
    "patients": (_("المرضى"), "patients:patient_list"),
    "appointments": (_("المواعيد"), "appointments:appointment_list"),
    "medical_records": (_("لوحة التحكم"), "dashboard:home"),
    "referrals": (_("التحويلات"), "referrals:referral_list"),
    "followups": (_("المتابعات"), "followups:followup_list"),
    "billing": (_("الفواتير"), "billing:invoice_list"),
    "accounting": (_("المحاسبة والصندوق"), "accounting:session_list"),
    "laboratory": (_("المختبر"), "laboratory:order_list"),
    "pharmacy": (_("الصيدلية"), "pharmacy:dashboard"),
    "radiology": (_("الأشعة"), "radiology:order_list"),
    "reception": (_("الاستقبال والانتظار"), "reception:queue"),
    "departments": (_("الأقسام والأطباء"), "departments:doctor_list"),
    "accounts": (_("إدارة المستخدمين"), "accounts:staff_list"),
    "notifications": (_("الإشعارات"), "notifications:notification_list"),
}

PAGE_LABELS = {
    "home": _("لوحة التحكم"), "patient_list": _("قائمة المرضى"), "patient_detail": _("ملف المريض"),
    "patient_create": _("إضافة مريض"), "patient_update": _("تعديل بيانات المريض"),
    "appointment_list": _("قائمة المواعيد"), "appointment_create": _("حجز موعد"),
    "appointment_update": _("تعديل موعد"), "appointment_cancel": _("إلغاء موعد"),
    "visit_list": _("قائمة الزيارات"), "visit_create": _("بدء زيارة"), "visit_detail": _("تفاصيل الزيارة"),
    "vital_signs_create": _("العلامات الحيوية"), "referral_list": _("قائمة التحويلات"),
    "referral_detail": _("تفاصيل التحويل"), "referral_create": _("إنشاء تحويل"),
    "followup_list": _("قائمة المتابعات"), "followup_schedule": _("جدولة متابعة"),
    "followup_outcome": _("نتيجة المتابعة"), "invoice_list": _("قائمة الفواتير"),
    "invoice_detail": _("تفاصيل الفاتورة"), "invoice_create": _("إنشاء فاتورة"),
    "invoice_item_add": _("إضافة عنصر للفاتورة"), "payment_add": _("تسجيل دفعة"),
    "payment_void": _("إلغاء دفعة"), "financial_report": _("التقارير المالية"),
    "session_list": _("ورديات الصندوق"), "session_open": _("فتح وردية"),
    "session_detail": _("تفاصيل الوردية"), "session_close": _("إغلاق الوردية"),
    "expense_add": _("تسجيل مصروف"), "supplier_bill_list": _("ذمم الموردين"),
    "supplier_bill_detail": _("تفاصيل ذمة المورد"), "supplier_settlement_add": _("تسوية ذمة مورد"),
    "order_list": _("طلبات القسم"), "order_create": _("إنشاء طلب"), "order_detail": _("تفاصيل الطلب"),
    "result_add": _("إدخال نتيجة"), "test_catalog": _("دليل التحاليل"), "test_create": _("إضافة تحليل"),
    "dashboard": _("لوحة الصيدلية"), "medication_list": _("دليل الأدوية"),
    "medication_pricing_list": _("تسعير الأدوية"), "medication_price_update": _("تعديل سعر الدواء"),
    "prescription_list": _("الوصفات الطبية"), "prescription_create": _("إنشاء وصفة"),
    "purchase_order_list": _("طلبات شراء الصيدلية"), "purchase_order_create": _("إنشاء طلب شراء"),
    "stock_receive": _("استلام المخزون"), "queue": _("قائمة الانتظار"), "checkin": _("تسجيل وصول"),
    "doctor_list": _("الأطباء"), "nurse_list": _("التمريض"), "clinic_list": _("العيادات"),
    "specialty_list": _("التخصصات"), "staff_list": _("المستخدمون"), "password_admin_list": _("كلمات المرور"), "password_admin_detail": _("إدارة كلمة مرور"), "notification_list": _("الإشعارات"),
    "order_form": _("نموذج الطلب"), "order_list": _("قائمة الطلبات"),
}


def navigation_context(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    match = getattr(request, "resolver_match", None)
    if not match:
        return {}
    app_name = match.app_name or "dashboard"
    root = APP_ROOTS.get(app_name, APP_ROOTS["dashboard"])
    try:
        root_url = reverse(root[1])
    except NoReverseMatch:
        root_url = reverse("dashboard:home")
    try:
        from notifications.models import Notification
        unread = Notification.objects.filter(user=request.user, is_read=False).count()
    except Exception:  # noqa: BLE001 - الشارة ثانوية ولا يجوز أن تكسر أي صفحة
        unread = 0
    return {
        "unread_notifications_count": unread,
        "nav_app_name": app_name,
        "nav_root_label": root[0],
        "nav_root_url": root_url,
        "nav_current_label": PAGE_LABELS.get(match.url_name, root[0]),
        "nav_is_root": match.url_name == root[1].split(":")[-1],
    }


def clinic_profile(request):
    """هوية المركز للقوالب كلها (كاش قصير؛ آمن عند عدم وجود الجدول بعد)."""
    from django.core.cache import cache
    from django.utils.translation import gettext, get_language

    data = None
    try:
        from .branches import get_stamp_branch, main_branch

        stamp = get_stamp_branch()
        branch_id = stamp.pk if stamp is not None else main_branch().pk
        data = cache.get(f"mcms-clinic-profile-{branch_id}")
        if data is None:
            from .models import ClinicProfile
            obj = ClinicProfile.objects.filter(branch_id=branch_id).first()
            if obj is None and (stamp is None or stamp.is_main):
                obj = ClinicProfile.objects.filter(branch__isnull=True).first()
            data = {
                "name": obj.name if obj else "", "name_en": obj.name_en if obj else "",
                "phone": obj.phone if obj else "", "address": obj.address if obj else "",
                "footer_note": obj.footer_note if obj else "", "has_logo": bool(obj and obj.logo),
                "branch_id": branch_id,
            }
            cache.set(f"mcms-clinic-profile-{branch_id}", data, 300)
    except Exception:  # noqa: BLE001 - الهوية ثانوية ولا يجوز أن تكسر صفحة
        data = {"name": "", "name_en": "", "phone": "", "address": "", "footer_note": "", "has_logo": False, "branch_id": ""}
    lang = (get_language() or "ar")[:2]
    display = (data["name_en"] if lang == "en" and data["name_en"] else data["name"]) or gettext("مركزنا الطبي")
    return {"clinic": {**data, "display_name": display}}


def module_access(request):
    """وصول الدور الحالي لوحدات القائمة الجانبية بعد تخصيص المدير."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    from core.branches import user_is_branch_manager
    from core.permissions import manager_features, nav_access

    is_manager = user_is_branch_manager(user)
    primary = False
    if is_manager and not user.is_superuser:
        try:
            from tenancy.models import HospitalMembership, MembershipRole

            primary = HospitalMembership.objects.filter(user=user, role=MembershipRole.PRIMARY).exists()
        except Exception:  # noqa: BLE001 - القائمة ثانوية
            primary = False
    return {"mod_nav": nav_access(user), "is_branch_mgr": is_manager, "is_primary_manager": primary,
            "mgr_feat": manager_features(user) if is_manager else {}}


def branch_context(request):
    """الفرع النشط وقائمة الفروع للمبدّل في الشريط العلوي."""
    allowed = getattr(request, "allowed_branches", None) or []
    from core.branches import legacy_compat, owner_has_hospital_context

    owner_ctx = not legacy_compat() and owner_has_hospital_context(request)
    return {
        "owner_hospital_ctx": request.hospital if owner_ctx else None,
        "active_branch": getattr(request, "branch", None),
        "branch_choices": allowed if len(allowed) > 1 else [],
        "branch_all_option": bool(len(allowed) > 1 and getattr(getattr(request, "user", None), "role", None) == "ADMIN"),
    }
