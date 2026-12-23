"""
Mixins صلاحيات مشتركة تُستخدم من قِبل Class-Based Views في كل
التطبيقات، لتطبيق قاعدة الأمان الإلزامية: "التحقق من الصلاحيات في
الخادم" و"عدم الاعتماد على إخفاء الأزرار" (docs/ARCHITECTURE.md
وdocs/ARCHITECTURE.md).

هذه الملف لا يحتوي منطق أعمال خاصاً بأي تطبيق بعينه (مثل قواعد
انتقال حالات التحويل)؛ فقط آليات تحقق عامة قابلة لإعادة الاستخدام.
منطق الصلاحيات التفصيلي لكل تطبيق (مثل: "الطبيب يرى مرضاه فقط")
يُكتب داخل views.py الخاص بذلك التطبيق، مستفيداً من هذه الـMixins
كأساس.
"""
from django.utils.translation import gettext as _
from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import PermissionDenied


class RoleRequiredMixin(AccessMixin):
    """
    Mixin يرفض الوصول (403) إذا لم يكن دور المستخدم الحالي ضمن
    القائمة المسموحة المحدَّدة في allowed_roles لكل View يستخدمه.

    الاستخدام في أي تطبيق لاحقاً:

        class SomeDoctorOnlyView(RoleRequiredMixin, View):
            allowed_roles = ["DOCTOR", "ADMIN"]
            ...

    لا يعتمد هذا الـMixin على إخفاء أي شيء في القالب؛ يرفض الطلب
    فعلياً على مستوى الخادم قبل تنفيذ أي منطق في dispatch().
    """

    allowed_roles: list[str] = []
    # V5: مالك المنصة داخل مستشفى مختار يتجاوز فحص الدور، إلا الصفحات التي تتطلب كاتباً سريرياً حقيقياً (طبيب/ممرض) أو المريض.
    owner_bypass: bool = True

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        user_role = getattr(request.user, "role", None)
        if self.owner_bypass and self._owner_in_hospital(request):
            return super().dispatch(request, *args, **kwargs)
        if self.allowed_roles and user_role not in self.allowed_roles and not self._granted_by_admin(request, user_role):
            raise PermissionDenied(
                _("لا تملك صلاحية الوصول إلى هذه الصفحة وفق دورك الحالي في النظام.")
            )
        return super().dispatch(request, *args, **kwargs)

    @staticmethod
    def _owner_in_hospital(request):
        from core.branches import legacy_compat, owner_has_hospital_context

        return not legacy_compat() and owner_has_hospital_context(request)

    def _granted_by_admin(self, request, user_role):
        """منح المدير لدور وحدةً كاملة: يسري على الصفحات المشتركة بين دورين أو أكثر فقط، وصفحات «المدير فقط» تبقى له."""
        if len(self.allowed_roles) < 2:
            return False
        match = getattr(request, "resolver_match", None)
        if match is None:
            return False
        from core.permissions import module_for_url, override_for

        module = module_for_url(match.app_name, match.url_name)
        return module is not None and override_for(user_role, module) is True


class OwnedRecordMixin:
    """
    Mixin مساعد (ليس View كامل) يوفّر دالة get_queryset() مقيَّدة
    بنطاق المستخدم الحالي، لمنع الوصول المباشر لسجل غير مصرَّح به
    عبر تخمين رقم/معرّف في الرابط (وفق قاعدة: "عدم اعتبار رقم السجل
    أو الرابط غير المتوقع وسيلة حماية").

    كل تطبيق (مثل appointments أو medical_records) يرث هذا الـMixin
    ويُنفِّذ _filter_queryset_for_user() حسب منطقه الخاص: مثال،
    appointments يُعيد فقط مواعيد الطبيب الحالي إذا كان role == DOCTOR،
    أو كل المواعيد إذا كان role == ADMIN أو RECEPTIONIST.

    هذا تعريف الواجهة (interface) فقط؛ التنفيذ الفعلي لكل تطبيق
    يُكتب في دورته المخصصة لاحقاً.
    """

    def _filter_queryset_for_user(self, queryset, user):
        raise NotImplementedError(
            _("يجب على كل تطبيق فرعي تنفيذ _filter_queryset_for_user() حسب قواعد الوصول الخاصة به (راجع مصفوفة الصلاحيات في docs/ARCHITECTURE.md).")
        )

    def get_queryset(self):
        queryset = super().get_queryset()
        return self._filter_queryset_for_user(queryset, self.request.user)
