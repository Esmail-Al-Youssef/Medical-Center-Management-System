from django.contrib import admin

from .models import Appointment


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    """
    time_range في readonly_fields فعلياً (وليس مستبعداً تماماً من
    العرض) — يُفيد مدير النظام في تشخيص مشاكل تعارض محتملة عبر رؤية
    القيمة المحسوبة فعلياً، لكن دون السماح بتعديلها يدوياً مباشرة
    (فهي مشتقة تلقائياً في Appointment.save()، الدورة 35).
    """

    list_display = ("patient", "doctor", "date", "start_time", "end_time", "status")
    list_filter = ("status", "clinic", "specialty", "date")
    search_fields = (
        "patient__full_name",
        "patient__medical_number",
        "doctor__user__first_name",
        "doctor__user__last_name",
    )
    date_hierarchy = "date"
    readonly_fields = ("time_range", "created_at", "updated_at")
    autocomplete_fields = ("patient", "doctor")
