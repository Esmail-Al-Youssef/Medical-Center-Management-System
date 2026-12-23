from django.contrib import admin

from .models import AuditLog, Visit


@admin.register(Visit)
class VisitAdmin(admin.ModelAdmin):
    list_display = ("patient", "doctor", "created_at")
    list_filter = ("doctor", "created_at")
    search_fields = ("patient__full_name", "patient__medical_number", "diagnosis")
    date_hierarchy = "created_at"
    autocomplete_fields = ("patient", "doctor", "appointment")
    readonly_fields = ("patient", "doctor", "appointment", "chief_complaint", "relevant_history", "blood_pressure_systolic", "blood_pressure_diastolic", "heart_rate", "temperature_celsius", "weight_kg", "height_cm", "examination", "diagnosis", "treatment_plan", "prescription", "notes", "created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
    fieldsets = (
        (None, {"fields": ("patient", "doctor", "appointment")}),
        ("الفحص", {"fields": ("chief_complaint", "relevant_history", "examination")}),
        (
            "العلامات الحيوية",
            {
                "fields": (
                    ("blood_pressure_systolic", "blood_pressure_diastolic"),
                    "heart_rate",
                    "temperature_celsius",
                    ("weight_kg", "height_cm"),
                ),
                "classes": ("collapse",),
            },
        ),
        ("التشخيص والعلاج", {"fields": ("diagnosis", "treatment_plan", "prescription", "notes")}),
    )


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """
    readonly لكل الحقول عمداً: سجل التدقيق يجب أن يُنشأ فقط برمجياً
    (من views.py في كل تطبيق لاحقاً)، ولا يُعدَّل أو يُنشأ يدوياً أبداً
    من واجهة الإدارة — وإلا فقد السجل قيمته كدليل موثوق. has_add_permission
    وhas_change_permission معطَّلتان صراحة لهذا السبب تحديداً.
    """

    list_display = ("created_at", "action", "model_name", "object_id", "performed_by")
    list_filter = ("action", "model_name")
    search_fields = ("object_id", "details")
    readonly_fields = ("model_name", "object_id", "action", "performed_by", "details", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
