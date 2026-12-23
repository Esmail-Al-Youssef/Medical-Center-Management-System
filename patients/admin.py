from django.contrib import admin

from .models import Patient


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    """
    medical_number في readonly_fields فعلياً — ليس فقط افتراضاً أنه
    "لا يُعدَّل يدوياً" كما ورد في وصف الحقل في models.py (الدورة 29)،
    بل منع فعلي من الواجهة حتى لمدير النظام نفسه، لأن آلية التوليد
    التلقائي في Patient.save() هي المصدر الوحيد الموثوق لهذا الرقم.
    """

    list_display = ("medical_number", "full_name", "birth_date", "gender", "phone", "created_at")
    list_filter = ("gender",)
    search_fields = ("medical_number", "full_name", "phone")
    readonly_fields = ("medical_number", "created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("medical_number", "full_name", "birth_date", "gender")}),
        ("بيانات الاتصال", {"fields": ("phone", "address")}),
        (
            "جهة اتصال الطوارئ",
            {"fields": ("emergency_contact_name", "emergency_contact_phone"), "classes": ("collapse",)},
        ),
        ("بيانات النظام", {"fields": ("created_by", "created_at", "updated_at")}),
    )
