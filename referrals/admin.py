from django.contrib import admin

from .models import Referral, ReferralStatusHistory


class ReferralStatusHistoryInline(admin.TabularInline):
    """
    inline للقراءة فقط ضمن صفحة Referral — يعرض السجل الزمني الكامل
    مباشرة دون تنقل، لكن بلا إمكانية إضافة أو تعديل يدوي، لأن كل
    سجل يجب أن يُنشأ فقط عبر referrals/state_machine.py (الدورة 52).
    """

    model = ReferralStatusHistory
    extra = 0
    can_delete = False
    readonly_fields = ("from_status", "to_status", "changed_by", "changed_at", "note")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Referral)
class ReferralAdmin(admin.ModelAdmin):
    """
    ملاحظة أمان مهمة: status موجود في readonly_fields عمداً — تعديل
    الحالة من admin مباشرة يتجاوز referrals/state_machine.py بالكامل
    (لا تحقق صلاحية، لا تسجيل تاريخ تلقائي)، وهذا يناقض القرار
    المعماري الأساسي لهذا التطبيق بأكمله. يمكن عرض الحالة هنا لكن
    تغييرها الفعلي يجب أن يمر دوماً عبر state_machine.transition().
    """

    list_display = ("patient", "referring_doctor", "target_specialty", "status", "priority", "created_at")
    list_filter = ("status", "priority", "target_specialty")
    search_fields = ("patient__full_name", "patient__medical_number", "reason")
    autocomplete_fields = ("patient", "referring_doctor", "target_doctor")
    readonly_fields = ("status", "sent_at", "created_at", "updated_at")
    inlines = [ReferralStatusHistoryInline]


@admin.register(ReferralStatusHistory)
class ReferralStatusHistoryAdmin(admin.ModelAdmin):
    """تسجيل مستقل أيضاً (بالإضافة للـinline أعلاه) للسماح بالبحث عبر كل السجلات دفعة واحدة."""

    list_display = ("referral", "from_status", "to_status", "changed_by", "changed_at")
    list_filter = ("to_status",)
    readonly_fields = ("referral", "from_status", "to_status", "changed_by", "changed_at", "note")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
