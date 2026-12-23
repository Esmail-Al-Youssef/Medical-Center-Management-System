from django.contrib import admin
from django.utils import timezone

from .models import FollowUp, FollowUpStatus


class OverdueFilter(admin.SimpleListFilter):
    """
    فلتر مخصص "متأخرة فقط" يستخدم نفس منطق FollowUp.is_overdue
    (الدورة 60) لكن كاستعلام قاعدة بيانات (وليس property بايثون
    يُقيَّم لكل سجل بعد جلبه)، لأن تطبيق property على مستوى QuerySet
    في admin list_filter غير ممكن مباشرة — فلتر الإدارة يحتاج
    استعلام SQL فعلياً، فكُرِّر الشرط هنا بصيغة ORM مكافئة.
    """

    title = "التأخر"
    parameter_name = "overdue"

    def lookups(self, request, model_admin):
        return [("yes", "متأخرة فقط")]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(status=FollowUpStatus.PENDING, scheduled_date__lt=timezone.now().date())
        return queryset


@admin.register(FollowUp)
class FollowUpAdmin(admin.ModelAdmin):
    list_display = ("patient", "scheduled_date", "status", "created_by")
    list_filter = ("status", OverdueFilter)
    search_fields = ("patient__full_name", "patient__medical_number")
    date_hierarchy = "scheduled_date"
    autocomplete_fields = ("patient", "visit")
